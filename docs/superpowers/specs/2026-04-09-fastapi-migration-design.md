# Streamlit → FastAPI + Vanilla JS 마이그레이션 설계서

## 1. 개요

Streamlit 기반 실시간 정서 모니터링 시스템을 FastAPI(백엔드) + Vanilla HTML/JS(프론트엔드)로 전환한다.
이후 Flutter로 웹+모바일 앱을 만들 수 있도록 백엔드 API를 깔끔하게 분리한다.

### 전환 이유
- Streamlit의 리런 모델이 실시간 카메라 처리에 부적합
- WebSocket 미지원으로 실시간 데이터 스트리밍 한계
- 배포 유연성 부족, 모바일 앱 확장 불가

### 제약조건
- DB는 나중에 연결. 초기엔 인메모리로 동작
- 로그인 없음
- 부가 스크린 없음. 화면과 UI요소는 최소화
- 색상: 무채색 기반 + 포인트 색상 1가지
  - `#070300` — 블랙 (배경/텍스트)
  - `#ff4f02` — 주황 (포인트 액센트)
  - `#a9adad` — 그레이 (보조/비활성)

### 향후 로드맵
- MVP: Vanilla HTML/JS 프론트엔드
- 이후: Flutter Web + Flutter Mobile로 전환 (같은 백엔드 API 재사용)

---

## 2. 전체 아키텍처

```
┌─────────────────────────────────────────────────┐
│                   Browser (Client)               │
│                                                  │
│  getUserMedia() ──▶ Canvas (프레임 캡처)          │
│                        │                         │
│                   WebSocket                      │
│                   (프레임 전송)                    │
│                        │                         │
│  결과 표시 ◀── WebSocket (감정 결과 수신)          │
│  - 바운딩 박스 오버레이                            │
│  - 감정 라벨/이모지                               │
│  - 피로도/집중도                                  │
│  - 알림                                          │
│  - 실시간 차트                                    │
└────────────────────────┬────────────────────────┘
                         │ WebSocket (binary frames + JSON results)
                         ▼
┌─────────────────────────────────────────────────┐
│               FastAPI Backend                    │
│                                                  │
│  WebSocket /ws/video                             │
│    ├─ detector.find_faces()                      │
│    ├─ landmark_analyzer.analyze()                │
│    ├─ classifier.predict()                       │
│    ├─ face_tracker.update()                      │
│    └─ (나중에) database.log()                     │
│                                                  │
│  REST API                                        │
│    ├─ GET  /api/sessions          세션 목록       │
│    ├─ POST /api/sessions          세션 시작       │
│    ├─ PUT  /api/sessions/{id}/end 세션 종료       │
│    ├─ GET  /api/dashboard/*       통계 데이터     │
│    ├─ DELETE /api/data/*          데이터 삭제     │
│    └─ GET/PUT /api/settings       설정 조회/변경  │
│                                                  │
│  modules/ (기존 그대로 재사용)                     │
│    ├─ detector.py                                │
│    ├─ classifier.py                              │
│    ├─ landmark_analyzer.py                       │
│    ├─ face_tracker.py                            │
│    └─ database.py (나중에 연결)                   │
└─────────────────────────────────────────────────┘
```

**핵심 포인트:**
- 브라우저가 카메라를 잡고, 프레임을 WebSocket으로 백엔드에 전송
- 백엔드는 프레임을 받아서 기존 modules/로 분석하고 결과를 JSON으로 반환
- 오버레이는 브라우저 Canvas에서 직접 그림 (서버가 이미지를 다시 보낼 필요 없음)
- 대시보드/세션 관리는 REST API로 분리

---

## 3. WebSocket 데이터 흐름

### Browser → Server (프레임 전송)

```
Binary: JPEG 바이트 (canvas.toBlob)
약 30~50KB/프레임 (640x480 기준)
전송 주기: ~15fps (66ms 간격)
```

### Server → Browser (분석 결과)

```json
{
  "faces": [
    {
      "id": 1,
      "bbox": [120, 80, 200, 200],
      "emotion": "Happy",
      "emoji": "...",
      "confidence": 0.82,
      "fatigue": "normal",
      "focus_score": 85,
      "looking_at_screen": true,
      "blinks_per_min": 15,
      "negative_duration": 0
    }
  ],
  "summary": {
    "total_faces": 1,
    "mood": "긍정",
    "avg_focus": 85,
    "fatigue_summary": null
  },
  "alerts": [],
  "transitions": [],
  "calibrating": false,
  "calibration_remaining": 0
}
```

### 설계 판단

| 결정 | 이유 |
|------|------|
| 프레임은 JPEG로 전송 | PNG보다 5~10배 작음, 품질 충분 |
| 오버레이는 서버가 안 그림 | 서버는 좌표만 보내고, Canvas가 그림 → 대역폭 절약 + 렌더링 부하 분리 |
| classify_every_n 로직 서버에서 유지 | 클라이언트는 매 프레임 보내되, 서버가 N프레임마다 분류 |
| 캘리브레이션 상태도 전달 | 프론트에서 "캘리브레이션 중" 안내 표시용 |

---

## 4. REST API 설계

### 세션 관리

```
POST   /api/sessions              세션 시작
  요청: { "name": "1교시" }
  응답: { "id": 1, "name": "1교시", "start_time": "..." }

GET    /api/sessions              세션 목록
  쿼리: ?limit=30
  응답: [{ "id": 1, "name": "1교시", "start_time": "...", "end_time": null }, ...]

PUT    /api/sessions/{id}/end     세션 종료
  응답: { "id": 1, "end_time": "..." }
```

### 대시보드 (DB 연결 후)

```
GET    /api/dashboard/summary        요약 지표
  쿼리: ?start=...&end=...&session_id=...

GET    /api/dashboard/distribution   감정 분포

GET    /api/dashboard/timeline       시간대별 변화

GET    /api/dashboard/transitions    감정 전환 패턴

GET    /api/dashboard/negative-peak  부정 감정 피크 시간대
```

### 데이터 관리 (DB 연결 후)

```
DELETE /api/data/purge            기간 기준 삭제
  요청: { "retention_days": 30 }

DELETE /api/data/all              전체 삭제
```

### 설정

```
GET    /api/settings              현재 설정
PUT    /api/settings              설정 변경
  요청/응답: {
    "confidence_threshold": 0.30,
    "smoothing_window": 5,
    "classify_every_n": 2,
    "negative_alert_sec": 60,
    "face_margin": 0.25,
    "blur_threshold": 50.0,
    "debug_mode": false
  }
```

---

## 5. 디렉토리 구조

```
face-mood/
├── server/
│   ├── main.py                  # FastAPI 앱 진입점 + WebSocket 핸들러
│   ├── routes/
│   │   ├── sessions.py          # 세션 관리 API
│   │   ├── dashboard.py         # 대시보드 API (나중에)
│   │   ├── data.py              # 데이터 삭제 API (나중에)
│   │   └── settings.py          # 설정 API
│   └── state.py                 # 서버 사이드 상태 (모델 인스턴스, 설정, 트래커)
│
├── static/
│   ├── index.html               # 단일 페이지 (카메라 + 모니터링 + 설정)
│   ├── css/
│   │   └── style.css            # 무채색 + #ff4f02 액센트
│   └── js/
│       ├── camera.js            # getUserMedia + WebSocket 프레임 전송
│       ├── overlay.js           # Canvas 바운딩 박스/라벨 오버레이
│       └── app.js               # 세션, 설정, 알림 등 UI 로직
│
├── modules/                     # 기존 그대로 재사용
│   ├── detector.py
│   ├── classifier.py
│   ├── landmark_analyzer.py
│   ├── face_tracker.py
│   ├── database.py              # 나중에 연결
│   └── (모델 파일들)
│
├── requirements.txt             # streamlit 제거, fastapi+uvicorn 추가
├── README.md
└── stack.md
```

### 기존 대비 변경점

| 파일 | 상태 |
|------|------|
| modules/* | 변경 없음 |
| app.py | 삭제 → server/main.py로 대체 |
| pages/* | 삭제 → static/index.html로 대체 |
| server/ | 신규 — FastAPI 백엔드 |
| static/ | 신규 — 프론트엔드 (단일 페이지) |
| requirements.txt | 수정 |

---

## 6. WebSocket 안정성

### 연결 끊김 대응

**Browser:**
- WebSocket 끊기면 자동 재연결 (1초 → 2초 → 4초 백오프)
- 재연결 중 화면에 "서버 연결 중..." 표시
- 5회 실패 시 "서버에 연결할 수 없습니다" + 수동 재연결 버튼

**Server:**
- 클라이언트 연결 끊기면 해당 트래커 상태 30초 보존
- 재연결 시 기존 트래커 복원 (얼굴 ID 이어감)

### 프레임 드롭 전략

- 클라이언트: 이전 응답을 받아야 다음 프레임 전송 (백프레셔)
- 서버: 프레임 큐 최대 1개, 새 프레임 오면 이전 것 버림
- 결과: 항상 최신 프레임만 분석, 지연 누적 방지

```
  Browser                    Server
    │  frame 1 ──────────▶    │
    │                         │ (분석 중...)
    │  (응답 대기, 전송 안 함)  │
    │  ◀────────── result 1   │
    │  frame 4 ──────────▶    │  ← 2,3은 스킵됨
```

---

## 7. 프레임 전송 최적화

### 프레임 리사이즈
- 카메라 원본: 1280x720 (또는 640x480)
- 전송용 리사이즈: 640x480 (분석에 충분)
- JPEG 품질: 0.7 (약 30~50KB/프레임)
- Canvas에서 리사이즈 후 전송

### 프레임 처리 분리
- 화면 표시: requestAnimationFrame (60fps, 부드러움)
- 서버 전송: 별도 타이머 (15fps, 분석 주기)
- 오버레이: 마지막 서버 응답을 매 화면 프레임에 그림
- → 분석은 15fps지만 화면은 60fps로 부드러움

---

## 8. 프론트엔드 레이아웃

단일 페이지 (index.html):

```
┌──────────────────────────────────────┐
│  로컬 처리 · 감정 메타데이터만 기록    │
├──────────────────────────────────────┤
│                                      │
│  ┌────────────────────────────────┐  │
│  │                                │  │
│  │        카메라 + 오버레이        │  │
│  │     (Canvas, 바운딩 박스,      │  │
│  │      감정 라벨, 집중도)        │  │
│  │                                │  │
│  └────────────────────────────────┘  │
│                                      │
│  ┌─ 요약 카드 ────────────────────┐  │
│  │ 감지: 3명 | 분위기: 긍정       │  │
│  │ 집중도: 78점 | 피로: 정상      │  │
│  └────────────────────────────────┘  │
│                                      │
│  ┌─ 알림 ─────────────────────────┐  │
│  │ Face 2: 부정 감정 3분 지속      │  │
│  └────────────────────────────────┘  │
│                                      │
│  ┌─ 실시간 차트 ──────────────────┐  │
│  │  ~~~~/\~~~~~/\~~~~ (감정 점수) │  │
│  └────────────────────────────────┘  │
│                                      │
│  세션: 1교시 [세션 종료]             │
│  설정 (접기/펼치기)                   │
└──────────────────────────────────────┘
```

### 디자인 시스템

| 요소 | 색상 | 용도 |
|------|------|------|
| #070300 | 블랙 | 배경, 텍스트 |
| #ff4f02 | 주황 | 액센트 (버튼, 활성 상태, 알림 강조) |
| #a9adad | 그레이 | 보조 텍스트, 비활성, 테두리 |
| #ffffff 또는 밝은 계열 | 화이트 | 카드 배경, 대비용 (다크 모드 시 조정) |

---

## 9. 에러 처리

### 카메라
- 권한 거부 → "카메라 권한이 필요합니다" + 권한 설정 안내
- 카메라 없음 → "카메라를 찾을 수 없습니다"
- 카메라 사용 중 → "다른 앱이 카메라를 사용 중입니다"

### 서버
- 모델 로드 실패 → 서버 시작 시 체크, 실패 시 에러 메시지와 함께 종료
- 분석 예외 → 해당 프레임 건너뛰고 이전 결과 유지, 로그 기록
- DB 에러 (나중에) → 메모리 버퍼에 임시 저장, 재연결 시 flush

---

## 10. Flutter 전환 대비

### 지금 지켜야 할 것
- WebSocket 프로토콜: 바이너리(JPEG) in → JSON out → Flutter에서도 동일
- REST API: 표준 JSON 응답 → Flutter http 패키지로 바로 호출
- 서버에 프론트 로직 안 섞기 → static/은 언제든 떼어낼 수 있는 구조

### 나중에 바꿀 것
- static/ → Flutter Web 빌드 결과물로 교체
- 모바일 앱: 같은 서버에 연결하되, 카메라는 네이티브 API 사용
- 서버 배포: 로컬 → 클라우드 (모바일 접속 시)

---

## 11. 단계별 구현 순서

각 단계가 끝날 때마다 확인 후 다음으로 진행한다.

### 1단계: 기반 세팅
- FastAPI 앱 생성 + static 파일 서빙
- 기본 HTML 페이지 (카메라 화면만)
- WebSocket 연결 확인 (프레임 전송 → 에코 응답)
- **검증:** 브라우저에서 카메라 뜨고, 서버와 WebSocket 연결 OK

### 2단계: 핵심 파이프라인
- 서버: 프레임 수신 → detector → classifier → 결과 JSON 반환
- 프론트: Canvas에 바운딩 박스 + 감정 라벨 오버레이
- **검증:** 얼굴 인식 + 감정 표시 동작 확인

### 3단계: 다중 얼굴 + 랜드마크
- face_tracker 연결 (ID 유지, 평활화)
- landmark_analyzer 연결 (보정, 고개 방향 페널티)
- combine_emotion 로직 이식
- **검증:** 여러 명 동시 추적, ID 안 바뀌는지 확인

### 4단계: 피로도 / 집중도 / 알림
- 깜빡임 감지, 피로도 단계, 집중도 점수
- 부정 감정 지속 알림
- 급변/그룹 동기화 이벤트
- 프론트: 알림 배너, 피로도 표시
- **검증:** 눈 감으면 피로도 올라가는지, 알림 뜨는지

### 5단계: 세션 관리 (인메모리)
- REST API: 세션 시작/종료/목록 (메모리 저장)
- 프론트: 세션 UI (이름 입력, 시작/종료 버튼)
- **검증:** 세션 생성 → 종료 흐름

### 6단계: 설정 패널
- REST API: 설정 조회/변경
- 프론트: 접기/펼치기 설정 UI
- 디버그 모드
- **검증:** 설정 변경이 실시간 분석에 반영되는지

### 7단계: DB 연결 + 대시보드 (나중에)
- database.py 연결
- 대시보드 UI 추가
- 데이터 관리 (삭제/보존)
- **검증:** 데이터 기록 + 통계 표시
