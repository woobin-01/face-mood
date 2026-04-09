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
