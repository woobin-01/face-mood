# server/main.py
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
INDEX_HTML = STATIC_DIR / "index.html"

app = FastAPI(title="Face Mood")

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index():
    return FileResponse(INDEX_HTML)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.websocket("/ws/video")
async def video_socket(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            frame_bytes = await websocket.receive_bytes()
            await websocket.send_json({
                "type": "ack",
                "bytes": len(frame_bytes),
            })
    except WebSocketDisconnect:
        return
