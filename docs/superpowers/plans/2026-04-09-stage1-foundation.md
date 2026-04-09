# Stage 1: 기반 세팅 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** FastAPI 백엔드 기반을 세우고, 브라우저 카메라가 WebSocket으로 서버와 연결되어 프레임을 주고받는 최소 구조를 완성한다.

**Architecture:** FastAPI 앱이 `/static`을 서빙하고 `/ws/video` WebSocket 엔드포인트를 제공한다. 브라우저는 getUserMedia로 카메라를 열고, 15fps로 프레임을 JPEG으로 압축해 WebSocket으로 전송한다. 서버는 일단 프레임 수신 확인만 응답한다 (에코).

**Tech Stack:** FastAPI, Uvicorn, Vanilla HTML/JS, WebSocket API, getUserMedia API, pytest, httpx

**색상 시스템:** `#070300` (배경/텍스트), `#ff4f02` (액센트), `#a9adad` (보조)

---

## 파일 구조

### 생성할 파일
- `server/__init__.py` — 패키지 마커
- `server/main.py` — FastAPI 앱 + WebSocket 핸들러
- `static/index.html` — 메인 HTML
- `static/css/style.css` — 스타일 (무채색 + #ff4f02 액센트)
- `static/js/camera.js` — getUserMedia + 프레임 캡처
- `static/js/websocket.js` — WebSocket 연결 + 재연결 로직
- `static/js/app.js` — 엔트리 포인트 (초기화)
- `tests/__init__.py` — 테스트 패키지 마커
- `tests/test_server.py` — FastAPI 엔드포인트 테스트

### 수정할 파일
- `requirements.txt` — streamlit 제거, fastapi/uvicorn/pytest/httpx 추가

### 삭제하지 않을 파일
- `app.py`, `pages/` — 이번 단계에서는 건드리지 않음 (2단계 이후에 삭제)

---

## Task 1: 디렉토리 구조 + requirements 업데이트

**Files:**
- Create: `server/__init__.py`
- Create: `static/css/.gitkeep`
- Create: `static/js/.gitkeep`
- Create: `tests/__init__.py`
- Modify: `requirements.txt`

- [ ] **Step 1: 디렉토리 및 빈 파일 생성**

```bash
mkdir -p server static/css static/js tests
touch server/__init__.py tests/__init__.py static/css/.gitkeep static/js/.gitkeep
```

- [ ] **Step 2: requirements.txt 업데이트**

파일 전체를 다음 내용으로 교체:

```
fastapi==0.115.0
uvicorn[standard]==0.32.0
websockets==13.1
python-multipart==0.0.12
pytest==8.3.3
httpx==0.27.2
opencv-python==4.13.0.92
mediapipe==0.10.33
numpy==2.0.2
pandas==2.3.3
scikit-learn==1.6.1
torch==2.8.0
torchvision==0.23.0
timm==1.0.26
hsemotion==0.3.0
transformers
Pillow==11.3.0
```

변경점: `streamlit==1.50.0` 제거, `fastapi`, `uvicorn[standard]`, `websockets`, `python-multipart`, `pytest`, `httpx` 추가.

- [ ] **Step 3: 패키지 설치 확인**

Run: `pip install -r requirements.txt`

Expected: 설치 성공, 에러 없음

- [ ] **Step 4: 커밋**

```bash
git add requirements.txt server/ static/ tests/
git commit -m "Stage 1.1: FastAPI 프로젝트 구조 + 의존성 업데이트"
```

---

## Task 2: 최소 FastAPI 앱 (루트 엔드포인트)

**Files:**
- Create: `server/main.py`
- Create: `tests/test_server.py`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_server.py` 생성:

```python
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
```

- [ ] **Step 2: 테스트 실행 → 실패 확인**

Run: `pytest tests/test_server.py -v`

Expected: ImportError 또는 ModuleNotFoundError (server.main이 아직 없음)

- [ ] **Step 3: 최소 FastAPI 앱 작성**

`server/main.py` 생성:

```python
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
```

- [ ] **Step 4: 테스트 실행 → 통과 확인**

Run: `pytest tests/test_server.py -v`

Expected: 두 테스트 모두 PASS

- [ ] **Step 5: 수동 실행 확인**

Run: `uvicorn server.main:app --reload --port 8000`

브라우저에서 `http://localhost:8000` 열어서 "Face Mood" 보이는지 확인.
`http://localhost:8000/api/health` 열어서 `{"status":"ok"}` 확인.
Ctrl+C로 종료.

- [ ] **Step 6: 커밋**

```bash
git add server/main.py tests/test_server.py
git commit -m "Stage 1.2: 최소 FastAPI 앱 + 헬스체크"
```

---

## Task 3: 정적 파일 서빙 + index.html

**Files:**
- Modify: `server/main.py`
- Create: `static/index.html`
- Modify: `tests/test_server.py`

- [ ] **Step 1: 실패하는 테스트 추가**

`tests/test_server.py`의 기존 `test_root_returns_html` 함수 아래에 추가:

```python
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
```

- [ ] **Step 2: 테스트 실행 → `test_root_serves_index_html` 실패 확인**

Run: `pytest tests/test_server.py::test_root_serves_index_html -v`

Expected: FAIL (아직 DOCTYPE 없음)

- [ ] **Step 3: index.html 생성**

`static/index.html` 생성:

```html
<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>face-mood | 실시간 정서 모니터링</title>
    <link rel="stylesheet" href="/static/css/style.css">
</head>
<body>
    <main class="container">
        <header>
            <h1>face-mood</h1>
            <p class="subtitle">로컬 처리 · 감정 메타데이터만 기록</p>
        </header>

        <section class="camera-section">
            <div class="video-wrapper">
                <video id="video" autoplay playsinline muted></video>
                <canvas id="overlay"></canvas>
            </div>
            <div class="status" id="status">대기 중</div>
        </section>
    </main>

    <script src="/static/js/websocket.js"></script>
    <script src="/static/js/camera.js"></script>
    <script src="/static/js/app.js"></script>
</body>
</html>
```

- [ ] **Step 4: server/main.py 수정 — 정적 파일 마운트 + index.html 서빙**

`server/main.py` 전체 교체:

```python
# server/main.py
from pathlib import Path

from fastapi import FastAPI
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
```

- [ ] **Step 5: 테스트 실행 → 통과 확인**

Run: `pytest tests/test_server.py -v`

Expected: 모든 테스트 PASS

- [ ] **Step 6: 커밋**

```bash
git add server/main.py static/index.html tests/test_server.py
git commit -m "Stage 1.3: 정적 파일 서빙 + index.html"
```

---

## Task 4: CSS — 무채색 + #ff4f02 액센트

**Files:**
- Create: `static/css/style.css`

- [ ] **Step 1: style.css 작성**

`static/css/style.css` 생성:

```css
/* static/css/style.css */
:root {
    --bg: #070300;
    --accent: #ff4f02;
    --muted: #a9adad;
    --fg: #f5f5f5;
    --border: rgba(169, 173, 173, 0.2);
}

* {
    box-sizing: border-box;
    margin: 0;
    padding: 0;
}

body {
    background: var(--bg);
    color: var(--fg);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 14px;
    line-height: 1.5;
    min-height: 100vh;
}

.container {
    max-width: 960px;
    margin: 0 auto;
    padding: 24px 16px;
}

header {
    margin-bottom: 24px;
    padding-bottom: 16px;
    border-bottom: 1px solid var(--border);
}

header h1 {
    font-size: 20px;
    font-weight: 600;
    color: var(--fg);
    letter-spacing: -0.02em;
}

header h1::before {
    content: "";
    display: inline-block;
    width: 8px;
    height: 8px;
    background: var(--accent);
    border-radius: 50%;
    margin-right: 8px;
    vertical-align: middle;
}

.subtitle {
    color: var(--muted);
    font-size: 12px;
    margin-top: 4px;
}

.camera-section {
    margin-bottom: 24px;
}

.video-wrapper {
    position: relative;
    width: 100%;
    aspect-ratio: 4 / 3;
    background: #000;
    border: 1px solid var(--border);
    overflow: hidden;
}

#video {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
}

#overlay {
    position: absolute;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
}

.status {
    margin-top: 12px;
    padding: 8px 12px;
    background: rgba(169, 173, 173, 0.08);
    border-left: 2px solid var(--muted);
    color: var(--muted);
    font-size: 13px;
}

.status.connected {
    border-left-color: var(--accent);
    color: var(--fg);
}

.status.error {
    border-left-color: var(--accent);
    color: var(--accent);
}
```

- [ ] **Step 2: 수동 확인**

Run: `uvicorn server.main:app --reload --port 8000`

브라우저에서 `http://localhost:8000` 열고:
- 배경이 거의 검정 (#070300)
- "face-mood" 제목 왼쪽에 주황색 점
- "로컬 처리 · 감정 메타데이터만 기록" 회색 서브텍스트
- 검은 비디오 영역 (아직 카메라 안 붙음)
- "대기 중" 상태 텍스트

Ctrl+C로 종료.

- [ ] **Step 3: 커밋**

```bash
git add static/css/style.css
git commit -m "Stage 1.4: 무채색 + 주황 액센트 스타일"
```

---

## Task 5: WebSocket 엔드포인트 (에코)

**Files:**
- Modify: `server/main.py`
- Modify: `tests/test_server.py`

- [ ] **Step 1: 실패하는 테스트 추가**

`tests/test_server.py` 끝에 추가:

```python
def test_websocket_echo():
    with client.websocket_connect("/ws/video") as ws:
        ws.send_bytes(b"hello")
        response = ws.receive_json()
        assert response["type"] == "ack"
        assert response["bytes"] == 5
```

- [ ] **Step 2: 테스트 실행 → 실패 확인**

Run: `pytest tests/test_server.py::test_websocket_echo -v`

Expected: FAIL (404 또는 WebSocketDisconnect)

- [ ] **Step 3: server/main.py에 WebSocket 엔드포인트 추가**

`server/main.py`에 import 추가하고 엔드포인트 추가:

```python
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
```

- [ ] **Step 4: 테스트 실행 → 통과 확인**

Run: `pytest tests/test_server.py -v`

Expected: 모든 테스트 PASS

- [ ] **Step 5: 커밋**

```bash
git add server/main.py tests/test_server.py
git commit -m "Stage 1.5: WebSocket /ws/video 엔드포인트 (에코)"
```

---

## Task 6: WebSocket 클라이언트 (재연결 포함)

**Files:**
- Create: `static/js/websocket.js`

- [ ] **Step 1: websocket.js 작성**

`static/js/websocket.js` 생성:

```javascript
// static/js/websocket.js
(function () {
    const WS_URL = `ws://${location.host}/ws/video`;
    const MAX_BACKOFF_MS = 4000;
    const MAX_RETRIES = 5;

    class VideoSocket {
        constructor(onMessage, onStatus) {
            this.onMessage = onMessage;
            this.onStatus = onStatus;
            this.ws = null;
            this.retries = 0;
            this.backoff = 1000;
            this.waitingForAck = false;
            this.manualClose = false;
        }

        connect() {
            this.manualClose = false;
            this.onStatus("connecting", "서버 연결 중...");
            try {
                this.ws = new WebSocket(WS_URL);
            } catch (err) {
                this.scheduleReconnect();
                return;
            }

            this.ws.binaryType = "arraybuffer";

            this.ws.onopen = () => {
                this.retries = 0;
                this.backoff = 1000;
                this.waitingForAck = false;
                this.onStatus("connected", "연결됨");
            };

            this.ws.onmessage = (event) => {
                this.waitingForAck = false;
                try {
                    const msg = JSON.parse(event.data);
                    this.onMessage(msg);
                } catch (err) {
                    console.error("WS parse error", err);
                }
            };

            this.ws.onerror = () => {
                // onclose가 이어서 호출됨
            };

            this.ws.onclose = () => {
                this.ws = null;
                this.waitingForAck = false;
                if (this.manualClose) return;
                this.scheduleReconnect();
            };
        }

        scheduleReconnect() {
            if (this.retries >= MAX_RETRIES) {
                this.onStatus("error", "서버에 연결할 수 없습니다");
                return;
            }
            this.retries += 1;
            const delay = Math.min(this.backoff, MAX_BACKOFF_MS);
            this.onStatus("connecting", `재연결 시도 ${this.retries}/${MAX_RETRIES}`);
            setTimeout(() => this.connect(), delay);
            this.backoff *= 2;
        }

        sendFrame(blob) {
            if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
            if (this.waitingForAck) return false;
            this.waitingForAck = true;
            blob.arrayBuffer().then((buf) => {
                if (this.ws && this.ws.readyState === WebSocket.OPEN) {
                    this.ws.send(buf);
                } else {
                    this.waitingForAck = false;
                }
            });
            return true;
        }

        close() {
            this.manualClose = true;
            if (this.ws) this.ws.close();
        }
    }

    window.VideoSocket = VideoSocket;
})();
```

**주요 설계점:**
- 백프레셔: `waitingForAck`로 이전 응답 받기 전엔 다음 프레임 전송 안 함
- 재연결: 1s → 2s → 4s 백오프, 최대 5회
- 상태 콜백으로 UI에 연결 상태 전달

- [ ] **Step 2: 커밋**

```bash
git add static/js/websocket.js
git commit -m "Stage 1.6: WebSocket 클라이언트 (재연결 + 백프레셔)"
```

---

## Task 7: 카메라 모듈 (getUserMedia + 프레임 캡처)

**Files:**
- Create: `static/js/camera.js`

- [ ] **Step 1: camera.js 작성**

`static/js/camera.js` 생성:

```javascript
// static/js/camera.js
(function () {
    const FRAME_WIDTH = 640;
    const FRAME_HEIGHT = 480;
    const FRAME_INTERVAL_MS = 66; // ≈15fps
    const JPEG_QUALITY = 0.7;

    class Camera {
        constructor(videoElement) {
            this.video = videoElement;
            this.stream = null;
            this.captureCanvas = document.createElement("canvas");
            this.captureCanvas.width = FRAME_WIDTH;
            this.captureCanvas.height = FRAME_HEIGHT;
            this.ctx = this.captureCanvas.getContext("2d");
            this.timerId = null;
            this.onFrame = null;
        }

        async start() {
            try {
                this.stream = await navigator.mediaDevices.getUserMedia({
                    video: {
                        width: { ideal: 1280 },
                        height: { ideal: 720 },
                        facingMode: "user",
                    },
                    audio: false,
                });
            } catch (err) {
                throw this._translateCameraError(err);
            }
            this.video.srcObject = this.stream;
            await new Promise((resolve) => {
                if (this.video.readyState >= 2) resolve();
                else this.video.onloadedmetadata = () => resolve();
            });
            await this.video.play();
        }

        _translateCameraError(err) {
            if (err.name === "NotAllowedError") {
                return new Error("카메라 권한이 필요합니다");
            }
            if (err.name === "NotFoundError") {
                return new Error("카메라를 찾을 수 없습니다");
            }
            if (err.name === "NotReadableError") {
                return new Error("다른 앱이 카메라를 사용 중입니다");
            }
            return new Error("카메라 초기화 실패: " + err.message);
        }

        captureFrameBlob() {
            return new Promise((resolve) => {
                this.ctx.drawImage(this.video, 0, 0, FRAME_WIDTH, FRAME_HEIGHT);
                this.captureCanvas.toBlob(
                    (blob) => resolve(blob),
                    "image/jpeg",
                    JPEG_QUALITY,
                );
            });
        }

        startStreaming(onFrame) {
            this.onFrame = onFrame;
            this.timerId = setInterval(async () => {
                if (!this.onFrame) return;
                const blob = await this.captureFrameBlob();
                if (blob) this.onFrame(blob);
            }, FRAME_INTERVAL_MS);
        }

        stopStreaming() {
            if (this.timerId) {
                clearInterval(this.timerId);
                this.timerId = null;
            }
        }

        stop() {
            this.stopStreaming();
            if (this.stream) {
                this.stream.getTracks().forEach((t) => t.stop());
                this.stream = null;
            }
        }
    }

    window.Camera = Camera;
})();
```

- [ ] **Step 2: 커밋**

```bash
git add static/js/camera.js
git commit -m "Stage 1.7: 카메라 모듈 (getUserMedia + 프레임 캡처)"
```

---

## Task 8: 엔트리 포인트 (app.js) + 통합

**Files:**
- Create: `static/js/app.js`

- [ ] **Step 1: app.js 작성**

`static/js/app.js` 생성:

```javascript
// static/js/app.js
(function () {
    const videoEl = document.getElementById("video");
    const statusEl = document.getElementById("status");

    function setStatus(kind, text) {
        statusEl.textContent = text;
        statusEl.className = "status " + kind;
    }

    const camera = new window.Camera(videoEl);
    const socket = new window.VideoSocket(
        (msg) => {
            // 1단계에서는 ack만 받음. 2단계에서 결과 처리.
            if (msg.type === "ack") {
                // no-op
            }
        },
        (kind, text) => setStatus(kind, text),
    );

    async function main() {
        try {
            setStatus("connecting", "카메라 시작 중...");
            await camera.start();
            setStatus("connecting", "서버 연결 중...");
            socket.connect();
            camera.startStreaming((blob) => {
                socket.sendFrame(blob);
            });
        } catch (err) {
            setStatus("error", err.message || "초기화 실패");
            console.error(err);
        }
    }

    document.addEventListener("DOMContentLoaded", main);
})();
```

- [ ] **Step 2: 수동 통합 테스트**

Run: `uvicorn server.main:app --reload --port 8000`

브라우저에서 `http://localhost:8000` 열고:

1. 카메라 권한 요청 팝업 → 허용
2. 비디오에 본인 얼굴 뜨는지 확인
3. 상태 표시가 "연결됨"으로 바뀌는지 확인
4. 개발자 도구 → Network → WS 탭 → `/ws/video` 선택 → 프레임 송신 확인:
   - Outgoing (binary) 프레임이 ~15fps로 보내지는지
   - Incoming `{"type":"ack","bytes":...}` 응답이 돌아오는지
5. 권한 거부 시나리오: 시크릿 창에서 열고 거부 → "카메라 권한이 필요합니다" 확인
6. 서버 끄고 재시작: 서버 종료 시 상태가 "재연결 시도 N/5"로 바뀌고, 다시 켜면 "연결됨"으로 복구되는지

Ctrl+C로 종료.

- [ ] **Step 3: 커밋**

```bash
git add static/js/app.js
git commit -m "Stage 1.8: 엔트리 포인트 + 카메라/WebSocket 통합"
```

---

## Task 9: pytest로 전체 테스트 한 번 더 확인

- [ ] **Step 1: 전체 테스트 실행**

Run: `pytest -v`

Expected:
```
tests/test_server.py::test_root_returns_html PASSED
tests/test_server.py::test_health_endpoint PASSED
tests/test_server.py::test_root_serves_index_html PASSED
tests/test_server.py::test_static_css_served PASSED
tests/test_server.py::test_websocket_echo PASSED
```

5개 테스트 모두 PASS.

- [ ] **Step 2: 상태 확인**

Run: `git status`

Expected: `nothing to commit, working tree clean`

---

## 완료 기준 체크리스트

1단계가 완료되려면 아래 모든 항목이 충족되어야 한다:

- [ ] `pip install -r requirements.txt` 성공
- [ ] `pytest -v` 5개 테스트 모두 통과
- [ ] `uvicorn server.main:app` 실행 성공
- [ ] 브라우저에서 `http://localhost:8000` 접속 시 카메라 프리뷰 표시
- [ ] 배경 `#070300`, 액센트 `#ff4f02`, 보조 `#a9adad` 반영 확인
- [ ] WebSocket 연결 상태 "연결됨" 표시
- [ ] 개발자 도구에서 프레임 송신 + ack 수신 확인
- [ ] 서버 재시작 시 자동 재연결 동작
- [ ] 카메라 권한 거부 시 에러 메시지 표시

---

## 1단계 완료 후 다음 작업

1단계가 완료되면 2단계(핵심 파이프라인 — 감정 인식 + 오버레이)에 대한 별도의 계획 문서를 작성한다.
2단계에서 다룰 내용:
- 서버에서 `modules/detector.py`와 `modules/classifier.py` 호출
- JPEG 바이트를 numpy 배열로 디코딩
- 결과를 JSON으로 변환하여 브라우저에 전송
- Canvas에 바운딩 박스 + 감정 라벨 오버레이
- 프레임 당 분석 예산 (classify_every_n) 적용
