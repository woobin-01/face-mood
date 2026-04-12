// static/js/app.js
(function () {
    var videoEl;
    var overlayEl;
    var statusEl;

    function setStatus(kind, text) {
        statusEl.textContent = text;
        statusEl.className = "status " + kind;
    }

    function main() {
        videoEl = document.getElementById("video");
        overlayEl = document.getElementById("overlay");
        statusEl = document.getElementById("status");

        var calibBanner = document.getElementById("calibration-banner");
        var calibCount = document.getElementById("calibration-count");

        var camera = new window.Camera(videoEl);
        var overlay = new window.Overlay(overlayEl, videoEl);

        var socket = new window.VideoSocket(
            function (msg) {
                if (msg.type === "result") {
                    overlay.update(msg.faces || []);
                    if (msg.calibrating) {
                        calibBanner.hidden = false;
                        calibCount.textContent = "(" + (msg.calibration_remaining || 0) + ")";
                    } else {
                        calibBanner.hidden = true;
                    }
                } else if (msg.type === "error") {
                    console.warn("server error:", msg.code, msg.message);
                }
            },
            function (kind, text) { setStatus(kind, text); },
        );

        (async function () {
            try {
                setStatus("connecting", "카메라 시작 중...");
                await camera.start();
                setStatus("connecting", "서버 연결 중...");
                socket.connect();
                camera.startStreaming(function (blob) {
                    socket.sendFrame(blob);
                });
            } catch (err) {
                setStatus("error", err.message || "초기화 실패");
                console.error(err);
            }
        })();
    }

    document.addEventListener("DOMContentLoaded", main);
})();
