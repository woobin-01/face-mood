# Stage 4: 데이터 로깅 + 대시보드 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 실시간 감정 분석 결과를 SQLite에 기록하고, 웹 대시보드에서 세션별 감정 통계를 Chart.js로 시각화한다.

**Architecture:** WebSocket 핸들러에서 EmotionLogger를 호출해 감정/전환/세션을 기록한다. FastAPI REST API 5개로 데이터를 조회하고, MPA 구조로 `dashboard.html` 페이지에서 Chart.js 차트를 렌더링한다. EmotionLogger는 `server.state`에 싱글톤으로 보관하며, 기존 배치 쓰기 메커니즘(50건/5초)을 그대로 활용한다.

**Tech Stack:** EmotionLogger (`modules/database.py`), FastAPI REST, Chart.js 4 (CDN), 기존 파이프라인

**색상 시스템:** `#070300` (배경), `#ff4f02` (accent), `#a9adad` (보조), 감정별 고정 색상

---

## 핵심 설계 결정

| 결정 | 선택 | 이유 |
|------|------|------|
| EmotionLogger 범위 | `state.py` 글로벌 싱글톤 | detector/classifier와 동일 패턴. 연결 간 DB 커넥션 재사용 |
| DB 기록 위치 | `main.py` WebSocket 핸들러 | pipeline.py는 순수 분석 로직만 유지. 부수효과(DB)는 핸들러에서 |
| 세션 생명주기 | WebSocket 연결=세션 시작, 끊김=세션 종료 | 가장 단순. MVP에서 수동 세션 관리는 불필요 |
| 세션 이름 | 자동 생성 `"Session YYYY-MM-DD HH:MM"` | MVP에서 수동 입력은 불필요 |
| summary 계산 | API 호출 시 DB에서 집계 | 별도 테이블 불필요. SQLite COUNT/GROUP BY로 충분 |
| 대시보드 구조 | MPA — `dashboard.html` 별도 페이지 | 빌드 도구 불필요, 카메라 페이지와 독립적 |
| Chart.js 로드 | CDN (`cdn.jsdelivr.net`) | npm/webpack 없이 바로 사용 |
| 타임라인 집계 | 프론트엔드에서 30초 윈도우 집계 | API는 원시 데이터 반환, 표시 로직은 프론트엔드에 |
| 테스트 Logger | 실제 EmotionLogger + 임시 DB 파일 | 가벼운 SQLite — 페이크 불필요 |

---

## 파일 구조

### 수정할 파일
- `server/state.py` — `_logger` 싱글톤 + `get_logger()` 추가
- `server/main.py` — WebSocket DB 기록, REST API 5개, `/dashboard` 라우트
- `modules/database.py` — `get_session_summary()`, `get_stats()` 메서드 추가
- `tests/conftest.py` — EmotionLogger fixture 추가
- `static/index.html` — `<nav>` 추가
- `static/css/style.css` — nav + 대시보드 레이아웃 스타일

### 신규 파일
- `static/dashboard.html` — 대시보드 페이지
- `static/js/dashboard.js` — Chart.js 차트 렌더링 + API 호출
- `tests/test_database.py` — get_session_summary, get_stats 테스트

### 건드리지 않는 파일
- `server/pipeline.py` — 순수 분석 로직 유지
- `modules/detector.py`, `modules/classifier.py`, `modules/landmark_analyzer.py`, `modules/face_tracker.py`
- `static/js/app.js`, `static/js/camera.js`, `static/js/overlay.js`, `static/js/websocket.js`
- `tests/test_pipeline.py`

---

## Task 1: state.py + conftest — EmotionLogger 싱글톤

**Files:**
- Modify: `server/state.py`
- Modify: `tests/conftest.py`

- [ ] **Step 1: state.py에 _logger 싱글톤 추가**

`server/state.py` 전체를 다음으로 교체:

```python
# server/state.py
"""모델 싱글톤 보관소.

main.py의 lifespan에서 load_models()를 호출해 detector/classifier/
tracker/analyzer/logger를 1회 로드한다. WebSocket 핸들러는 get_*()로
인스턴스를 가져온다.

테스트에서는 _detector / _classifier 등에 페이크 객체를 직접 할당해
실제 모델 로딩을 우회한다 (tests/conftest.py 참고).
"""

_detector = None
_classifier = None
_tracker = None
_analyzer = None
_logger = None


def load_models() -> None:
    """실제 모델을 로드해 모듈 변수에 보관한다.

    무거운 import를 함수 안에 둔 이유: 테스트가 페이크를 주입할 때
    modules/* 의 무거운 import (mediapipe, torch, hsemotion)가
    트리거되지 않도록 하기 위함.
    """
    global _detector, _classifier, _tracker, _analyzer, _logger
    from modules.detector import FaceDetector
    from modules.classifier import EmotionClassifier
    from modules.face_tracker import FaceTracker
    from modules.landmark_analyzer import LandmarkAnalyzer
    from modules.database import EmotionLogger

    _detector = FaceDetector()
    _classifier = EmotionClassifier()
    _tracker = FaceTracker()
    _analyzer = LandmarkAnalyzer()
    _logger = EmotionLogger()


def get_detector():
    if _detector is None:
        raise RuntimeError("FaceDetector가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _detector


def get_classifier():
    if _classifier is None:
        raise RuntimeError("EmotionClassifier가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _classifier


def get_tracker():
    if _tracker is None:
        raise RuntimeError("FaceTracker가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _tracker


def get_analyzer():
    if _analyzer is None:
        raise RuntimeError("LandmarkAnalyzer가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _analyzer


def get_logger():
    if _logger is None:
        raise RuntimeError("EmotionLogger가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _logger
```

- [ ] **Step 2: conftest.py에 EmotionLogger fixture 추가**

`tests/conftest.py` 전체를 다음으로 교체:

```python
# tests/conftest.py
"""테스트 공용 fixture.

- server.state에 페이크 detector/classifier/analyzer를 주입해 실제 모델 로딩을 우회.
- tracker는 가벼우므로 실제 FaceTracker를 사용.
- logger는 실제 EmotionLogger를 임시 DB로 사용.
- pipeline.analyze_frame이 사용하는 인터페이스만 흉내냄.
"""
import os
import tempfile

import pytest

import server.state as state
from modules.database import EmotionLogger
from modules.face_tracker import FaceTracker


class FakeDetector:
    """1명을 항상 동일한 위치에서 찾는 페이크 detector."""

    def find_faces(self, image):
        # FaceDetector.find_faces 반환 형식:
        # [(x, y, w, h, left_eye, right_eye), ...]
        return [(10, 20, 100, 120, None, None)]


class FakeClassifier:
    """항상 Happy 0.9를 반환하는 페이크 classifier."""

    def predict(self, face_image):
        # EmotionClassifier.predict 반환 형식:
        # (emotion: str, confidence: float, prob_dict: dict)
        probs = {
            "Happy": 0.9,
            "Sad": 0.02,
            "Angry": 0.02,
            "Disgust": 0.02,
            "Fear": 0.02,
            "Surprise": 0.01,
            "Neutral": 0.01,
        }
        return ("Happy", 0.9, probs)


class FakeAnalyzer:
    """캘리브레이션 완료 상태를 반환하는 페이크 analyzer.

    FakeDetector의 bbox (10, 20, 100, 120)의 중심 (60, 80)에
    매칭되는 얼굴 1개를 반환한다.
    """

    CALIBRATION_COUNT = 15

    def __init__(self):
        self.calibration_frames = []
        self.baseline = True  # non-None = calibrated

    def analyze(self, image):
        return {
            "calibrated": True,
            "faces": [
                {
                    "center": (60, 80),
                    "correction": None,
                    "deltas": {},
                    "yaw": 0.0,
                    "pitch": 0.0,
                    "ear": 0.3,
                    "looking_at_screen": True,
                    "gaze_score": 1.0,
                }
            ],
        }


@pytest.fixture(autouse=True)
def fake_models():
    """모든 테스트에서 server.state에 페이크 모델 + 실제 트래커 + 임시 DB 로거를 주입."""
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    state._detector = FakeDetector()
    state._classifier = FakeClassifier()
    state._tracker = FaceTracker()
    state._analyzer = FakeAnalyzer()
    state._logger = EmotionLogger(db_path=db_path)
    yield
    state._logger.close()
    os.unlink(db_path)
    state._detector = None
    state._classifier = None
    state._tracker = None
    state._analyzer = None
    state._logger = None
```

- [ ] **Step 3: main.py lifespan에 logger 조건 추가**

`server/main.py`의 lifespan 함수에서 logger도 체크하도록 수정:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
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
```

- [ ] **Step 4: 기존 테스트가 통과하는지 확인**

Run: `pytest tests/ -v`
Expected: 모든 기존 테스트 PASS

- [ ] **Step 5: 커밋**

```bash
git add server/state.py tests/conftest.py server/main.py
git commit -m "Stage 4.1: state.py에 EmotionLogger 싱글톤 추가"
```

---

## Task 2: database.py — get_session_summary() + get_stats()

**Files:**
- Create: `tests/test_database.py`
- Modify: `modules/database.py`

- [ ] **Step 1: get_session_summary 실패 테스트 작성**

`tests/test_database.py` 신규 생성:

```python
# tests/test_database.py
import server.state as state


def test_get_session_summary_returns_emotion_counts():
    """세션의 감정 로그를 집계해 summary를 반환한다."""
    logger = state.get_logger()
    sid = logger.start_session("Test Session")
    logger.log("Happy", face_id=1, face_count=1, session_id=sid)
    logger.log("Happy", face_id=1, face_count=1, session_id=sid)
    logger.log("Sad", face_id=1, face_count=1, session_id=sid)
    logger.end_session(sid)

    summary = logger.get_session_summary(sid)

    assert summary["emotion_counts"] == {"Happy": 2, "Sad": 1}
    assert summary["dominant_emotion"] == "Happy"
    assert summary["total_logs"] == 3
    assert summary["duration_sec"] >= 0


def test_get_session_summary_empty_session():
    """감정 로그가 없는 세션은 빈 counts를 반환한다."""
    logger = state.get_logger()
    sid = logger.start_session("Empty Session")
    logger.end_session(sid)

    summary = logger.get_session_summary(sid)

    assert summary["emotion_counts"] == {}
    assert summary["dominant_emotion"] is None
    assert summary["total_logs"] == 0


def test_get_session_summary_nonexistent_session():
    """존재하지 않는 세션 ID는 None을 반환한다."""
    logger = state.get_logger()
    summary = logger.get_session_summary(9999)
    assert summary is None


def test_get_stats_with_sessions():
    """전체 통계를 반환한다."""
    logger = state.get_logger()
    sid = logger.start_session("Stats Session")
    logger.log("Happy", face_id=1, face_count=1, session_id=sid)
    logger.log("Neutral", face_id=1, face_count=1, session_id=sid)
    logger.end_session(sid)

    stats = logger.get_stats()

    assert stats["total_sessions"] == 1
    assert stats["total_logs"] == 2
    assert stats["emotion_counts"]["Happy"] == 1
    assert stats["emotion_counts"]["Neutral"] == 1
    assert stats["last_session"] is not None
    assert stats["last_session"]["name"] == "Stats Session"


def test_get_stats_empty_db():
    """데이터가 없을 때도 정상 반환한다."""
    logger = state.get_logger()
    stats = logger.get_stats()

    assert stats["total_sessions"] == 0
    assert stats["total_logs"] == 0
    assert stats["emotion_counts"] == {}
    assert stats["last_session"] is None
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `pytest tests/test_database.py -v`
Expected: FAIL — `get_session_summary` / `get_stats` 메서드 없음

- [ ] **Step 3: get_session_summary 구현**

`modules/database.py`의 `# --- 조회 ---` 섹션 앞에 다음을 추가:

```python
    # --- 요약 ---

    def get_session_summary(self, session_id):
        """세션의 감정 통계를 집계해 반환한다. 세션이 없으면 None."""
        self.flush()
        session = self.get_session(session_id)
        if session is None:
            return None

        sid, name, start_time, end_time = session

        rows = self.conn.execute(
            "SELECT emotion, COUNT(*) as cnt FROM emotion_logs "
            "WHERE session_id = ? GROUP BY emotion ORDER BY cnt DESC",
            (session_id,),
        ).fetchall()
        emotion_counts = {row[0]: row[1] for row in rows}
        total_logs = sum(emotion_counts.values())
        dominant_emotion = rows[0][0] if rows else None

        duration_sec = 0
        if start_time and end_time:
            start = datetime.fromisoformat(start_time)
            end = datetime.fromisoformat(end_time)
            duration_sec = int((end - start).total_seconds())

        return {
            "emotion_counts": emotion_counts,
            "dominant_emotion": dominant_emotion,
            "total_logs": total_logs,
            "duration_sec": duration_sec,
        }

    def get_stats(self):
        """전체 통계를 반환한다."""
        self.flush()
        total_sessions = self.conn.execute(
            "SELECT COUNT(*) FROM sessions"
        ).fetchone()[0]
        total_logs = self.conn.execute(
            "SELECT COUNT(*) FROM emotion_logs"
        ).fetchone()[0]

        rows = self.conn.execute(
            "SELECT emotion, COUNT(*) FROM emotion_logs "
            "GROUP BY emotion ORDER BY COUNT(*) DESC"
        ).fetchall()
        emotion_counts = {row[0]: row[1] for row in rows}

        last_session = self.conn.execute(
            "SELECT id, name, start_time, end_time FROM sessions "
            "ORDER BY start_time DESC LIMIT 1"
        ).fetchone()

        return {
            "total_sessions": total_sessions,
            "total_logs": total_logs,
            "emotion_counts": emotion_counts,
            "last_session": {
                "id": last_session[0],
                "name": last_session[1],
                "start_time": last_session[2],
                "end_time": last_session[3],
            } if last_session else None,
        }
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `pytest tests/test_database.py -v`
Expected: 5 passed

- [ ] **Step 5: 커밋**

```bash
git add modules/database.py tests/test_database.py
git commit -m "Stage 4.2: get_session_summary + get_stats 메서드"
```

---

## Task 3: main.py — WebSocket에 DB 기록 연결

**Files:**
- Modify: `server/main.py`
- Modify: `tests/test_server.py`

- [ ] **Step 1: WebSocket DB 기록 테스트 작성**

`tests/test_server.py` 끝에 다음을 추가:

```python
# ---- WebSocket DB integration -------------------------------------------------


def test_websocket_creates_session_on_connect():
    """WebSocket 연결 시 세션이 생성된다."""
    import server.state as state

    jpeg = _make_jpeg_bytes()
    with client.websocket_connect("/ws/video") as ws:
        ws.send_bytes(jpeg)
        ws.receive_json()

    logger = state.get_logger()
    logger.flush()
    sessions = logger.get_sessions()
    assert len(sessions) >= 1
    assert sessions[0][1].startswith("Session ")


def test_websocket_logs_emotions_to_db():
    """WebSocket 프레임 처리 시 감정이 DB에 기록된다."""
    import server.state as state

    jpeg = _make_jpeg_bytes()
    with client.websocket_connect("/ws/video") as ws:
        for _ in range(3):
            ws.send_bytes(jpeg)
            ws.receive_json()

    logger = state.get_logger()
    logger.flush()
    sessions = logger.get_sessions()
    sid = sessions[0][0]
    logs = logger.get_logs_between("2000-01-01", "2099-12-31", session_id=sid)
    assert len(logs) >= 3


def test_websocket_ends_session_on_disconnect():
    """WebSocket 끊김 시 세션이 종료된다 (end_time 설정)."""
    import server.state as state

    jpeg = _make_jpeg_bytes()
    with client.websocket_connect("/ws/video") as ws:
        ws.send_bytes(jpeg)
        ws.receive_json()

    logger = state.get_logger()
    logger.flush()
    sessions = logger.get_sessions()
    assert sessions[0][3] is not None  # end_time이 설정됨
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `pytest tests/test_server.py::test_websocket_creates_session_on_connect -v`
Expected: FAIL — 세션이 생성되지 않음

- [ ] **Step 3: video_socket에 DB 기록 코드 추가**

`server/main.py`를 수정한다. import에 `datetime`을 추가하고, `video_socket()` 함수를 교체:

`from datetime import datetime`을 파일 상단 import에 추가.

`video_socket` 함수 전체를 다음으로 교체:

```python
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
        db.end_session(session_id)
        logger.info(
            "WebSocket disconnected: %s (session %d, total %d frames)",
            client,
            session_id,
            frame_count,
        )
    except Exception:
        db.end_session(session_id)
        logger.exception("video_socket unexpected error")
        try:
            await websocket.close()
        except Exception:
            pass
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `pytest tests/test_server.py -v`
Expected: 모든 테스트 PASS (기존 + 신규 3개)

- [ ] **Step 5: 커밋**

```bash
git add server/main.py tests/test_server.py
git commit -m "Stage 4.3: WebSocket 핸들러에 DB 기록 연결"
```

---

## Task 4: REST API 엔드포인트

**Files:**
- Modify: `server/main.py`
- Modify: `tests/test_server.py`

- [ ] **Step 1: REST API 테스트 작성**

`tests/test_server.py` 끝에 다음을 추가:

```python
# ---- REST API ----------------------------------------------------------------


def _seed_session():
    """테스트용 세션 + 감정 로그를 DB에 삽입하고 session_id를 반환."""
    import server.state as state

    logger = state.get_logger()
    sid = logger.start_session("Test Session")
    logger.log("Happy", face_id=1, face_count=1, session_id=sid)
    logger.log("Happy", face_id=1, face_count=1, session_id=sid)
    logger.log("Sad", face_id=1, face_count=1, session_id=sid)
    logger.log_transition(1, "Happy", "Sad", session_id=sid)
    logger.end_session(sid)
    return sid


def test_api_sessions_list():
    """GET /api/sessions는 세션 목록을 반환한다."""
    _seed_session()
    response = client.get("/api/sessions")
    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 1
    assert "id" in data[0]
    assert "name" in data[0]
    assert "start_time" in data[0]
    assert "end_time" in data[0]


def test_api_session_detail():
    """GET /api/sessions/{id}는 세션 상세 + summary를 반환한다."""
    sid = _seed_session()
    response = client.get(f"/api/sessions/{sid}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == sid
    assert data["name"] == "Test Session"
    assert "summary" in data
    assert data["summary"]["total_logs"] == 3
    assert data["summary"]["dominant_emotion"] == "Happy"


def test_api_session_detail_not_found():
    """존재하지 않는 세션 ID는 404를 반환한다."""
    response = client.get("/api/sessions/9999")
    assert response.status_code == 404


def test_api_session_emotions():
    """GET /api/sessions/{id}/emotions는 감정 로그를 반환한다."""
    sid = _seed_session()
    response = client.get(f"/api/sessions/{sid}/emotions")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 3
    assert "timestamp" in data[0]
    assert "emotion" in data[0]


def test_api_session_transitions():
    """GET /api/sessions/{id}/transitions는 감정 전환 목록을 반환한다."""
    sid = _seed_session()
    response = client.get(f"/api/sessions/{sid}/transitions")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["from_emotion"] == "Happy"
    assert data[0]["to_emotion"] == "Sad"


def test_api_stats():
    """GET /api/stats는 전체 통계를 반환한다."""
    _seed_session()
    response = client.get("/api/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["total_sessions"] >= 1
    assert data["total_logs"] >= 3
    assert "emotion_counts" in data
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `pytest tests/test_server.py::test_api_sessions_list -v`
Expected: FAIL — 404 Not Found (엔드포인트 없음)

- [ ] **Step 3: REST API 엔드포인트 구현**

`server/main.py`에 import 추가: `from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException`

`health` 엔드포인트 아래, `video_socket` 위에 다음을 추가:

```python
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
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `pytest tests/test_server.py -v`
Expected: 모든 테스트 PASS

- [ ] **Step 5: 커밋**

```bash
git add server/main.py tests/test_server.py
git commit -m "Stage 4.4: REST API 엔드포인트 5개 (sessions, stats)"
```

---

## Task 5: 네비게이션 UI

**Files:**
- Modify: `static/index.html`
- Modify: `static/css/style.css`

- [ ] **Step 1: index.html에 nav 추가**

`static/index.html`의 `<body>` 바로 뒤, `<main>` 앞에 nav를 추가:

```html
<body>
    <nav class="nav">
        <span class="nav-brand">face-mood</span>
        <div class="nav-links">
            <a href="/" class="nav-link active">실시간 모니터링</a>
            <a href="/dashboard" class="nav-link">대시보드</a>
        </div>
    </nav>
    <main class="container">
```

기존 `<header>` 블록을 제거한다 (nav에 브랜드명이 포함되므로 중복):

삭제할 부분:
```html
        <header>
            <h1>face-mood</h1>
            <p class="subtitle">로컬 처리 · 감정 메타데이터만 기록</p>
        </header>
```

- [ ] **Step 2: style.css에 nav 스타일 추가**

`static/css/style.css` 끝에 다음을 추가:

```css
/* 네비게이션 */
.nav {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 24px;
    border-bottom: 1px solid var(--border);
    background: var(--bg);
}

.nav-brand {
    font-size: 16px;
    font-weight: 600;
    color: var(--fg);
    letter-spacing: -0.02em;
}

.nav-brand::before {
    content: "";
    display: inline-block;
    width: 8px;
    height: 8px;
    background: var(--accent);
    border-radius: 50%;
    margin-right: 8px;
    vertical-align: middle;
}

.nav-links {
    display: flex;
    gap: 16px;
}

.nav-link {
    color: var(--muted);
    text-decoration: none;
    font-size: 13px;
    padding: 4px 8px;
    border-radius: 4px;
    transition: color 0.15s;
}

.nav-link:hover {
    color: var(--fg);
}

.nav-link.active {
    color: var(--accent);
}
```

- [ ] **Step 3: 커밋**

```bash
git add static/index.html static/css/style.css
git commit -m "Stage 4.5: 공통 네비게이션 UI"
```

---

## Task 6: dashboard.html — 대시보드 페이지

**Files:**
- Create: `static/dashboard.html`

- [ ] **Step 1: dashboard.html 작성**

```html
<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>face-mood | 대시보드</title>
    <link rel="stylesheet" href="/static/css/style.css">
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
</head>
<body>
    <nav class="nav">
        <span class="nav-brand">face-mood</span>
        <div class="nav-links">
            <a href="/" class="nav-link">실시간 모니터링</a>
            <a href="/dashboard" class="nav-link active">대시보드</a>
        </div>
    </nav>

    <main class="container">
        <section class="summary-cards">
            <div class="card">
                <div class="card-label">총 세션</div>
                <div class="card-value" id="stat-sessions">-</div>
            </div>
            <div class="card">
                <div class="card-label">마지막 세션</div>
                <div class="card-value" id="stat-last-session">-</div>
            </div>
            <div class="card">
                <div class="card-label">주요 감정</div>
                <div class="card-value" id="stat-dominant">-</div>
            </div>
        </section>

        <section class="session-selector">
            <label for="session-select">세션 선택</label>
            <select id="session-select">
                <option value="">세션을 선택하세요</option>
            </select>
        </section>

        <section class="charts" id="charts-section" hidden>
            <div class="chart-container">
                <h3 class="chart-title">감정 분포</h3>
                <canvas id="emotion-pie"></canvas>
            </div>
            <div class="chart-container">
                <h3 class="chart-title">감정 타임라인</h3>
                <canvas id="emotion-timeline"></canvas>
            </div>
        </section>

        <section class="transitions-section" id="transitions-section" hidden>
            <h3 class="chart-title">최근 감정 전환</h3>
            <div class="transitions-list" id="transitions-list"></div>
        </section>

        <div class="empty-state" id="empty-state">
            <p>세션을 선택하면 감정 통계가 표시됩니다.</p>
        </div>
    </main>

    <script src="/static/js/dashboard.js"></script>
</body>
</html>
```

- [ ] **Step 2: style.css에 대시보드 스타일 추가**

`static/css/style.css` 끝에 다음을 추가:

```css
/* 대시보드 */
.summary-cards {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 12px;
    margin-bottom: 24px;
}

.card {
    padding: 16px;
    background: rgba(169, 173, 173, 0.06);
    border: 1px solid var(--border);
    border-radius: 6px;
}

.card-label {
    font-size: 11px;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-bottom: 4px;
}

.card-value {
    font-size: 20px;
    font-weight: 600;
    color: var(--fg);
}

.session-selector {
    margin-bottom: 24px;
}

.session-selector label {
    display: block;
    font-size: 12px;
    color: var(--muted);
    margin-bottom: 6px;
}

.session-selector select {
    width: 100%;
    padding: 8px 12px;
    background: rgba(169, 173, 173, 0.08);
    border: 1px solid var(--border);
    border-radius: 4px;
    color: var(--fg);
    font-size: 14px;
    cursor: pointer;
}

.session-selector select:focus {
    outline: none;
    border-color: var(--accent);
}

.charts {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
    margin-bottom: 24px;
}

.chart-container {
    padding: 16px;
    background: rgba(169, 173, 173, 0.06);
    border: 1px solid var(--border);
    border-radius: 6px;
}

.chart-title {
    font-size: 13px;
    font-weight: 500;
    color: var(--muted);
    margin-bottom: 12px;
}

.transitions-section {
    margin-bottom: 24px;
    padding: 16px;
    background: rgba(169, 173, 173, 0.06);
    border: 1px solid var(--border);
    border-radius: 6px;
}

.transitions-list {
    max-height: 240px;
    overflow-y: auto;
}

.transition-item {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 6px 0;
    border-bottom: 1px solid var(--border);
    font-size: 13px;
}

.transition-item:last-child {
    border-bottom: none;
}

.transition-time {
    color: var(--muted);
    font-size: 12px;
    min-width: 50px;
}

.transition-face {
    color: var(--muted);
    font-size: 12px;
}

.transition-arrow {
    color: var(--accent);
}

.empty-state {
    text-align: center;
    padding: 48px 0;
    color: var(--muted);
    font-size: 14px;
}
```

- [ ] **Step 3: /dashboard 라우트 추가**

`server/main.py`의 `health` 엔드포인트 아래, API 엔드포인트들 위에 추가:

```python
@app.get("/dashboard")
async def dashboard():
    return FileResponse(STATIC_DIR / "dashboard.html")
```

- [ ] **Step 4: 대시보드 라우트 테스트**

`tests/test_server.py`에 다음을 추가:

```python
def test_dashboard_returns_html():
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "대시보드" in response.text
```

- [ ] **Step 5: 테스트 통과 확인**

Run: `pytest tests/test_server.py::test_dashboard_returns_html -v`
Expected: PASS

- [ ] **Step 6: 커밋**

```bash
git add static/dashboard.html static/css/style.css server/main.py tests/test_server.py
git commit -m "Stage 4.6: 대시보드 HTML + CSS 레이아웃 + 라우트"
```

---

## Task 7: dashboard.js — Chart.js 차트 렌더링

**Files:**
- Create: `static/js/dashboard.js`

- [ ] **Step 1: dashboard.js 작성**

```javascript
// static/js/dashboard.js
(function () {
    var EMOTION_COLORS = {
        Happy: "#ff4f02",
        Neutral: "#a9adad",
        Sad: "#4a90d9",
        Angry: "#d94452",
        Disgust: "#8b6b4a",
        Fear: "#9b59b6",
        Surprise: "#f5a623",
    };

    var EMOTIONS = ["Happy", "Neutral", "Sad", "Angry", "Disgust", "Fear", "Surprise"];
    var BUCKET_SEC = 30;

    var pieChart = null;
    var lineChart = null;

    function fetchJSON(url) {
        return fetch(url).then(function (res) {
            if (!res.ok) throw new Error(res.statusText);
            return res.json();
        });
    }

    function formatTime(isoStr) {
        var d = new Date(isoStr);
        return d.getHours().toString().padStart(2, "0") + ":" +
               d.getMinutes().toString().padStart(2, "0");
    }

    // --- 요약 카드 ---

    function loadStats() {
        fetchJSON("/api/stats").then(function (stats) {
            document.getElementById("stat-sessions").textContent =
                stats.total_sessions + "개";

            if (stats.last_session) {
                document.getElementById("stat-last-session").textContent =
                    stats.last_session.name;
            }

            var dominant = "-";
            var counts = stats.emotion_counts;
            var maxCount = 0;
            for (var e in counts) {
                if (counts[e] > maxCount) {
                    maxCount = counts[e];
                    dominant = e;
                }
            }
            document.getElementById("stat-dominant").textContent = dominant;
        });
    }

    // --- 세션 드롭다운 ---

    function loadSessions() {
        fetchJSON("/api/sessions").then(function (sessions) {
            var select = document.getElementById("session-select");
            sessions.forEach(function (s) {
                var opt = document.createElement("option");
                opt.value = s.id;
                opt.textContent = s.name + (s.end_time ? "" : " (진행중)");
                select.appendChild(opt);
            });
            if (sessions.length > 0) {
                select.value = sessions[0].id;
                loadSessionData(sessions[0].id);
            }
        });
    }

    // --- 세션 데이터 로드 ---

    function loadSessionData(sessionId) {
        if (!sessionId) {
            document.getElementById("charts-section").hidden = true;
            document.getElementById("transitions-section").hidden = true;
            document.getElementById("empty-state").hidden = false;
            return;
        }

        document.getElementById("empty-state").hidden = true;
        document.getElementById("charts-section").hidden = false;
        document.getElementById("transitions-section").hidden = false;

        Promise.all([
            fetchJSON("/api/sessions/" + sessionId),
            fetchJSON("/api/sessions/" + sessionId + "/emotions"),
            fetchJSON("/api/sessions/" + sessionId + "/transitions"),
        ]).then(function (results) {
            renderPieChart(results[0].summary.emotion_counts);
            renderTimeline(results[1]);
            renderTransitions(results[2]);
        });
    }

    // --- 파이 차트 ---

    function renderPieChart(counts) {
        var labels = [];
        var data = [];
        var colors = [];

        for (var i = 0; i < EMOTIONS.length; i++) {
            var e = EMOTIONS[i];
            if (counts[e]) {
                labels.push(e);
                data.push(counts[e]);
                colors.push(EMOTION_COLORS[e]);
            }
        }

        var ctx = document.getElementById("emotion-pie");
        if (pieChart) pieChart.destroy();

        pieChart = new Chart(ctx, {
            type: "doughnut",
            data: {
                labels: labels,
                datasets: [{
                    data: data,
                    backgroundColor: colors,
                    borderColor: "#070300",
                    borderWidth: 2,
                }],
            },
            options: {
                responsive: true,
                plugins: {
                    legend: {
                        position: "bottom",
                        labels: { color: "#a9adad", font: { size: 12 } },
                    },
                },
            },
        });
    }

    // --- 타임라인 ---

    function bucketEmotions(emotions) {
        if (emotions.length === 0) return { labels: [], datasets: [] };

        var firstTime = new Date(emotions[0].timestamp).getTime();
        var buckets = {};

        emotions.forEach(function (row) {
            var elapsed = (new Date(row.timestamp).getTime() - firstTime) / 1000;
            var bucketKey = Math.floor(elapsed / BUCKET_SEC) * BUCKET_SEC;
            if (!buckets[bucketKey]) {
                buckets[bucketKey] = {};
                EMOTIONS.forEach(function (e) { buckets[bucketKey][e] = 0; });
            }
            if (row.emotion in buckets[bucketKey]) {
                buckets[bucketKey][row.emotion]++;
            }
        });

        var keys = Object.keys(buckets).map(Number).sort(function (a, b) { return a - b; });
        var labels = keys.map(function (k) {
            var m = Math.floor(k / 60);
            var s = k % 60;
            return m + ":" + s.toString().padStart(2, "0");
        });

        var datasets = EMOTIONS.map(function (e) {
            return {
                label: e,
                data: keys.map(function (k) { return buckets[k][e]; }),
                borderColor: EMOTION_COLORS[e],
                backgroundColor: "transparent",
                borderWidth: 2,
                pointRadius: 0,
                tension: 0.3,
            };
        }).filter(function (ds) {
            return ds.data.some(function (v) { return v > 0; });
        });

        return { labels: labels, datasets: datasets };
    }

    function renderTimeline(emotions) {
        var result = bucketEmotions(emotions);
        var ctx = document.getElementById("emotion-timeline");
        if (lineChart) lineChart.destroy();

        lineChart = new Chart(ctx, {
            type: "line",
            data: { labels: result.labels, datasets: result.datasets },
            options: {
                responsive: true,
                scales: {
                    x: {
                        ticks: { color: "#a9adad", font: { size: 11 } },
                        grid: { color: "rgba(169,173,173,0.1)" },
                    },
                    y: {
                        beginAtZero: true,
                        ticks: { color: "#a9adad", font: { size: 11 } },
                        grid: { color: "rgba(169,173,173,0.1)" },
                    },
                },
                plugins: {
                    legend: {
                        position: "bottom",
                        labels: { color: "#a9adad", font: { size: 12 } },
                    },
                },
            },
        });
    }

    // --- 전환 목록 ---

    function renderTransitions(transitions) {
        var list = document.getElementById("transitions-list");
        list.innerHTML = "";

        if (transitions.length === 0) {
            list.innerHTML = '<div class="empty-state"><p>감정 전환 기록이 없습니다.</p></div>';
            return;
        }

        transitions.forEach(function (tr) {
            var item = document.createElement("div");
            item.className = "transition-item";
            item.innerHTML =
                '<span class="transition-time">' + formatTime(tr.timestamp) + "</span>" +
                '<span class="transition-face">Face#' + tr.face_id + "</span>" +
                '<span>' + tr.from_emotion + "</span>" +
                '<span class="transition-arrow">\u2192</span>' +
                '<span>' + tr.to_emotion + "</span>";
            list.appendChild(item);
        });
    }

    // --- 초기화 ---

    document.addEventListener("DOMContentLoaded", function () {
        loadStats();
        loadSessions();

        document.getElementById("session-select").addEventListener("change", function () {
            loadSessionData(this.value);
        });
    });
})();
```

- [ ] **Step 2: dashboard.js 정적 서빙 테스트**

`tests/test_server.py`에 다음을 추가:

```python
def test_dashboard_js_served():
    response = client.get("/static/js/dashboard.js")
    assert response.status_code == 200
    assert "Chart" in response.text
```

- [ ] **Step 3: 테스트 통과 확인**

Run: `pytest tests/test_server.py::test_dashboard_js_served -v`
Expected: PASS

- [ ] **Step 4: 커밋**

```bash
git add static/js/dashboard.js tests/test_server.py
git commit -m "Stage 4.7: dashboard.js Chart.js 차트 렌더링"
```

---

## Task 8: 통합 테스트 (WebSocket → DB → API)

**Files:**
- Modify: `tests/test_server.py`

- [ ] **Step 1: 전체 흐름 통합 테스트 작성**

`tests/test_server.py` 끝에 다음을 추가:

```python
# ---- Integration: WebSocket → DB → API ----------------------------------------


def test_full_flow_websocket_to_api():
    """WebSocket으로 프레임을 보내면 API에서 세션 데이터를 조회할 수 있다."""
    import server.state as state

    jpeg = _make_jpeg_bytes()

    # 1) WebSocket으로 프레임 전송
    with client.websocket_connect("/ws/video") as ws:
        for _ in range(5):
            ws.send_bytes(jpeg)
            ws.receive_json()

    # 2) 세션 목록 조회
    sessions = client.get("/api/sessions").json()
    assert len(sessions) >= 1
    sid = sessions[0]["id"]

    # 3) 세션 상세 조회
    detail = client.get(f"/api/sessions/{sid}").json()
    assert detail["summary"]["total_logs"] >= 5
    assert detail["summary"]["dominant_emotion"] == "Happy"

    # 4) 감정 로그 조회
    emotions = client.get(f"/api/sessions/{sid}/emotions").json()
    assert len(emotions) >= 5
    assert all(e["emotion"] == "Happy" for e in emotions)

    # 5) 통계 조회
    stats = client.get("/api/stats").json()
    assert stats["total_sessions"] >= 1
    assert stats["total_logs"] >= 5
```

- [ ] **Step 2: 테스트 통과 확인**

Run: `pytest tests/test_server.py::test_full_flow_websocket_to_api -v`
Expected: PASS

- [ ] **Step 3: 전체 테스트 스위트 통과 확인**

Run: `pytest tests/ -v`
Expected: 모든 테스트 PASS

- [ ] **Step 4: 커밋**

```bash
git add tests/test_server.py
git commit -m "Stage 4.8: 통합 테스트 (WebSocket → DB → API 전체 흐름)"
```
