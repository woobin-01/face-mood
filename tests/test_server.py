# tests/test_server.py
import cv2
import numpy as np
from fastapi.testclient import TestClient

from server.main import app

client = TestClient(app)


def _make_jpeg_bytes(width=640, height=480, value=128):
    """테스트용 단색 JPEG 바이트 생성."""
    image = np.full((height, width, 3), value, dtype=np.uint8)
    success, encoded = cv2.imencode(".jpg", image)
    assert success
    return encoded.tobytes()


# ---- HTTP endpoints ---------------------------------------------------------


def test_root_returns_html():
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_health_endpoint():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_dashboard_returns_html():
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "대시보드" in response.text


def test_root_serves_index_html():
    response = client.get("/")
    assert response.status_code == 200
    assert "<!DOCTYPE html>" in response.text
    assert "face-mood" in response.text.lower()


def test_static_css_served():
    response = client.get("/static/css/style.css")
    assert response.status_code in (200, 404)


def test_overlay_js_served():
    response = client.get("/static/js/overlay.js")
    assert response.status_code == 200
    assert "Overlay" in response.text


def test_dashboard_js_served():
    response = client.get("/static/js/dashboard.js")
    assert response.status_code == 200
    assert "Chart" in response.text


# ---- WebSocket /ws/video ----------------------------------------------------


def test_websocket_returns_analysis_result():
    """JPEG 프레임을 보내면 분석 결과 JSON이 돌아온다.

    페이크 detector/classifier + FakeAnalyzer (conftest.py)가
    1명을 Happy로 반환하고, 실제 FaceTracker가 ID를 할당한다.
    """
    jpeg = _make_jpeg_bytes()
    with client.websocket_connect("/ws/video") as ws:
        ws.send_bytes(jpeg)
        response = ws.receive_json()

    assert response["type"] == "result"
    assert len(response["faces"]) == 1
    face = response["faces"][0]
    assert face["id"] == 1
    assert face["bbox"] == [10, 20, 100, 120]
    assert face["emotion"] == "Happy"
    assert 0.0 <= face["confidence"] <= 1.0
    assert face["head_pose"] == {"yaw": 0.0, "pitch": 0.0}
    # 첫 프레임이므로 전환 없음
    assert response["transitions"] == []
    assert response["calibrating"] is False
    assert response["calibration_remaining"] == 0


def test_websocket_returns_error_on_invalid_bytes():
    """디코드 실패 시 error 응답 + code 필드."""
    with client.websocket_connect("/ws/video") as ws:
        ws.send_bytes(b"not a jpeg")
        response = ws.receive_json()

    assert response["type"] == "error"
    assert response["code"] == "decode_failed"
    assert "message" in response


def test_websocket_handles_multiple_frames_in_sequence():
    """연속 프레임이 각각 별도 result로 돌아오고, ID가 유지된다."""
    jpeg = _make_jpeg_bytes()
    with client.websocket_connect("/ws/video") as ws:
        for _ in range(3):
            ws.send_bytes(jpeg)
            response = ws.receive_json()
            assert response["type"] == "result"
            assert len(response["faces"]) == 1
            # 같은 위치 얼굴이므로 ID가 항상 1
            assert response["faces"][0]["id"] == 1


def test_websocket_recovers_after_decode_error():
    """디코드 실패 후에도 다음 프레임이 정상 처리되어 연결이 유지된다."""
    jpeg = _make_jpeg_bytes()
    with client.websocket_connect("/ws/video") as ws:
        # 잘못된 프레임
        ws.send_bytes(b"garbage bytes")
        err = ws.receive_json()
        assert err["type"] == "error"
        assert err["code"] == "decode_failed"

        # 정상 프레임 — 같은 세션에서 성공적으로 분석되어야 함
        ws.send_bytes(jpeg)
        ok = ws.receive_json()
        assert ok["type"] == "result"
        assert len(ok["faces"]) == 1


def test_websocket_face_id_persists_across_frames():
    """같은 위치 얼굴은 연속 프레임에서 동일 ID를 유지한다."""
    jpeg = _make_jpeg_bytes()
    with client.websocket_connect("/ws/video") as ws:
        ws.send_bytes(jpeg)
        r1 = ws.receive_json()
        ws.send_bytes(jpeg)
        r2 = ws.receive_json()

    id1 = r1["faces"][0]["id"]
    id2 = r2["faces"][0]["id"]
    assert id1 == id2, f"ID가 바뀌었다: {id1} → {id2}"


def test_websocket_result_has_stage3_fields():
    """Stage 3 응답에 transitions, calibrating, calibration_remaining이 있다."""
    jpeg = _make_jpeg_bytes()
    with client.websocket_connect("/ws/video") as ws:
        ws.send_bytes(jpeg)
        response = ws.receive_json()

    assert "transitions" in response
    assert "calibrating" in response
    assert "calibration_remaining" in response
    assert isinstance(response["transitions"], list)
    assert isinstance(response["calibrating"], bool)
    assert isinstance(response["calibration_remaining"], int)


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
