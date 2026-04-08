# stack.md — face-mood 개발 가이드

## 프로젝트 개요
웹캠 기반 실시간 얼굴 표정 인식 및 감정 모니터링 시스템.
교실, 회의실, 개인 작업 등 다양한 환경에서 감정·집중도·피로도를 실시간 추적한다.

**목표 성능:** CPU 환경 기준 15fps 이상, 실시간 감정 반응 딜레이 1초 이내

---

## 1. 아키텍처

### 1-1. 시스템 흐름도

```
┌─────────┐    ┌──────────┐    ┌───────────────┐    ┌────────────┐
│  Camera  │───▶│ detector │───▶│   landmark    │───▶│ classifier │
│ (OpenCV) │    │          │    │   _analyzer   │    │            │
└─────────┘    └────┬─────┘    └──────┬────────┘    └─────┬──────┘
                    │                 │                    │
               faces[]           corrections,         emotion,
               (x,y,w,h,        yaw, pitch,          confidence,
                eyes)            ear, gaze            prob_dict
                    │                 │                    │
                    ▼                 ▼                    ▼
              ┌──────────┐    combine_emotion()    ┌──────────┐
              │  face    │◀────────────────────────│ smoothing│
              │ _tracker │                         └──────────┘
              └────┬─────┘
                   │ tracked emotions, fatigue, focus, alerts
                   ▼
            ┌────────────┐    ┌─────────┐
            │  database  │───▶│  pages/  │
            │  (SQLite)  │    │ 대시보드  │
            └────────────┘    └─────────┘
```

### 1-2. 모듈 간 데이터 타입

| 구간 | 데이터 | 타입 |
|------|--------|------|
| Camera → detector | BGR 프레임 | `np.ndarray (H, W, 3) uint8` |
| detector → app | 얼굴 목록 | `list[tuple(x, y, w, h, left_eye, right_eye)]` — eye는 `tuple(int,int) \| None` |
| frame → landmark_analyzer | BGR 프레임 | `np.ndarray (H, W, 3) uint8` |
| landmark_analyzer → app | 분석 결과 | `dict {calibrated: bool, faces: list[FaceResult]}` |
| face_img → classifier | 얼굴 크롭 | `np.ndarray (H, W, 3) uint8` — 최소 64x64 |
| classifier → app | 감정 결과 | `tuple(str, float, dict[str,float])` — (emotion, confidence, prob_dict) |
| app → face_tracker.update | 얼굴 좌표 | `list[tuple(x, y, w, h, left_eye, right_eye)]` |
| face_tracker → app | 추적 결과 | `list[tuple(face_id: int, face_tuple)]` |
| face_tracker.add_emotion → app | 이벤트 | `dict {transition, rapid, group_sync}` |
| app → database | 감정 로그 | `(emotion: str, face_id: int, face_count: int, session_id: int)` |

### 1-3. 성능 예산 (목표: 66ms/프레임 = 15fps)

| 모듈 | 예산 | 실측 참고 | 비고 |
|------|------|----------|------|
| detector (BlazeFace) | ~20ms | 15~25ms | 저조도 보정 포함 |
| landmark_analyzer (468점) | ~15ms | 10~20ms | num_faces=5 기준 |
| classifier (enet_b2_8) | ~15ms | 10~18ms | classify_every_n=2로 절반 스킵 |
| face_tracker | ~2ms | 1~3ms | 순수 Python 연산 |
| database | ~1ms | <1ms | 버퍼링으로 거의 0 |
| 렌더링 + Streamlit 오버헤드 | ~13ms | 10~15ms | cv2 그리기 + image 표시 |
| **합계** | **~66ms** | | classify 스킵 프레임은 ~38ms |

> 병목 식별: `time.time()` 전후로 각 모듈 호출 시간을 측정.
> classifier가 가장 무거우므로 `classify_every_n`으로 주기 조절.

---

## 2. 디렉토리 구조

```
face-mood/
├── app.py                       # Streamlit 진입점 + 메인 카메라 루프
├── stack.md                     # 이 파일 — 개발 가이드
├── README.md                    # 프로젝트 소개
├── requirements.txt             # 패키지 의존성
├── emotion_logs.db              # SQLite DB (자동 생성, .gitignore 대상)
├── modules/
│   ├── __init__.py
│   ├── detector.py              # 얼굴 감지 + 정렬 (MediaPipe BlazeFace)
│   ├── classifier.py            # 감정 분류 (hsemotion)
│   ├── landmark_analyzer.py     # 랜드마크 분석 (MediaPipe 468점)
│   ├── face_tracker.py          # 다중 얼굴 추적 + 평활화 + 피로도
│   ├── database.py              # SQLite 감정 로그 + 세션 관리
│   ├── blaze_face_short_range.tflite  # 감지 모델 (자동 다운로드)
│   └── face_landmarker.task           # 랜드마크 모델 (자동 다운로드)
└── pages/
    ├── 1_대시보드.py             # 감정 통계 대시보드
    ├── 2_세션리포트.py           # 세션별 감정 통계 (Step 7)
    ├── 3_설정.py                 # 모델·임계값 설정 (Step 7)
    └── privacy.py               # 개인정보 처리방침
```

---

## 3. 기술 스택

| 라이브러리 | 버전 | 역할 | 비고 |
|-----------|------|------|------|
| streamlit | 1.50.0 | UI 렌더링, 세션 상태 관리 | 멀티페이지 구조 |
| opencv-python | 4.13.0 | 얼굴 감지 전처리, 이미지 정렬 | CLAHE 저조도 보정 |
| mediapipe | 0.10.33 | 468점 랜드마크, 고개 방향, EAR | 캘리브레이션 필요 |
| hsemotion | 0.3.0 | EfficientNet 기반 감정 분류 | enet_b2_8 권장 |
| torch | 2.8.0 | 딥러닝 백엔드 | CPU 모드로 동작 |
| timm | 1.0.26 | 모델 아키텍처 제공 | hsemotion 의존성 |
| transformers | latest | ViT 앙상블 (선택적) | 무거움 주의, GPU 전용 |
| pandas | 2.3.3 | 감정 데이터 집계 및 차트 | |
| numpy | 2.0.2 | 수치 연산 | |
| scikit-learn | 1.6.1 | 보조 분류기 | 필요 시 사용 |
| Pillow | 11.3.0 | 이미지 처리 | |
| sqlite3 | 내장 | 로컬 감정 로그 저장 | 외부 전송 없음 |

---

## 4. 감정 레이블 및 점수 체계

```python
EMOTION_LABELS = ['Happy', 'Sad', 'Angry', 'Disgust', 'Fear', 'Surprise', 'Neutral']

EMOTION_SCORE = {
    'Happy': 3, 'Surprise': 2, 'Neutral': 0,
    'Sad': -1, 'Fear': -2, 'Disgust': -2, 'Angry': -3,
}
# 점수 합산 → 세션 분위기 판단
# 1.5 이상: 긍정 / -1.5 이하: 부정
```

---

## 5. 모듈별 인터페이스 명세

### 5-1. detector.py — 얼굴 감지 + 정렬

**의존성:** opencv-python, mediapipe
**캐싱:** `@st.cache_resource`로 인스턴스 공유 (세션 간 재사용)

#### 상수

| 상수 | 값 | 설명 | 조정 가이드 |
|------|-----|------|------------|
| `MODEL_PATH` | `modules/blaze_face_short_range.tflite` | BlazeFace 모델 경로 | 변경 불필요 |
| `CACHE_EXPIRE_SEC` | `0.5` | 감지 실패 시 이전 결과 유지 시간 (초) | 높이면 유령 박스 위험, 낮추면 깜빡임 |
| `min_detection_confidence` | `0.5` | 감지 신뢰도 임계값 | 낮추면 오감지 증가, 높이면 미감지 증가 |
| CLAHE `clipLimit` | `2.0` | 저조도 보정 강도 | 높이면 노이즈 증가 |
| CLAHE `tileGridSize` | `(8, 8)` | 보정 그리드 크기 | 변경 불필요 |

#### 메서드

**`__init__(min_detection_confidence=0.5)`**
- MediaPipe BlazeFace 모델 초기화
- 모델 파일 없으면 자동 다운로드 시도
- CLAHE 보정기 및 이전 프레임 캐시 초기화
- 예외: 다운로드 실패 시 `RuntimeError("얼굴 감지 모델 다운로드 실패: {URL}")`

**`find_faces(image: np.ndarray) → list[tuple]`**
- 입력: BGR 이미지 `(H, W, 3) uint8`
- 출력: `[(x, y, w, h, left_eye, right_eye), ...]`
  - `left_eye`, `right_eye`: `tuple(int, int)` 또는 `None`
- 동작:
  1. CLAHE 저조도 보정 적용
  2. MediaPipe BlazeFace로 얼굴 감지
  3. 감지 성공 → 결과 반환 + 캐시 갱신
  4. 감지 실패 → `CACHE_EXPIRE_SEC` 이내면 이전 결과 반환, 초과면 빈 리스트
- 예외: 없음 (빈 리스트로 안전하게 반환)

**`align_face(image: np.ndarray, left_eye: tuple|None, right_eye: tuple|None) → np.ndarray`** (static)
- 입력: 얼굴 크롭 이미지, 눈 좌표 (None 허용)
- 출력: 정렬된 이미지 (또는 원본)
- 동작:
  - 눈 좌표 중 하나라도 `None` → 원본 반환
  - 회전 각도 < 1° → 원본 반환 (불필요한 워핑 방지)
  - 그 외 → 눈 중심 기준 회전 정렬

#### 예외 처리

| 상황 | 동작 |
|------|------|
| 모델 파일 없음 | 자동 다운로드 → 실패 시 `RuntimeError` |
| 프레임이 빈 이미지 | MediaPipe가 빈 결과 반환 → 빈 리스트 |
| 얼굴 0개 감지 | `CACHE_EXPIRE_SEC` 동안 이전 결과 유지 |
| 눈 좌표 없음 (keypoint 부족) | `left_eye=None, right_eye=None`으로 반환 |
| `align_face`에 None 전달 | 원본 이미지 그대로 반환 |

#### 주의사항
- `@st.cache_resource`로 캐싱되므로 인스턴스가 세션 간 공유됨
- `_last_faces`는 인스턴스 상태 → 멀티 탭 사용 시 간섭 가능
- CLAHE 보정은 항상 적용 (밝은 환경에서도 부작용 미미)

---

### 5-2. classifier.py — 감정 분류

**의존성:** hsemotion, opencv-python
**캐싱:** `@st.cache_resource`로 인스턴스 공유

#### 상수

| 상수 | 값 | 설명 | 조정 가이드 |
|------|-----|------|------------|
| `MIN_FACE_SIZE` | `64` | 최소 얼굴 크기 (px). 이하면 분류 건너뜀 | 낮추면 노이즈 분류 위험 |
| `model_name` | `enet_b0_8_best_vgaf` → **`enet_b2_8`로 교체 예정** | HSEmotion 모델 | Step 3에서 교체 |
| CLAHE `clipLimit` | `2.0` | 조명 보정 강도 | detector와 동일 |
| `hs_labels` | 8클래스 | HSEmotion 원본 라벨 | 모델 변경 시 함께 수정 |

#### 메서드

**`__init__()`**
- HSEmotionRecognizer 초기화 (CPU 모드)
- CLAHE 보정기 초기화
- 감정 라벨 매핑 테이블 설정 (8클래스 → 7클래스)
- 예외: 모델 다운로드 실패 시 hsemotion 내부 에러

**`predict(face_image: np.ndarray, detail=False) → tuple`**
- 입력: BGR 얼굴 크롭 `(H, W, 3) uint8`
- 출력:
  - 기본: `(emotion: str, confidence: float, prob_dict: dict[str, float])`
  - `detail=True`: `(emotion, confidence, prob_dict, debug_info: dict)`
    - `debug_info`: `{'hs_top': str, 'hs_conf': float}`
- 동작:
  1. 얼굴 크기 < `MIN_FACE_SIZE` → `('Neutral', 0.0, {모두 0.0})` 반환
  2. CLAHE 조명 보정
  3. HSEmotion 추론 → logits → softmax → 확률 dict
  4. 8클래스 → 7클래스 매핑 (Contempt → Disgust 합산)
  5. 최고 확률 감정 + confidence 반환

#### 예외 처리

| 상황 | 동작 |
|------|------|
| 얼굴 이미지 64px 미만 | `('Neutral', 0.0, 빈 dict)` 반환 (분류 건너뜀) |
| 모델 로드 실패 | `__init__`에서 예외 발생 → Streamlit 에러 표시 |
| 비정상 이미지 (채널 수 다름 등) | OpenCV `cvtColor` 에러 → 호출부에서 처리 필요 |

#### 주의사항
- `enet_b0`와 `enet_b2_8`은 출력 라벨 순서가 다를 수 있음 → 모델 교체 시 `hs_labels` 확인 필수
- `_preprocess`는 BGR 입력을 기대 → RGB 넣으면 색상 보정이 왜곡됨
- `prob_dict`의 값 합산은 항상 1.0 (softmax 정규화)

---

### 5-3. landmark_analyzer.py — 랜드마크 분석

**의존성:** mediapipe, opencv-python
**캐싱:** `@st.cache_resource`로 인스턴스 공유
**내부 상태:** 캘리브레이션 baseline (첫 15프레임으로 구축)

#### 상수

| 상수 | 값 | 설명 | 조정 가이드 |
|------|-----|------|------------|
| `CALIBRATION_COUNT` | `15` | 기준선 구축 프레임 수 | 낮추면 빠르나 기준선 불안정 |
| `num_faces` | `5` | 최대 동시 감지 얼굴 수 | 높이면 성능 저하 |
| 랜드마크 인덱스들 | 고정 | MediaPipe 468점 기준 | 변경 불필요 |
| `HEAD_POSE_3D` | 6점 3D 좌표 | 고개 방향 추정용 모델 | 변경 불필요 |

#### 메서드

**`__init__()`**
- FaceLandmarker 모델 초기화 (자동 다운로드)
- 캘리브레이션 상태 초기화 (`baseline=None`)
- 예외: 다운로드 실패 시 `RuntimeError`

**`analyze(image: np.ndarray) → dict`**
- 입력: BGR 전체 프레임 `(H, W, 3) uint8`
- 출력:
  ```python
  {
      'calibrated': bool,  # 캘리브레이션 완료 여부
      'faces': [           # 감지된 얼굴별 결과
          {
              'center': (int, int),          # 코 끝 좌표 (px)
              'correction': str | None,      # 랜드마크 기반 감정 보정 ('Happy', 'Sad', 'Neutral', 'Surprise', 'Angry', 'Fear', None)
              'deltas': {                    # baseline 대비 변화량
                  'eye_openness': float,     # 눈 개폐 변화
                  'brow_height': float,      # 눈썹 높이 변화
                  'mouth_openness': float,   # 입 벌림 변화
                  'mouth_curve': float,      # 입꼬리 곡률 변화 (음수=웃음)
              },
              'yaw': float,                  # 좌우 고개 방향 (도)
              'pitch': float,                # 상하 고개 방향 (도)
              'ear': float,                  # Eye Aspect Ratio (0~1)
              'looking_at_screen': bool,     # 화면 응시 여부
              'gaze_score': float,           # 시선 점수 (0~1, 1=정면)
          }
      ]
  }
  ```
- 동작:
  1. 전체 프레임에서 모든 얼굴 랜드마크 추출
  2. 캘리브레이션 미완료 → 첫 번째 얼굴로 기준선 수집, `{'calibrated': False, 'faces': []}` 반환
  3. 캘리브레이션 완료 → 각 얼굴별 deltas, correction, 고개 방향, EAR, 시선 계산

**`_get_correction(deltas: dict) → str | None`** (내부)
- 보정 규칙:
  - `mouth_curve < -0.035` → Happy
  - `eye < -0.06 and curve < -0.01` → Happy (눈웃음)
  - `eye > 0.05 and mouth_open > 0.1 and brow > 0.02` → Surprise
  - `brow < -0.03 and curve > 0.1` → Angry
  - `curve > 0.12 and brow > 0.01` → Sad
  - `eye > 0.05 and brow > 0.03 and |mouth_open| < 0.08` → Fear
  - 모든 변화 작음 → Neutral
  - 어디에도 해당 안 됨 → `None` (보정 없음, 모델 결과 사용)

#### 예외 처리

| 상황 | 동작 |
|------|------|
| 모델 파일 없음 | 자동 다운로드 → 실패 시 `RuntimeError` |
| 랜드마크 감지 실패 (얼굴 없음) | `{'calibrated': ..., 'faces': []}` 반환 |
| `face_height == 0` (비정상 랜드마크) | 해당 얼굴 건너뜀 |
| 홍채 랜드마크 없음 (478점 미만) | `looking=True, gaze_score=1.0` (정면 간주) |
| `solvePnP` 실패 | `yaw=0.0, pitch=0.0` 반환 |

#### 주의사항
- 캘리브레이션은 **첫 번째 얼굴의 첫 15프레임**으로만 수행 → 사용자가 정면을 봐야 함
- `baseline`은 인스턴스 상태 → `@st.cache_resource` 때문에 앱 재시작 전까지 유지
- 캘리브레이션 도중에는 모든 감정 분류 결과를 신뢰하지 않아야 함

---

### 5-4. face_tracker.py — 다중 얼굴 추적

**의존성:** 없음 (순수 Python + collections.deque)
**저장:** `st.session_state['face_tracker']`에 인스턴스 보관

#### 상수

| 상수 | 값 | 설명 | 조정 가이드 |
|------|-----|------|------------|
| `EAR_BLINK_THRESHOLD` | `0.21` | 이 값 이하 = 눈 감음 | 안경 착용 시 0.18로 낮추기 |
| `BLINK_WINDOW_SEC` | `60.0` | 분당 깜빡임 계산 윈도우 | 변경 불필요 |
| `PROLONGED_CLOSE_SEC` | `0.4` | 이 시간 이상 눈 감음 = 졸음 | 낮추면 민감, 높이면 둔감 |
| `RAPID_CHANGE_SEC` | `1.0` | 이 시간 내 감정 전환 = 급변 | 변경 불필요 |
| `GROUP_SYNC_WINDOW` | `3.0` | 이 시간 내 같은 전환 = 그룹 동기화 | 변경 불필요 |
| `max_distance` | `120` | ID 매칭 최대 거리 (px) | 해상도에 비례하여 조정 |
| `smoothing_window` | `5` | 감정 평활화 윈도우 크기 | 높이면 안정적, 반응 느림 |
| `expire_seconds` | `2.0` | 트랙 만료 시간 (초) | 높이면 유령 ID 오래 유지 |
| `decay` | `0.55` | 감정 가중치 감쇠율 | 낮을수록 최신 감정 비중 높음 |

#### 메서드

**`__init__(max_distance=120, smoothing_window=5, expire_seconds=2.0, decay=0.55)`**
- 트랙 딕셔너리 초기화
- 각 트랙 구조:
  ```python
  {
      'center': (int, int),
      'history': deque(maxlen=smoothing_window),
      'last_emotion': 'Neutral',
      'last_seen': float,
      'negative_since': float | None,
      'eye_closed': bool,
      'eye_closed_since': float | None,
      'blink_times': deque(maxlen=100),
      'prolonged_closes': int,
      'looking_at_screen': bool,
      'gaze_score': float,
      'last_transition_time': float | None,
  }
  ```

**`update(faces: list) → list[tuple(int, tuple)]`**
- 현재 프레임 얼굴과 기존 트랙을 거리 기반 매칭
- 매칭 안 된 얼굴 → 새 ID 부여
- `expire_seconds` 초과 트랙 → 삭제

**`add_emotion(face_id: int, emotion: str, confidence: float) → dict`**
- 감정 히스토리에 추가 + 평활화
- 반환:
  ```python
  {
      'transition': (from_emotion, to_emotion) | None,  # Neutral↔X 제외
      'rapid': bool,        # 1초 내 연속 전환
      'group_sync': [int],  # 동시에 같은 감정으로 전환한 다른 face_id들
  }
  ```

**`get_smoothed_emotion(face_id: int) → str`**
- 히스토리 내 감정별 가중합 → 최고 점수 감정 반환
- 가중치: `confidence * decay^(n-1-i)` (최신일수록 높음)

**`get_fatigue_level(face_id: int) → tuple(str, int, int)`**
- 반환: `(level, bpm, prolonged_closes)`
- 단계 판정:
  | 조건 | 단계 |
  |------|------|
  | 눈 감은 채 `PROLONGED_CLOSE_SEC` 초과 | `drowsy` |
  | `prolonged_closes >= 3` 또는 `bpm > 30` | `high` |
  | `bpm > 20` | `mild` |
  | 그 외 | `normal` |

**`get_focus_score(face_id: int) → int`**
- 범위: 0~100
- 산출: 시선(40%) + 피로도 역수(30%) + 감정(30%)
  | 항목 | 배점 | 세부 |
  |------|------|------|
  | 시선 | 0~40 | `gaze_score * 40` |
  | 피로도 | 0~30 | normal=30, mild=20, high=10, drowsy=0 |
  | 감정 | 0~30 | Happy=30, Surprise=25, Neutral=22, Sad=10, Fear=8, Disgust/Angry=5 |

**`update_blink(face_id: int, ear: float) → None`**
- EAR < 임계값 → 눈 감김 시작 기록
- EAR >= 임계값 + 이전에 감김 → 감김 시간으로 정상 깜빡임/졸음 판정

**`update_gaze(face_id: int, looking: bool, gaze_score: float) → None`**
- 시선 상태 갱신

**`get_negative_duration(face_id: int) → float`**
- 부정 감정(Sad, Angry, Disgust, Fear) 지속 시간(초). 부정 아니면 0.

#### 예외 처리

| 상황 | 동작 |
|------|------|
| 존재하지 않는 `face_id` 전달 | 기본값 반환 (Neutral, 0, 50 등) |
| 트랙 만료 | 자동 삭제 (다음 `update()` 호출 시) |
| 히스토리 비어있음 | `get_smoothed_emotion` → `'Neutral'` |

#### 알려진 버그
- `get_blinks_per_minute()` 217행: `blinks = track = ...` — `track` 변수명 잘못 할당. `blinks`만 사용하면 됨.

#### 주의사항
- `st.session_state`에 저장되므로 탭별로 독립 인스턴스
- `smoothing_window`는 생성 시 고정 → 사이드바 변경해도 기존 인스턴스에 반영 안 됨 (앱 재시작 필요)

---

### 5-5. database.py — SQLite 로깅

**의존성:** sqlite3 (내장)
**DB 경로:** 프로젝트 루트 `emotion_logs.db`

#### 상수

| 상수 | 값 | 설명 | 조정 가이드 |
|------|-----|------|------------|
| `_flush_interval` | `5.0` | 배치 쓰기 주기 (초) | 낮추면 실시간성 향상, I/O 증가 |
| 버퍼 flush 크기 | `50` | 이 건수 이상이면 즉시 flush | 낮추면 실시간성 향상 |
| 기본 보존 기간 | `30`일 | `purge_old_logs` 기본값 | 대시보드에서 변경 가능 |

#### 테이블 스키마

```sql
-- 감정 로그
emotion_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,         -- ISO 8601
    emotion TEXT NOT NULL,           -- 'Happy', 'Sad', ...
    face_id INTEGER,                 -- 얼굴 ID
    face_count INTEGER DEFAULT 1,    -- 감지 인원 수
    session_id INTEGER               -- FK → sessions.id
)

-- 감정 전환
emotion_transitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    face_id INTEGER NOT NULL,
    from_emotion TEXT NOT NULL,
    to_emotion TEXT NOT NULL,
    session_id INTEGER
)

-- 이벤트 (급변, 그룹 동기화 등)
events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,        -- 'rapid_change', 'group_sync'
    description TEXT,
    session_id INTEGER
)

-- 세션
sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT                    -- NULL이면 진행 중
)
```

#### 주요 메서드

**쓰기 (버퍼링)**
| 메서드 | 파라미터 | 설명 |
|--------|---------|------|
| `log(emotion, face_id=None, face_count=1, session_id=None)` | | 감정 로그 버퍼에 추가 |
| `log_transition(face_id, from_emotion, to_emotion, session_id=None)` | | 전환 로그 버퍼에 추가 |
| `log_event(event_type, description, session_id=None)` | | 이벤트 즉시 기록 (버퍼링 안 함) |
| `flush()` | | 버퍼 강제 쓰기 |

**세션 관리**
| 메서드 | 반환 | 설명 |
|--------|------|------|
| `start_session(name: str)` | `int` (session_id) | 새 세션 시작 |
| `end_session(session_id: int)` | None | 세션 종료 + flush |
| `get_session(session_id: int)` | `tuple \| None` | 세션 정보 조회 |
| `get_sessions(limit=50)` | `list[tuple]` | 최근 세션 목록 |

**조회**
| 메서드 | 반환 | 설명 |
|--------|------|------|
| `get_logs_between(start, end, session_id=None)` | `list[tuple]` | 기간별 로그 |
| `get_emotion_counts(start=None, end=None)` | `list[(emotion, count)]` | 감정별 집계 |
| `get_transitions(start, end, limit=50, session_id=None)` | `list[tuple]` | 전환 이벤트 |
| `get_transition_counts(start=None, end=None)` | `list[(transition_str, count)]` | 전환 패턴 집계 |
| `get_hourly_negative_counts(date_str)` | `list[(hour, count)]` | 시간대별 부정 감정 |

**삭제**
| 메서드 | 설명 |
|--------|------|
| `purge_old_logs(retention_days=30)` | 보존 기간 초과 로그 삭제 |
| `delete_all()` | 전체 데이터 삭제 (4개 테이블 모두) |
| `delete_before(before_date)` | 특정 날짜 이전 로그만 삭제 |
| `close()` | flush + 연결 종료 |

#### 예외 처리

| 상황 | 동작 |
|------|------|
| DB 파일 없음 | 자동 생성 (`_init_db`) |
| 테이블 컬럼 누락 (구버전 DB) | `_migrate_db`에서 `ALTER TABLE` 시도, 이미 있으면 무시 |
| `end_session(None)` | 즉시 return (no-op) |
| DB 쓰기 실패 | sqlite3 예외 발생 → 호출부에서 처리 필요 |

#### 주의사항
- `check_same_thread=False`로 연결 → Streamlit 리런 환경 대응
- `flush()`는 카메라 루프 `finally` 블록에서 반드시 호출
- `log_event()`만 즉시 쓰기, 나머지는 버퍼링
- 대량 조회 시 `flush()` 먼저 호출해야 최신 데이터 포함

---

## 6. 모듈 간 에러 전파 전략

각 모듈이 실패했을 때 시스템 전체가 어떻게 대응하는지 정의한다.
**원칙:** 한 모듈의 실패가 전체 시스템을 중단시키지 않는다. 가능한 한 degraded 상태로 계속 동작한다.

### 에러 전파 매트릭스

| 실패 지점 | 영향 범위 | 대응 전략 | 사용자 표시 |
|-----------|----------|----------|------------|
| 카메라 연결 끊김 | 전체 파이프라인 중단 | 5회 재연결 시도 (`CAMERA_RETRY_LIMIT`) → 실패 시 루프 종료 | `st.warning("카메라 연결 끊김")` |
| detector 감지 실패 | classifier 입력 없음 | 0.5초간 이전 프레임 결과 사용 | 요약 카드 "감지 인원: 0명" |
| landmark_analyzer 실패 | 보정 불가 | `correction=None`으로 진행 (모델 결과만 사용) | 캘리브레이션 경고 표시 |
| classifier 예외 | 감정 결과 없음 | 이전 평활화 감정 유지 (`get_smoothed_emotion`) | 변화 없음 |
| classifier 저신뢰도 | 오분류 위험 | `confidence < threshold` → 이전 감정 유지 | 변화 없음 |
| face_tracker ID 유실 | 감정 히스토리 초기화 | 새 ID 부여 + Neutral 시작 | ID 번호 변경됨 |
| database 쓰기 실패 | 로그 유실 | 버퍼 유지 후 다음 flush에서 재시도 | 없음 (백그라운드) |
| 모델 다운로드 실패 | 초기화 불가 | `RuntimeError` → Streamlit 에러 페이지 | 에러 메시지 + 재시작 안내 |

### 에러 복구 흐름

```
정상 → 감지 실패 → 캐시 사용 (0.5초) → 캐시 만료 → "감지 없음" 표시
                                                    ↓
                                              다음 프레임에서 감지 성공 → 정상 복귀

정상 → classifier 저신뢰도 → 이전 감정 유지 → 신뢰도 회복 → 정상 복귀

정상 → 카메라 끊김 → 재연결 시도 (5회, 0.5초 간격) → 성공 → 정상 복귀
                                                    → 실패 → 루프 종료 + 안내
```

---

## 7. 전체 설정값 일람표

튜닝 가능한 모든 설정값을 한 곳에 모아 놓는다. 코드에서 값을 찾아다닐 필요 없이 여기서 확인.

### app.py — 사이드바 (런타임 조정 가능)

| 설정 | 기본값 | 범위 | 위치 | 설명 |
|------|--------|------|------|------|
| `confidence_threshold` | `0.30` | 0.10~0.90 | 사이드바 슬라이더 | 이 미만이면 이전 감정 유지 |
| `smoothing_window` | `5` | 3~15 | 사이드바 슬라이더 | 감정 평활화 윈도우 |
| `classify_every_n` | `2` | 1~5 | 사이드바 슬라이더 | N프레임마다 분류 (성능 조절) |
| `negative_alert_sec` | `60` | 30~300 | 사이드바 슬라이더 | 부정 감정 지속 알림 기준 (초) |
| `face_margin` | `0.25` | 0.0~0.50 | 사이드바 슬라이더 | 얼굴 크롭 마진 비율 |
| `blur_threshold` | `50.0` | 10.0~150.0 | 사이드바 슬라이더 | 블러 감지 임계값 (Laplacian) |

### app.py — 하드코딩

| 설정 | 값 | 설명 |
|------|-----|------|
| `CAMERA_RETRY_LIMIT` | `5` | 카메라 재연결 시도 횟수 |
| `CAMERA_RETRY_DELAY` | `0.5` | 재연결 간 대기 시간 (초) |
| `YAW_THRESHOLD` | `25.0` | 이 각도 이상이면 신뢰도 페널티 |
| `PITCH_THRESHOLD` | `20.0` | 이 각도 이상이면 신뢰도 페널티 |
| 차트 데이터 `maxlen` | `100` | 실시간 차트 최대 포인트 수 |
| 차트 갱신 주기 | `20` 프레임 | `frame_count % 20 == 0`일 때 갱신 |

### modules/ — 하드코딩

| 설정 | 값 | 파일 | 설명 |
|------|-----|------|------|
| `CACHE_EXPIRE_SEC` | `0.5` | detector.py | 감지 실패 캐시 유지 시간 |
| `min_detection_confidence` | `0.5` | detector.py | 감지 신뢰도 하한 |
| CLAHE `clipLimit` | `2.0` | detector.py, classifier.py | 저조도 보정 강도 |
| `MIN_FACE_SIZE` | `64` | classifier.py | 분류 최소 얼굴 크기 (px) |
| `CALIBRATION_COUNT` | `15` | landmark_analyzer.py | 캘리브레이션 프레임 수 |
| `num_faces` | `5` | landmark_analyzer.py | 최대 동시 추적 얼굴 수 |
| `EAR_BLINK_THRESHOLD` | `0.21` | face_tracker.py | 눈 감음 판정 EAR |
| `BLINK_WINDOW_SEC` | `60.0` | face_tracker.py | 분당 깜빡임 윈도우 |
| `PROLONGED_CLOSE_SEC` | `0.4` | face_tracker.py | 졸음 판정 눈 감김 시간 |
| `RAPID_CHANGE_SEC` | `1.0` | face_tracker.py | 급변 판정 시간 |
| `GROUP_SYNC_WINDOW` | `3.0` | face_tracker.py | 그룹 동기화 판정 시간 |
| `max_distance` | `120` | face_tracker.py | ID 매칭 최대 거리 |
| `expire_seconds` | `2.0` | face_tracker.py | 트랙 만료 시간 |
| `decay` | `0.55` | face_tracker.py | 감정 평활화 감쇠율 |
| `_flush_interval` | `5.0` | database.py | DB 배치 쓰기 주기 |
| 버퍼 flush 크기 | `50` | database.py | 즉시 flush 기준 건수 |

### 환경별 권장 설정

| 환경 | confidence | smoothing | classify_every_n | 비고 |
|------|-----------|-----------|-----------------|------|
| 교실 (다인수) | 0.25 | 7 | 3 | 많은 얼굴, 성능 우선 |
| 회의실 (소인수) | 0.30 | 5 | 2 | 기본 설정 |
| 개인 작업 | 0.35 | 3 | 1 | 정확도 우선 |
| 저사양 PC | 0.30 | 5 | 4 | 성능 최우선 |

---

## 8. 코딩 규칙 (반드시 준수)

- 상태 관리는 `st.session_state`만 사용 (전역 변수 금지)
- 카메라 리소스는 반드시 `finally` 블록에서 `cap.release()` 호출
- 새 패키지 추가 시 `requirements.txt` 동시 업데이트
- 모든 모듈 함수에 한국어 docstring 작성
- 감정 레이블은 영어 유지 (`Happy`, `Sad`, ... `Neutral`)
- `st.rerun()`을 카메라 루프 내부에서 절대 호출하지 않는다
- 얼굴 이미지·영상을 파일로 저장하지 않는다
- 외부 API나 서버로 데이터를 전송하지 않는다
- 매직넘버는 모듈 상단에 상수로 정의하고, 이 문서의 설정값 일람표에 등록한다

---

## 9. 작업 단계 (Step-by-Step)

각 Step 완료 후 **완료 기준**을 모두 통과해야 다음 Step으로 진행한다.
특정 Step만 실행하려면: `"stack.md의 Step N만 작업해줘"`

---

### Step 1 — 환경 검증
**목표:** 실행 환경이 정상인지 확인한다.
**선행 조건:** 없음
**변경 파일:** `requirements.txt` (버전 불일치 시)

#### 작업 상세
- [ ] `requirements.txt`의 모든 패키지가 설치되어 있고 버전 충돌이 없는지 확인
  ```bash
  pip install -r requirements.txt
  python3 -c "import streamlit, cv2, mediapipe, torch, timm, hsemotion; print('OK')"
  ```
- [ ] 모든 프로젝트 모듈이 import 오류 없이 로드되는지 확인
  ```bash
  python3 -c "from modules.detector import FaceDetector; from modules.classifier import EmotionClassifier; from modules.database import EmotionLogger; from modules.landmark_analyzer import LandmarkAnalyzer; from modules.face_tracker import FaceTracker; print('OK')"
  ```
- [ ] Streamlit 앱이 정상 기동되는지 확인
  ```bash
  streamlit run app.py --server.headless true
  # → "You can now view your Streamlit app" 메시지 확인
  ```
- [ ] 카메라 장치 인식 확인
  ```bash
  python3 -c "import cv2; cap=cv2.VideoCapture(0); print('OK' if cap.isOpened() else 'FAIL'); cap.release()"
  ```

#### 완료 기준
- [ ] 위 4개 명령어 모두 에러 없이 통과
- [ ] 브라우저에서 개인정보 동의 화면 정상 렌더링

#### 롤백
환경 문제만 다루므로 코드 변경 없음. `requirements.txt` 수정한 경우 `git checkout requirements.txt`.

---

### Step 2 — 얼굴 감지 개선 (detector.py)
**목표:** 감지 정확도를 높이고 저조도 환경에도 안정적으로 동작하게 한다.
**선행 조건:** Step 1 완료
**변경 파일:** `modules/detector.py`, `app.py`

#### 작업 상세
- [ ] **DNN 기반 감지 확인**: 이미 MediaPipe BlazeFace(DNN) 사용 중이면 유지. Haar Cascade 사용 중이면 교체.
- [ ] **저조도 대응**: `find_faces()`에 CLAHE 전처리 추가
  ```python
  # detector.py
  self.clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

  def _enhance_low_light(self, image):
      lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
      l, a, b = cv2.split(lab)
      l = self.clahe.apply(l)
      return cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)
  ```
- [ ] **align_face fallback**: 눈 좌표가 `None`이면 원본 반환, 각도 < 1°이면 정렬 생략
  ```python
  @staticmethod
  def align_face(image, left_eye, right_eye):
      if left_eye is None or right_eye is None:
          return image
      # ... 기존 로직 ...
      if abs(angle) < 1.0:
          return image
  ```
- [ ] **감지 실패 캐시**: 0.5초간 이전 프레임 결과 유지
  ```python
  CACHE_EXPIRE_SEC = 0.5

  def find_faces(self, image):
      # ... 감지 로직 ...
      if faces:
          self._last_faces = faces
          self._last_time = time.time()
      elif time.time() - self._last_time < CACHE_EXPIRE_SEC:
          faces = self._last_faces
      return faces
  ```
- [ ] **app.py**: `align_face` 호출부에서 None 분기 제거 (항상 호출)

#### 완료 기준
- [ ] `python3 -c "from modules.detector import FaceDetector; d=FaceDetector(); print('OK')"`
- [ ] `align_face(img, None, None)` → 원본 반환 확인
- [ ] 어두운 환경에서 얼굴 감지율 체감 향상 (카메라 앞에서 손으로 조명 가리고 테스트)
- [ ] 얼굴을 가렸다가 다시 보여줬을 때 0.5초 내 이전 결과 유지 확인

#### 롤백
`git checkout modules/detector.py app.py`

---

### Step 3 — 감정 분류 고도화 (classifier.py)
**목표:** 인식 정확도를 높이고 출력 신뢰도를 함께 반환한다.
**선행 조건:** Step 2 완료
**변경 파일:** `modules/classifier.py`

#### 작업 상세
- [ ] **모델 교체**: `enet_b0_8_best_vgaf` → `enet_b2_8`
  ```python
  self.hs_model = HSEmotionRecognizer(model_name='enet_b2_8', device='cpu')
  ```
  **주의:** 첫 실행 시 모델 자동 다운로드 (~25MB). 모델 변경 시 `hs_labels` 순서 확인 필수.
  **배경:** enet_b2_8은 파라미터 수가 더 많아 분류 정확도가 높고, 7클래스 직접 출력이라 매핑이 깔끔함.

- [ ] **softmax confidence 반환**: 이미 구현되어 있는지 확인. `prob_dict` 값의 합이 1.0인지 검증.

- [ ] **temporal smoothing**: `face_tracker.add_emotion()`에서 이미 `get_smoothed_emotion()`으로 평활화 처리 중. classifier 자체에 추가 smoothing은 불필요 — tracker에 위임.

- [ ] **저신뢰도 안전 처리**: `confidence < confidence_threshold`일 때 이전 감정 유지하는 로직이 `app.py`에 있는지 확인하고, 없으면 추가.

#### 완료 기준
- [ ] `python3 -c "from modules.classifier import EmotionClassifier; c=EmotionClassifier(); print('OK')"` → 모델 로드 성공
- [ ] 정면 얼굴로 `predict()` → confidence > 0.3
- [ ] `detail=True` → `debug_info`에 `hs_top`, `hs_conf` 포함
- [ ] `prob_dict` 값 합산 ≈ 1.0

#### 롤백
`model_name`을 `'enet_b0_8_best_vgaf'`로 되돌리면 원복. `hs_labels`도 함께 원복.

---

### Step 4 — 랜드마크 보정 강화 (landmark_analyzer.py)
**목표:** 고개 방향·눈 상태를 분석해 분류 신뢰도를 보정한다.
**선행 조건:** Step 3 완료
**변경 파일:** `modules/landmark_analyzer.py`, `app.py`

#### 작업 상세
- [ ] **고개 방향 페널티**: `app.py`에서 yaw/pitch 기반 `pose_penalty` 적용
  ```python
  # app.py (이미 구현되어 있는지 확인)
  if abs_yaw > YAW_THRESHOLD or abs_pitch > PITCH_THRESHOLD:
      yaw_pen = max(0, (abs_yaw - YAW_THRESHOLD) / 30.0)
      pitch_pen = max(0, (abs_pitch - PITCH_THRESHOLD) / 25.0)
      pose_penalty = max(0.4, 1.0 - max(yaw_pen, pitch_pen))  # 최대 60% 감소
  ```

- [ ] **EAR 계산**: `analyze()`에서 양쪽 눈의 EAR 평균값 반환 (캘리브레이션 전에도 계산)

- [ ] **감정 보정값 반환**: `_get_correction(deltas)` → Happy/Sad/Neutral/Surprise/Angry/Fear/None
  - 보정 규칙은 섹션 5-3 참조

- [ ] **캘리브레이션 플래그**: `calibrated=False`일 때 `app.py`에서 분류 결과를 화면에 표시하되, 신뢰도를 낮게 취급

#### 완료 기준
- [ ] 고개를 좌우로 돌리면 confidence가 눈에 띄게 감소
- [ ] 웃는 표정 → `correction='Happy'` 반환
- [ ] 캘리브레이션 15프레임 동안 "캘리브레이션 중..." 메시지 표시
- [ ] EAR 값이 `face_tracker.update_blink()`에 전달되는지 확인

#### 롤백
`git checkout modules/landmark_analyzer.py app.py`

---

### Step 5 — 다중 얼굴 추적 안정화 (face_tracker.py)
**목표:** 여러 명이 동시에 있을 때 ID가 튀지 않고 안정적으로 추적한다.
**선행 조건:** Step 4 완료
**변경 파일:** `modules/face_tracker.py`

#### 작업 상세
- [ ] **IOU 기반 매칭으로 교체**: 현재 거리 기반 → IOU (Intersection over Union) 기반
  ```python
  def _compute_iou(self, box1, box2):
      """두 박스 (x, y, w, h)의 IOU 계산"""
      x1 = max(box1[0], box2[0])
      y1 = max(box1[1], box2[1])
      x2 = min(box1[0]+box1[2], box2[0]+box2[2])
      y2 = min(box1[1]+box1[3], box2[1]+box2[3])
      inter = max(0, x2-x1) * max(0, y2-y1)
      area1 = box1[2] * box1[3]
      area2 = box2[2] * box2[3]
      union = area1 + area2 - inter
      return inter / union if union > 0 else 0
  ```
  - IOU 임계값 `0.3` 이상이면 같은 얼굴로 판정
  - IOU 매칭 실패 시 기존 거리 기반 fallback

- [ ] **감정 평활화**: 이미 `deque` 기반 구현됨. `smoothing_window` 사이드바 연동 확인.

- [ ] **부정 감정 알림**: 이미 `get_negative_duration()` + `negative_alert_sec` 구현됨. 동작 확인.

- [ ] **피로도 4단계**: 이미 구현됨 (`normal/mild/high/drowsy`). 동작 확인.

- [ ] **집중도 점수**: 이미 구현됨 (`get_focus_score()`). 0~100 범위 확인.

- [ ] **버그 수정**: 217행 `blinks = track = ...` → `blinks = ...`

#### 완료 기준
- [ ] 2명 이상 카메라 앞에서 이동해도 ID가 유지되는지 확인
- [ ] 한 명이 프레임 밖으로 나갔다 돌아와도 2초 내면 같은 ID 유지
- [ ] 부정 감정 60초 지속 시 알림 표시
- [ ] 피로도 high/drowsy에서 알림 표시
- [ ] `get_blinks_per_minute` 정상 동작 (버그 수정 후)

#### 롤백
`git checkout modules/face_tracker.py`

---

### Step 6 — 데이터 로깅 (database.py)
**목표:** 세션 단위로 감정을 기록하고 통계를 뽑을 수 있게 한다.
**선행 조건:** Step 5 완료
**변경 파일:** `modules/database.py`

#### 작업 상세
- [ ] **스키마 확인**: 섹션 5-5의 테이블 스키마와 실제 DB 일치 확인
  ```bash
  python3 -c "
  import sqlite3
  conn = sqlite3.connect('emotion_logs.db')
  for table in ['emotion_logs','emotion_transitions','events','sessions']:
      cols = conn.execute(f'PRAGMA table_info({table})').fetchall()
      print(f'{table}: {[c[1] for c in cols]}')
  "
  ```

- [ ] **세션 집계 쿼리 추가**: 세션별 감정 비율, 평균 점수, 피크 시간
  ```python
  def get_session_summary(self, session_id):
      """세션별 감정 집계: 비율, 평균 점수, 가장 많은 감정, 피크 시간대"""
  ```

- [ ] **감정 전환 이벤트**: 이미 `log_transition()` 구현됨. 동작 확인.

- [ ] **보존 기간 자동 삭제**: 이미 `purge_old_logs(30)` 구현됨. 대시보드 진입 시 호출되는지 확인.

- [ ] **수동 삭제**: 이미 `delete_all()` 구현됨. 대시보드에 버튼 있는지 확인.

#### 완료 기준
- [ ] 세션 시작 → 감정 기록 → 세션 종료 → `get_session_summary()` 정상 반환
- [ ] 30일 이전 테스트 데이터 삽입 후 `purge_old_logs()` → 삭제 확인
- [ ] `delete_all()` 후 4개 테이블 모두 비어있는지 확인

#### 롤백
`git checkout modules/database.py`. DB 파일은 `emotion_logs.db` 삭제 후 재생성.

---

### Step 7 — pages/ 멀티페이지 구성
**목표:** 실시간 모니터링 외에 리포트·설정 페이지를 분리한다.
**선행 조건:** Step 6 완료
**변경 파일:** `pages/1_대시보드.py` (보강), `pages/2_세션리포트.py` (신규), `pages/3_설정.py` (신규)

#### 7-1. pages/1_대시보드.py (기존 보강)
- [ ] 얼굴 ID별 실시간 감정 점수 라인 차트 (ID별 색상 구분)
- [ ] 현재 세션 분위기 요약 카드 (긍정/중립/부정 + 점수)
- [ ] 감정 전환 이벤트 피드 (최근 5건, 타임스탬프 포함)

#### 7-2. pages/2_세션리포트.py (신규)
- [ ] 세션 선택 드롭다운 (`logger.get_sessions()`)
- [ ] 감정 분포 파이 차트 (`st.plotly_chart` 또는 `st.bar_chart`)
- [ ] 시간대별 감정 점수 히트맵
- [ ] 피로도·집중도 통계 요약 (평균, 최고, 최저)
- [ ] 세션 간 비교 기능 (2개 세션 선택 → 나란히 비교)

#### 7-3. pages/3_설정.py (신규)
- [ ] 모델 선택 (enet_b0 / enet_b2) — `st.session_state`에 저장
- [ ] 신뢰도 임계값, 평활화 윈도우 조정 — 현재 사이드바와 동기화
- [ ] 데이터 보존 기간 설정 (7/14/30/90일)
- [ ] 전체 데이터 초기화 버튼 (확인 다이얼로그 포함)
- [ ] 설정값 내보내기/불러오기 (JSON)

#### 완료 기준
- [ ] Streamlit 사이드바에 3개 페이지 네비게이션 표시
- [ ] 세션리포트에서 과거 세션 선택 → 차트 렌더링
- [ ] 설정 페이지에서 모델 변경 → 다음 분류부터 적용
- [ ] 데이터 초기화 → 대시보드 데이터 비어있음 확인

#### 롤백
새 파일 삭제: `rm pages/2_세션리포트.py pages/3_설정.py`

---

### Step 8 — 성능 최적화
**목표:** CPU 환경에서 15fps 이상 안정적으로 동작한다.
**선행 조건:** Step 7 완료
**변경 파일:** `app.py`, 각 모듈

#### 작업 상세
- [ ] **모델 캐싱 확인**: `@st.cache_resource`로 detector, classifier, analyzer 로드 1회 보장
  ```python
  @st.cache_resource
  def load_models():
      return FaceDetector(), EmotionClassifier(), LandmarkAnalyzer()
  ```

- [ ] **프레임 처리 주기**: `classify_every_n=2`가 기본값인지 확인. 분류 안 하는 프레임에서는 tracker의 이전 감정 사용.

- [ ] **MediaPipe 모델 복잡도**: landmark_analyzer에서 `model_complexity` 확인. 0 또는 1로 설정.

- [ ] **ViT 앙상블 조건부 비활성화**: GPU 없으면 hsemotion 단독 사용. `torch.cuda.is_available()` 체크.
  ```python
  if torch.cuda.is_available():
      # ViT 앙상블 활성화
  else:
      # hsemotion 단독
  ```

- [ ] **FPS 카운터 추가**: 사이드바에 실시간 FPS 표시
  ```python
  fps_deque = deque(maxlen=30)
  # 루프 내:
  fps_deque.append(1.0 / elapsed)
  avg_fps = sum(fps_deque) / len(fps_deque)
  sidebar_fps.metric("FPS", f"{avg_fps:.1f}")
  ```

- [ ] **모듈별 소요 시간 로깅** (디버그 모드에서만):
  ```python
  if debug_mode:
      t0 = time.time()
      faces = detector.find_faces(frame)
      t1 = time.time()
      lm_result = analyzer.analyze(frame)
      t2 = time.time()
      # ... debug_placeholder에 표시
  ```

#### 완료 기준
- [ ] FPS 카운터가 사이드바에 표시됨
- [ ] 1인 기준 평균 FPS >= 15
- [ ] 3인 기준 평균 FPS >= 10
- [ ] 디버그 모드에서 모듈별 소요 시간 확인 가능
- [ ] classify 스킵 프레임의 소요 시간 < 40ms

#### 롤백
`git checkout app.py` + 관련 모듈 파일.

---

### Step 9 — 감정 패턴 분석 엔진 (신규)
**목표:** 축적된 데이터에서 의미 있는 패턴을 자동으로 추출한다.
**선행 조건:** Step 8 완료
**변경 파일:** `modules/database.py` (쿼리 추가), `pages/2_세션리포트.py` (표시)

#### 작업 상세
- [ ] **시간대별 트렌드**: 아침/점심/오후/저녁별 주요 감정 분포
  ```python
  def get_emotion_by_timeband(self, session_id=None):
      """시간대별 감정 분포 반환. 시간대: 오전(6-12), 오후(12-18), 저녁(18-24), 새벽(0-6)"""
  ```

- [ ] **반복 패턴 감지**: 매일 같은 시간대에 부정 감정이 반복되는지 탐지
  ```python
  def detect_recurring_patterns(self, days=7):
      """최근 N일간 반복되는 감정 패턴 탐지. 같은 시간대에 3일 이상 같은 부정 감정 → 패턴으로 판정."""
      # 반환: [{'time_band': str, 'emotion': str, 'count': int, 'dates': list}]
  ```

- [ ] **세션 간 비교**: 두 세션의 감정 분포·피로도·집중도 차이 계산
  ```python
  def compare_sessions(self, session_id_a, session_id_b):
      """두 세션의 감정 분포, 평균 점수, 피로도 비교 반환"""
  ```

- [ ] **분위기 점수 추이**: 세션별 평균 `EMOTION_SCORE` 추이를 일/주 단위로 표시

#### 완료 기준
- [ ] 7일 이상 데이터 축적 후 반복 패턴 1건 이상 탐지
- [ ] 세션 비교 선택 시 두 세션의 차이가 차트로 표시
- [ ] 시간대별 트렌드가 세션리포트에 표시

#### 롤백
새 메서드 삭제. DB 스키마 변경 없음.

---

### Step 10 — 리포트 생성 (신규)
**목표:** 세션 종료 시 요약 리포트를 자동 생성하고 내보낼 수 있게 한다.
**선행 조건:** Step 9 완료
**변경 파일:** `modules/database.py`, `pages/2_세션리포트.py`

#### 작업 상세
- [ ] **세션 종료 시 자동 요약 생성**
  ```python
  def generate_session_report(self, session_id):
      """세션 요약 dict 반환:
      {
          'name': str, 'duration_min': float,
          'total_detections': int, 'unique_faces': int,
          'emotion_distribution': dict,  # {'Happy': 0.35, ...}
          'avg_score': float, 'mood': str,
          'peak_negative_time': str,
          'fatigue_summary': str,
          'transitions_count': int,
          'top_transitions': list,
      }
      """
  ```

- [ ] **CSV 내보내기**: 세션의 raw 로그를 CSV로 다운로드
  ```python
  # pages/2_세션리포트.py
  csv = df.to_csv(index=False)
  st.download_button("CSV 다운로드", csv, f"session_{session_id}.csv", "text/csv")
  ```

- [ ] **JSON 내보내기**: 요약 리포트를 JSON으로 다운로드
  ```python
  import json
  report = logger.generate_session_report(session_id)
  st.download_button("리포트 JSON", json.dumps(report, ensure_ascii=False, indent=2), ...)
  ```

#### 완료 기준
- [ ] 세션 종료 후 세션리포트 페이지에서 요약 카드 표시
- [ ] CSV 다운로드 → 엑셀에서 열림
- [ ] JSON 다운로드 → 올바른 구조

#### 롤백
새 메서드 삭제 + 다운로드 버튼 제거.

---

### Step 11 — 알림 시스템 고도화 (신규)
**목표:** 부정 감정·피로 알림을 규칙 기반으로 관리하고, 중복 알림을 방지한다.
**선행 조건:** Step 10 완료
**변경 파일:** `modules/face_tracker.py`, `app.py`

#### 작업 상세
- [ ] **알림 규칙 엔진**: 조건별 알림 정의
  ```python
  ALERT_RULES = [
      {'type': 'negative_duration', 'threshold_sec': 60, 'level': 'warning',
       'message': 'Face {face_id}: 부정 감정 {duration} 지속'},
      {'type': 'fatigue', 'levels': ['high', 'drowsy'], 'level': 'warning',
       'message': 'Face {face_id}: {fatigue_label} (깜빡임 {bpm}회/분)'},
      {'type': 'rapid_change', 'count': 3, 'window_sec': 30, 'level': 'info',
       'message': 'Face {face_id}: 감정 급변 {count}회'},
      {'type': 'group_negative', 'ratio': 0.5, 'level': 'critical',
       'message': '전체 인원의 {ratio}% 이상 부정 감정'},
  ]
  ```

- [ ] **쿨다운 메커니즘**: 같은 유형의 알림이 반복되지 않도록
  ```python
  # face_tracker 또는 별도 AlertManager
  ALERT_COOLDOWN = {
      'negative_duration': 120,  # 2분
      'fatigue': 180,            # 3분
      'rapid_change': 60,        # 1분
      'group_negative': 300,     # 5분
  }
  ```

- [ ] **알림 이력**: database에 알림 로그 저장
  ```sql
  alerts (
      id INTEGER PRIMARY KEY,
      timestamp TEXT,
      alert_type TEXT,
      level TEXT,        -- 'info', 'warning', 'critical'
      message TEXT,
      face_id INTEGER,
      session_id INTEGER
  )
  ```

- [ ] **알림 레벨별 표시**: info → `st.info`, warning → `st.warning`, critical → `st.error`

#### 완료 기준
- [ ] 부정 감정 60초 지속 → 알림 1회 표시
- [ ] 같은 알림이 쿨다운 시간 내에 반복되지 않음
- [ ] 알림 이력이 DB에 저장되고 대시보드에서 조회 가능
- [ ] 전체 인원 50% 이상 부정 → critical 알림

#### 롤백
`ALERT_RULES`, 쿨다운 로직, alerts 테이블 삭제.

---

## 10. 테스트 가이드

### 10-1. 모듈 단위 테스트

각 모듈의 초기화와 기본 동작을 빠르게 확인하는 스크립트.

```bash
# 전체 모듈 초기화 테스트
python3 -c "
from modules.detector import FaceDetector
from modules.classifier import EmotionClassifier
from modules.landmark_analyzer import LandmarkAnalyzer
from modules.face_tracker import FaceTracker
from modules.database import EmotionLogger

d = FaceDetector()
c = EmotionClassifier()
a = LandmarkAnalyzer()
t = FaceTracker()
l = EmotionLogger()
print('모든 모듈 초기화 OK')
"
```

```bash
# detector 단위 테스트
python3 -c "
import numpy as np
from modules.detector import FaceDetector
d = FaceDetector()

# align_face None 처리
img = np.zeros((100,100,3), dtype=np.uint8)
assert d.align_face(img, None, None) is img, 'None fallback 실패'

# 빈 이미지 감지
faces = d.find_faces(np.zeros((480,640,3), dtype=np.uint8))
print(f'빈 이미지 감지: {len(faces)}개 (0 예상)')
print('detector OK')
"
```

```bash
# classifier 단위 테스트
python3 -c "
import numpy as np
from modules.classifier import EmotionClassifier
c = EmotionClassifier()

# 최소 크기 미만
e, conf, prob = c.predict(np.zeros((30,30,3), dtype=np.uint8))
assert e == 'Neutral' and conf == 0.0, '최소 크기 처리 실패'

# 정상 크기
e, conf, prob = c.predict(np.zeros((224,224,3), dtype=np.uint8))
assert sum(prob.values()) > 0.99, 'prob_dict 합 비정상'
print(f'결과: {e} ({conf:.2f})')
print('classifier OK')
"
```

```bash
# database 단위 테스트
python3 -c "
from modules.database import EmotionLogger
import os

# 테스트용 임시 DB
l = EmotionLogger(db_path='/tmp/test_emotion.db')
sid = l.start_session('테스트')
l.log('Happy', face_id=1, session_id=sid)
l.log('Sad', face_id=1, session_id=sid)
l.flush()
logs = l.get_logs(limit=10)
assert len(logs) >= 2, 'log 기록 실패'
l.end_session(sid)
l.delete_all()
l.close()
os.remove('/tmp/test_emotion.db')
print('database OK')
"
```

### 10-2. 통합 테스트 (수동)

| 시나리오 | 수행 방법 | 확인 항목 |
|---------|----------|----------|
| 정상 동작 | 카메라 앞에서 30초 | 감정 표시, FPS >= 15, 로그 기록 |
| 저조도 | 조명 끄고 모니터 빛만으로 | 얼굴 감지 유지 |
| 다중 얼굴 | 2명 이상 | ID 구분, 개별 감정 표시 |
| 옆모습 | 고개 좌우 30° | confidence 감소 확인 |
| 안경 착용 | 안경 쓰고/벗고 | EAR 변화, 피로도 영향 확인 |
| 얼굴 가림 | 손으로 가렸다 떼기 | 캐시 0.5초 동작, 복귀 확인 |
| 장시간 | 10분 이상 | 메모리 증가 없음, FPS 안정 |
| 세션 관리 | 시작 → 종료 → 리포트 | 데이터 기록 + 통계 정상 |

### 10-3. 성능 측정

```bash
# 디버그 모드 활성화 후 FPS 확인
# app.py 사이드바 → 디버그 모드 체크 → 모듈별 소요 시간 테이블 확인

# 또는 독립 벤치마크:
python3 -c "
import cv2, time
from modules.detector import FaceDetector
from modules.classifier import EmotionClassifier
from modules.landmark_analyzer import LandmarkAnalyzer

d, c, a = FaceDetector(), EmotionClassifier(), LandmarkAnalyzer()
cap = cv2.VideoCapture(0)

times = {'detect': [], 'landmark': [], 'classify': []}
for _ in range(60):
    ret, frame = cap.read()
    if not ret: break

    t0 = time.time()
    faces = d.find_faces(frame)
    times['detect'].append(time.time()-t0)

    t0 = time.time()
    lm = a.analyze(frame)
    times['landmark'].append(time.time()-t0)

    if faces:
        x,y,w,h = faces[0][:4]
        face_img = frame[y:y+h, x:x+w]
        if face_img.size > 0:
            t0 = time.time()
            c.predict(face_img)
            times['classify'].append(time.time()-t0)

cap.release()
for k, v in times.items():
    avg = sum(v)/len(v)*1000 if v else 0
    print(f'{k}: {avg:.1f}ms 평균')
"
```

### 10-4. 엣지 케이스

| 케이스 | 입력 | 기대 결과 |
|--------|------|----------|
| 얼굴 없는 프레임 | 빈 벽 | 빈 리스트, 캐시 만료 후 "0명" |
| 64px 미만 얼굴 | 먼 거리 | classifier → Neutral, 0.0 |
| 카메라 없음 | VideoCapture 실패 | "카메라를 열 수 없습니다" 에러 |
| DB 파일 삭제 | emotion_logs.db 없음 | 자동 재생성 |
| 매우 밝은 환경 | 직사광선 | CLAHE 부작용 미미 |

---

## 11. 디버깅 힌트

```python
# 감정 분류 결과 확인
emotion, confidence, prob_dict = classifier.predict(face_img)
print(f"[DEBUG] {emotion} ({confidence:.2f}) | {prob_dict}")

# MediaPipe 랜드마크 좌표 출력
for idx, lm in enumerate(face_landmarks.landmark):
    print(f"[LM {idx}] x={lm.x:.3f} y={lm.y:.3f} z={lm.z:.3f}")

# FPS 측정
import time
prev = time.time()
# ... 프레임 처리 ...
fps = 1 / (time.time() - prev)
print(f"[FPS] {fps:.1f}")

# session_state 전체 확인
print(dict(st.session_state))

# DB 직접 조회
python3 -c "
import sqlite3
conn = sqlite3.connect('emotion_logs.db')
print('로그 수:', conn.execute('SELECT COUNT(*) FROM emotion_logs').fetchone()[0])
print('세션 수:', conn.execute('SELECT COUNT(*) FROM sessions').fetchone()[0])
print('최근 감정:', conn.execute('SELECT emotion, COUNT(*) FROM emotion_logs GROUP BY emotion').fetchall())
"

# 모듈별 소요 시간 (디버그 모드에서 자동 표시)
# app.py → debug_mode=True → 하단 테이블에서 확인
```

---

## 12. 알려진 이슈 및 트러블슈팅

| 이슈 | 원인 | 해결 | 관련 설정 |
|------|------|------|----------|
| 안경 착용 시 EAR 오인식 | MediaPipe 눈 랜드마크가 안경 테에 영향 | `EAR_BLINK_THRESHOLD` → 0.18로 낮추기 | face_tracker.py |
| 옆모습 오인식 | 정면 학습 모델 한계 | `YAW_THRESHOLD` 낮추거나 페널티 강화 | app.py |
| ID가 계속 바뀜 | 거리 기반 매칭 한계 | Step 5에서 IOU 기반으로 교체 | face_tracker.py |
| 느린 첫 실행 | 모델 다운로드 (~25MB) | `@st.cache_resource` 확인, 오프라인 사전 다운로드 | detector.py, classifier.py |
| Neutral 과다 출력 | confidence_threshold 너무 높음 | 0.25~0.30으로 낮추기 | app.py 사이드바 |
| 캘리브레이션 반복 요구 | `@st.cache_resource`로 analyzer 캐싱 안 됨 | `load_models()`에 analyzer 포함 확인 | app.py |
| 메모리 증가 | chart_data, blink_times 무한 증가 | `deque(maxlen=N)` 설정 확인 | app.py, face_tracker.py |
| DB 잠금 | Streamlit 동시 접근 | `check_same_thread=False` 확인 | database.py |
| FPS 낮음 (< 10) | classifier 매 프레임 실행 | `classify_every_n` → 3~4로 상향 | app.py 사이드바 |
| 유령 박스 | 감지 캐시 시간 너무 김 | `CACHE_EXPIRE_SEC` → 0.3으로 낮추기 | detector.py |
