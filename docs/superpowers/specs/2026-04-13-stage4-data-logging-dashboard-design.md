# Stage 4: 데이터 로깅 + 대시보드 설계

## 목표

실시간 감정 분석 결과를 SQLite에 기록하고, 웹 대시보드에서 세션별 감정 통계를 시각화한다.

## 배경

Stage 1~3에서 카메라 → 감지 → 분류 → 추적 → 랜드마크 보정 → WebSocket → Canvas 오버레이 파이프라인이 완성되었다. 하지만 세션이 끝나면 데이터가 사라진다. MVP로서 "이 제품이 뭘 해주는지" 보여주려면 감정 데이터를 저장하고 시각화하는 기능이 필요하다.

## 아키텍처

MPA (Multi-Page Application) 구조. 빌드 도구 없이 `static/` 디렉토리에 HTML/JS 파일을 추가한다.

```
static/
├── index.html          ← 기존 (실시간 카메라)
├── dashboard.html      ← 신규 (대시보드)
├── js/
│   ├── app.js, camera.js, overlay.js, websocket.js  ← 기존
│   └── dashboard.js    ← 신규 (Chart.js 차트 렌더링)
└── css/
    └── style.css       ← 기존 확장
```

Chart.js는 CDN으로 로드한다.

## 섹션 1: DB 연결 (파이프라인 ↔ EmotionLogger)

`modules/database.py`의 EmotionLogger는 이미 구현되어 있다 (세션, 감정 로그, 전환, 이벤트, 배치 쓰기). 파이프라인에서 호출만 연결하면 된다.

### 데이터 흐름

```
WebSocket 연결 시 → session 시작 (EmotionLogger.start_session)
매 프레임 결과  → emotion 로그 기록 (EmotionLogger.log)
감정 전환 발생  → transition 기록 (EmotionLogger.log_transition)
WebSocket 끊김  → session 종료 (EmotionLogger.end_session) + flush
```

### 설계 결정

| 결정 | 선택 | 이유 |
|------|------|------|
| EmotionLogger 위치 | `state.py` 싱글톤 | detector/classifier와 동일 패턴. 연결 간 DB 커넥션 재사용 |
| 기록 주기 | 매 프레임 (배치 버퍼가 알아서 조절) | EmotionLogger에 이미 50건/5초 배치 쓰기 구현됨 |
| 세션 이름 | 자동 생성 (`"Session YYYY-MM-DD HH:MM"`) | MVP에서 수동 입력은 불필요 |
| flush 타이밍 | disconnect 시 + 주기적 | 데이터 유실 방지 |

## 섹션 2: REST API

대시보드가 데이터를 가져올 엔드포인트. `server/main.py`에 추가한다.

| 메서드 | 경로 | 응답 | 용도 |
|--------|------|------|------|
| `GET` | `/api/sessions` | `[{id, name, start_time, end_time}, ...]` | 세션 목록 (최근 50개) |
| `GET` | `/api/sessions/{id}` | `{id, name, start_time, end_time, summary}` | 세션 상세 + 감정 통계 |
| `GET` | `/api/sessions/{id}/emotions` | `[{timestamp, emotion, face_id, face_count}, ...]` | 세션 감정 로그 (타임라인 차트용) |
| `GET` | `/api/sessions/{id}/transitions` | `[{timestamp, face_id, from_emotion, to_emotion}, ...]` | 감정 전환 이벤트 |
| `GET` | `/api/stats` | `{emotion_counts, total_sessions, ...}` | 전체 통계 (대시보드 요약용) |

### summary 구조

```json
{
  "emotion_counts": {"Happy": 120, "Neutral": 85, "Sad": 15},
  "dominant_emotion": "Happy",
  "total_logs": 220,
  "duration_sec": 1800
}
```

### 설계 결정

| 결정 | 선택 | 이유 |
|------|------|------|
| summary 계산 위치 | API 응답 시 DB에서 집계 | 별도 테이블 불필요. SQLite COUNT/GROUP BY로 충분 |
| 페이지네이션 | limit 파라미터 (기본 50) | MVP에 커서 기반은 과함 |
| 현재 활성 세션 | `/api/sessions`에 `end_time=null`로 식별 | 별도 엔드포인트 불필요 |

## 섹션 3: 대시보드 UI

### 레이아웃

```
┌─────────────────────────────────────────────────┐
│  nav: [실시간 모니터링]  [대시보드]               │
├─────────────────────────────────────────────────┤
│  ┌─ 요약 카드 ──────────────────────────────┐   │
│  │  총 세션 수  │  마지막 세션  │  주요 감정  │   │
│  └──────────────────────────────────────────┘   │
│  ┌─ 세션 선택 ─────────────────────────────┐    │
│  │  ▼ 세션 드롭다운 (최근 50개)             │    │
│  └─────────────────────────────────────────┘    │
│  ┌─ 감정 분포 (파이) ─┐  ┌─ 타임라인 (라인) ─┐  │
│  │    Chart.js Pie    │  │  Chart.js Line    │  │
│  └────────────────────┘  └───────────────────┘  │
│  ┌─ 최근 감정 전환 ────────────────────────┐    │
│  │  14:03  Face#1  Neutral → Happy          │    │
│  │  14:05  Face#2  Happy → Sad              │    │
│  └──────────────────────────────────────────┘   │
└─────────────────────────────────────────────────┘
```

### 차트 상세

| 차트 | 타입 | 데이터 소스 | 용도 |
|------|------|------------|------|
| 감정 분포 | Doughnut | `summary.emotion_counts` | 세션 전체 감정 비율 |
| 타임라인 | Line | `emotions` 로그 timestamp별 | 시간 흐름에 따른 감정 변화 |

### 감정별 색상

```
Happy:    #ff4f02 (accent)
Neutral:  #a9adad (muted)
Sad:      #4a90d9
Angry:    #d94452
Disgust:  #8b6b4a
Fear:     #9b59b6
Surprise: #f5a623
```

### 동작 흐름

1. 페이지 로드 → `GET /api/stats`로 요약 카드 렌더링
2. `GET /api/sessions`로 드롭다운 채움 (가장 최근 세션 자동 선택)
3. 세션 선택 → 3개 API 병렬 호출
4. 차트 렌더링 + 전환 목록 표시

## 섹션 4: 네비게이션

양쪽 페이지에 동일한 `<nav>` 추가. 현재 페이지에 `.active` 클래스. 기존 디자인 시스템(`--bg`, `--accent`, `--muted`) 유지.

라우팅: `server/main.py`에 `GET /dashboard → FileResponse(dashboard.html)` 추가.

## 파일 변경 목록

| 파일 | 변경 | 내용 |
|------|------|------|
| `server/state.py` | 수정 | `EmotionLogger` 싱글톤 추가 |
| `server/main.py` | 수정 | DB 연결 + REST API 5개 + 대시보드 라우트 |
| `static/index.html` | 수정 | `<nav>` 추가 |
| `static/dashboard.html` | 신규 | 대시보드 페이지 |
| `static/js/dashboard.js` | 신규 | Chart.js 차트 렌더링 + API 호출 |
| `static/css/style.css` | 수정 | nav, 대시보드 레이아웃 스타일 추가 |
| `modules/database.py` | 수정 | `get_session_summary()` 메서드 추가 |
| `tests/` | 수정/신규 | REST API 테스트 + DB 연동 테스트 |

## 변경하지 않는 파일

- `modules/detector.py`, `classifier.py`, `landmark_analyzer.py`, `face_tracker.py`
- `static/js/app.js`, `camera.js`, `overlay.js`, `websocket.js`
- `server/pipeline.py`
