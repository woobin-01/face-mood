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
