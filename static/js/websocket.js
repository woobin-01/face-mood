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
            }).catch((err) => {
                // arrayBuffer() 실패 시 백프레셔 플래그를 풀어 다음 프레임 재전송 가능하게
                console.error("WS sendFrame error", err);
                this.waitingForAck = false;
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
