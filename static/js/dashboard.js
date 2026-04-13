// static/js/dashboard.js
(function () {
    var EMOTION_COLORS = {
        Happy: "#ff4f02",
        Neutral: "#a9adad",
        Sad: "#4a90d9",
        Angry: "#d94452",
        Disgust: "#8b6b4a",
        Fear: "#9b59b6",
        Surprise: "#f5a623",
    };

    var EMOTIONS = ["Happy", "Neutral", "Sad", "Angry", "Disgust", "Fear", "Surprise"];
    var BUCKET_SEC = 30;

    var pieChart = null;
    var lineChart = null;

    function fetchJSON(url) {
        return fetch(url).then(function (res) {
            if (!res.ok) throw new Error(res.statusText);
            return res.json();
        });
    }

    function formatTime(isoStr) {
        var d = new Date(isoStr);
        return d.getHours().toString().padStart(2, "0") + ":" +
               d.getMinutes().toString().padStart(2, "0");
    }

    // --- 요약 카드 ---

    function loadStats() {
        fetchJSON("/api/stats").then(function (stats) {
            document.getElementById("stat-sessions").textContent =
                stats.total_sessions + "개";

            if (stats.last_session) {
                document.getElementById("stat-last-session").textContent =
                    stats.last_session.name;
            }

            var dominant = "-";
            var counts = stats.emotion_counts;
            var maxCount = 0;
            for (var e in counts) {
                if (counts[e] > maxCount) {
                    maxCount = counts[e];
                    dominant = e;
                }
            }
            document.getElementById("stat-dominant").textContent = dominant;
        });
    }

    // --- 세션 드롭다운 ---

    function loadSessions() {
        fetchJSON("/api/sessions").then(function (sessions) {
            var select = document.getElementById("session-select");
            sessions.forEach(function (s) {
                var opt = document.createElement("option");
                opt.value = s.id;
                opt.textContent = s.name + (s.end_time ? "" : " (진행중)");
                select.appendChild(opt);
            });
            if (sessions.length > 0) {
                select.value = sessions[0].id;
                loadSessionData(sessions[0].id);
            }
        });
    }

    // --- 세션 데이터 로드 ---

    function loadSessionData(sessionId) {
        if (!sessionId) {
            document.getElementById("charts-section").hidden = true;
            document.getElementById("transitions-section").hidden = true;
            document.getElementById("empty-state").hidden = false;
            return;
        }

        document.getElementById("empty-state").hidden = true;
        document.getElementById("charts-section").hidden = false;
        document.getElementById("transitions-section").hidden = false;

        Promise.all([
            fetchJSON("/api/sessions/" + sessionId),
            fetchJSON("/api/sessions/" + sessionId + "/emotions"),
            fetchJSON("/api/sessions/" + sessionId + "/transitions"),
        ]).then(function (results) {
            renderPieChart(results[0].summary.emotion_counts);
            renderTimeline(results[1]);
            renderTransitions(results[2]);
        });
    }

    // --- 파이 차트 ---

    function renderPieChart(counts) {
        var labels = [];
        var data = [];
        var colors = [];

        for (var i = 0; i < EMOTIONS.length; i++) {
            var e = EMOTIONS[i];
            if (counts[e]) {
                labels.push(e);
                data.push(counts[e]);
                colors.push(EMOTION_COLORS[e]);
            }
        }

        var ctx = document.getElementById("emotion-pie");
        if (pieChart) pieChart.destroy();

        pieChart = new Chart(ctx, {
            type: "doughnut",
            data: {
                labels: labels,
                datasets: [{
                    data: data,
                    backgroundColor: colors,
                    borderColor: "#070300",
                    borderWidth: 2,
                }],
            },
            options: {
                responsive: true,
                plugins: {
                    legend: {
                        position: "bottom",
                        labels: { color: "#a9adad", font: { size: 12 } },
                    },
                },
            },
        });
    }

    // --- 타임라인 ---

    function bucketEmotions(emotions) {
        if (emotions.length === 0) return { labels: [], datasets: [] };

        var firstTime = new Date(emotions[0].timestamp).getTime();
        var buckets = {};

        emotions.forEach(function (row) {
            var elapsed = (new Date(row.timestamp).getTime() - firstTime) / 1000;
            var bucketKey = Math.floor(elapsed / BUCKET_SEC) * BUCKET_SEC;
            if (!buckets[bucketKey]) {
                buckets[bucketKey] = {};
                EMOTIONS.forEach(function (e) { buckets[bucketKey][e] = 0; });
            }
            if (row.emotion in buckets[bucketKey]) {
                buckets[bucketKey][row.emotion]++;
            }
        });

        var keys = Object.keys(buckets).map(Number).sort(function (a, b) { return a - b; });
        var labels = keys.map(function (k) {
            var m = Math.floor(k / 60);
            var s = k % 60;
            return m + ":" + s.toString().padStart(2, "0");
        });

        var datasets = EMOTIONS.map(function (e) {
            return {
                label: e,
                data: keys.map(function (k) { return buckets[k][e]; }),
                borderColor: EMOTION_COLORS[e],
                backgroundColor: "transparent",
                borderWidth: 2,
                pointRadius: 0,
                tension: 0.3,
            };
        }).filter(function (ds) {
            return ds.data.some(function (v) { return v > 0; });
        });

        return { labels: labels, datasets: datasets };
    }

    function renderTimeline(emotions) {
        var result = bucketEmotions(emotions);
        var ctx = document.getElementById("emotion-timeline");
        if (lineChart) lineChart.destroy();

        lineChart = new Chart(ctx, {
            type: "line",
            data: { labels: result.labels, datasets: result.datasets },
            options: {
                responsive: true,
                scales: {
                    x: {
                        ticks: { color: "#a9adad", font: { size: 11 } },
                        grid: { color: "rgba(169,173,173,0.1)" },
                    },
                    y: {
                        beginAtZero: true,
                        ticks: { color: "#a9adad", font: { size: 11 } },
                        grid: { color: "rgba(169,173,173,0.1)" },
                    },
                },
                plugins: {
                    legend: {
                        position: "bottom",
                        labels: { color: "#a9adad", font: { size: 12 } },
                    },
                },
            },
        });
    }

    // --- 전환 목록 ---

    function renderTransitions(transitions) {
        var list = document.getElementById("transitions-list");
        list.innerHTML = "";

        if (transitions.length === 0) {
            list.innerHTML = '<div class="empty-state"><p>감정 전환 기록이 없습니다.</p></div>';
            return;
        }

        transitions.forEach(function (tr) {
            var item = document.createElement("div");
            item.className = "transition-item";
            item.innerHTML =
                '<span class="transition-time">' + formatTime(tr.timestamp) + "</span>" +
                '<span class="transition-face">Face#' + tr.face_id + "</span>" +
                '<span>' + tr.from_emotion + "</span>" +
                '<span class="transition-arrow">\u2192</span>' +
                '<span>' + tr.to_emotion + "</span>";
            list.appendChild(item);
        });
    }

    // --- 초기화 ---

    document.addEventListener("DOMContentLoaded", function () {
        loadStats();
        loadSessions();

        document.getElementById("session-select").addEventListener("change", function () {
            loadSessionData(this.value);
        });
    });
})();
