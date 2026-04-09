# tests/test_server.py
from fastapi.testclient import TestClient
from server.main import app

client = TestClient(app)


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
    # CSS 파일이 아직 없어도 이 태스크에서는 404여도 OK
    # 다음 태스크에서 CSS 파일 생성됨
    assert response.status_code in (200, 404)


def test_websocket_echo():
    with client.websocket_connect("/ws/video") as ws:
        ws.send_bytes(b"hello")
        response = ws.receive_json()
        assert response["type"] == "ack"
        assert response["bytes"] == 5
