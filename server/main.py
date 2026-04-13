# server/main.py
"""FastAPI 앱 엔트리.

- /, /api/health, /static 서빙
- /ws/video: 브라우저 JPEG 프레임 → 분석 결과 JSON
- lifespan: startup 시 detector/classifier를 1회 로드. 실패하면 서버
  시작 자체가 실패하므로 운영에서 모델 이슈를 즉시 알아챌 수 있다.
"""
import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from server import state
from server.pipeline import analyze_frame, decode_frame

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
INDEX_HTML = STATIC_DIR / "index.html"

# 분석 시간 로깅 주기 (N프레임마다 평균 출력)
PERF_LOG_EVERY = 30

logger = logging.getLogger("face_mood.server")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """서버 startup/shutdown 훅.

    startup 시 실제 모델을 로드한다. 테스트는 conftest.py에서 페이크를
    미리 주입하므로 load_models를 건너뛴다 (아래 조건문).
    """
    if state._detector is None or state._classifier is None or state._tracker is None or state._analyzer is None or state._logger is None:
        logger.info("Loading models (detector, classifier, tracker, analyzer, logger)...")
        t0 = time.perf_counter()
        state.load_models()
        elapsed = time.perf_counter() - t0
        logger.info("Models loaded in %.1fs.", elapsed)
    else:
        logger.info("Models already present (test fakes); skipping load.")
    yield
    if state._logger is not None:
        state._logger.flush()
    logger.info("Server shutting down.")


app = FastAPI(title="Face Mood", lifespan=lifespan)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index():
    return FileResponse(INDEX_HTML)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.get("/dashboard")
async def dashboard():
    return FileResponse(STATIC_DIR / "dashboard.html")


@app.get("/api/sessions")
async def list_sessions():
    db = state.get_logger()
    sessions = db.get_sessions()
    return [
        {"id": s[0], "name": s[1], "start_time": s[2], "end_time": s[3]}
        for s in sessions
    ]


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: int):
    db = state.get_logger()
    session = db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    summary = db.get_session_summary(session_id)
    return {
        "id": session[0],
        "name": session[1],
        "start_time": session[2],
        "end_time": session[3],
        "summary": summary,
    }


@app.get("/api/sessions/{session_id}/emotions")
async def get_session_emotions(session_id: int):
    db = state.get_logger()
    session = db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    logs = db.get_logs_between("2000-01-01", "2099-12-31", session_id=session_id)
    return [
        {
            "timestamp": row[0],
            "emotion": row[1],
            "face_id": row[2],
            "face_count": row[3],
        }
        for row in logs
    ]


@app.get("/api/sessions/{session_id}/transitions")
async def get_session_transitions(session_id: int):
    db = state.get_logger()
    session = db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    rows = db.get_transitions(session_id=session_id)
    return [
        {
            "timestamp": row[0],
            "face_id": row[1],
            "from_emotion": row[2],
            "to_emotion": row[3],
        }
        for row in rows
    ]


@app.get("/api/stats")
async def get_stats():
    db = state.get_logger()
    return db.get_stats()


@app.websocket("/ws/video")
async def video_socket(websocket: WebSocket):
    """브라우저 JPEG 프레임을 분석해 결과 JSON을 돌려준다.

    프로토콜:
        recv: binary JPEG bytes
        send: {"type":"result","faces":[{id,bbox,emotion,confidence,head_pose}],
               "transitions":[...],"calibrating":bool,"calibration_remaining":int}
              or {"type":"error","code":..., "message":...}
    """
    await websocket.accept()
    client = websocket.client
    logger.info("WebSocket connected: %s", client)

    detector = state.get_detector()
    classifier = state.get_classifier()
    tracker = state.get_tracker()
    analyzer = state.get_analyzer()
    db = state.get_logger()

    session_name = f"Session {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    session_id = db.start_session(session_name)
    logger.info("Session started: %d (%s)", session_id, session_name)

    frame_count = 0
    window_ms = 0.0

    try:
        while True:
            frame_bytes = await websocket.receive_bytes()

            image = decode_frame(frame_bytes)
            if image is None:
                await websocket.send_json(
                    {
                        "type": "error",
                        "code": "decode_failed",
                        "message": "frame decode failed",
                    }
                )
                continue

            t0 = time.perf_counter()
            try:
                result = await asyncio.to_thread(
                    analyze_frame, image, detector, classifier, tracker, analyzer
                )
            except Exception:
                logger.exception("analyze_frame error")
                await websocket.send_json(
                    {
                        "type": "error",
                        "code": "analyze_failed",
                        "message": "analysis failed",
                    }
                )
                continue
            elapsed_ms = (time.perf_counter() - t0) * 1000.0

            # DB 기록
            for face in result.get("faces", []):
                db.log(
                    emotion=face["emotion"],
                    face_id=face.get("id"),
                    face_count=len(result["faces"]),
                    session_id=session_id,
                )
            for tr in result.get("transitions", []):
                db.log_transition(
                    face_id=tr["face_id"],
                    from_emotion=tr["from"],
                    to_emotion=tr["to"],
                    session_id=session_id,
                )

            frame_count += 1
            window_ms += elapsed_ms
            if frame_count % PERF_LOG_EVERY == 0:
                avg = window_ms / PERF_LOG_EVERY
                logger.info(
                    "Analyzed %d frames (last %d avg %.1f ms/frame)",
                    frame_count,
                    PERF_LOG_EVERY,
                    avg,
                )
                window_ms = 0.0

            await websocket.send_json(result)
    except WebSocketDisconnect:
        logger.info(
            "WebSocket disconnected: %s (session %d, total %d frames)",
            client,
            session_id,
            frame_count,
        )
    except Exception:
        logger.exception("video_socket unexpected error")
        try:
            await websocket.close()
        except Exception:
            pass
    finally:
        db.end_session(session_id)
