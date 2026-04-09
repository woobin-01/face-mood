# server/main.py
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

app = FastAPI(title="Face Mood")


@app.get("/", response_class=HTMLResponse)
async def index():
    return "<html><body>Face Mood</body></html>"


@app.get("/api/health")
async def health():
    return {"status": "ok"}
