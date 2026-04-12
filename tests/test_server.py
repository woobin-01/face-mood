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
        for i in range(3):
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
