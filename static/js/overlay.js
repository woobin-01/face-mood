// static/js/overlay.js
(function () {
    var FRAME_WIDTH = 640;   // 분석 좌표계 (server/pipeline 기준)
    var FRAME_HEIGHT = 480;
    var BOX_COLOR = "#ff4f02";
    var LABEL_BG = "#ff4f02";
    var LABEL_FG = "#070300";
    var FONT = '13px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';

    function Overlay(canvasElement, videoElement) {
        this.canvas = canvasElement;
        this.video = videoElement;
        this.ctx = canvasElement.getContext("2d");
        this.lastFaces = [];
    }

    Overlay.prototype.update = function (faces) {
        this.lastFaces = Array.isArray(faces) ? faces : [];
        this.draw();
    };

    Overlay.prototype.clear = function () {
        this.lastFaces = [];
        this._resize();
        this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    };

    Overlay.prototype._resize = function () {
        // 캔버스 픽셀 크기를 video element의 표시 크기에 동기화.
        // CSS로 100%x100%를 잡아도 픽셀 해상도는 별도로 맞춰야
        // 오버레이가 흐릿하지 않다.
        var w = this.video.clientWidth;
        var h = this.video.clientHeight;
        if (w === 0 || h === 0) return;
        if (this.canvas.width !== w || this.canvas.height !== h) {
            this.canvas.width = w;
            this.canvas.height = h;
        }
    };

    Overlay.prototype.draw = function () {
        this._resize();
        var ctx = this.ctx;
        var cw = this.canvas.width;
        var ch = this.canvas.height;
        if (cw === 0 || ch === 0) return;

        ctx.clearRect(0, 0, cw, ch);

        var scaleX = cw / FRAME_WIDTH;
        var scaleY = ch / FRAME_HEIGHT;

        ctx.lineWidth = 2;
        ctx.strokeStyle = BOX_COLOR;
        ctx.font = FONT;
        ctx.textBaseline = "alphabetic";

        for (var i = 0; i < this.lastFaces.length; i++) {
            var face = this.lastFaces[i];
            if (!face.bbox || face.bbox.length !== 4) continue;

            var x = face.bbox[0];
            var y = face.bbox[1];
            var w = face.bbox[2];
            var h = face.bbox[3];
            var sx = x * scaleX;
            var sy = y * scaleY;
            var sw = w * scaleX;
            var sh = h * scaleY;

            // 바운딩 박스
            ctx.strokeRect(sx, sy, sw, sh);

            // 라벨 텍스트
            var conf = typeof face.confidence === "number" ? face.confidence : 0;
            var idPrefix = typeof face.id === "number" ? "#" + face.id + " " : "";
            var label = idPrefix + face.emotion + " " + (conf * 100).toFixed(0) + "%";
            var padding = 4;
            var textWidth = ctx.measureText(label).width;
            var labelHeight = 18;

            // 라벨이 화면 위로 잘리면 박스 안쪽 위에 그림
            var labelY = sy - labelHeight;
            if (labelY < 0) labelY = sy;

            ctx.fillStyle = LABEL_BG;
            ctx.fillRect(sx, labelY, textWidth + padding * 2, labelHeight);

            ctx.fillStyle = LABEL_FG;
            ctx.fillText(label, sx + padding, labelY + labelHeight - 5);
        }
    };

    window.Overlay = Overlay;
})();
