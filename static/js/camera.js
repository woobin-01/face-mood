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
                        width: { ideal: 640 },
                        height: { ideal: 480 },
                        aspectRatio: { ideal: 4 / 3 },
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
            // 비디오가 준비되지 않았으면(HAVE_CURRENT_DATA 미만) 빈 프레임 전송 방지
            if (this.video.readyState < 2) return Promise.resolve(null);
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
            // 이미 스트리밍 중이면 중복 타이머 방지
            if (this.timerId) return;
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
            this.onFrame = null;
        }

        stop() {
            this.stopStreaming();
            if (this.stream) {
                this.stream.getTracks().forEach((t) => t.stop());
                this.stream = null;
            }
            this.video.srcObject = null;
        }
    }

    window.Camera = Camera;
})();
