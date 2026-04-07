# modules/landmark_analyzer.py
import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import urllib.request
import os

MODEL_PATH = os.path.join(os.path.dirname(__file__), "face_landmarker.task")
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task"

# MediaPipe Face Mesh 주요 랜드마크 인덱스
LEFT_EYEBROW = [70, 63, 105, 66, 107]
RIGHT_EYEBROW = [300, 293, 334, 296, 336]
LEFT_EYE_TOP, LEFT_EYE_BOTTOM = 159, 145
LEFT_EYE_INNER, LEFT_EYE_OUTER = 133, 33
RIGHT_EYE_TOP, RIGHT_EYE_BOTTOM = 386, 374
RIGHT_EYE_INNER, RIGHT_EYE_OUTER = 362, 263
MOUTH_LEFT, MOUTH_RIGHT = 61, 291
MOUTH_TOP, MOUTH_BOTTOM = 13, 14
UPPER_LIP, LOWER_LIP = 0, 17
NOSE_TIP = 1
FOREHEAD = 10
CHIN = 152
# 홍채 (MediaPipe 478 랜드마크 중 468~477)
LEFT_IRIS_CENTER = 468
RIGHT_IRIS_CENTER = 473

# 고개 방향 추정용 3D 모델 좌표
HEAD_POSE_3D = np.array([
    (0.0, 0.0, 0.0),          # Nose tip
    (0.0, -330.0, -65.0),     # Chin
    (-225.0, 170.0, -135.0),  # Left eye outer
    (225.0, 170.0, -135.0),   # Right eye outer
    (-150.0, -150.0, -125.0), # Mouth left
    (150.0, -150.0, -125.0),  # Mouth right
], dtype=np.float64)
HEAD_POSE_LANDMARKS = [NOSE_TIP, CHIN, 33, 263, MOUTH_LEFT, MOUTH_RIGHT]


class LandmarkAnalyzer:
    def __init__(self):
        if not os.path.exists(MODEL_PATH):
            try:
                urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
            except Exception:
                if os.path.exists(MODEL_PATH):
                    os.remove(MODEL_PATH)
                raise RuntimeError(f"랜드마크 모델 다운로드 실패: {MODEL_URL}")

        base_options = python.BaseOptions(model_asset_path=MODEL_PATH)
        options = vision.FaceLandmarkerOptions(
            base_options=base_options,
            num_faces=5,
        )
        self.landmarker = vision.FaceLandmarker.create_from_options(options)

        self.baseline = None
        self.calibration_frames = []
        self.CALIBRATION_COUNT = 15
        self._dist_coeffs = np.zeros((4, 1), dtype=np.float64)

    def _estimate_head_pose(self, lm, h, w):
        """랜드마크에서 고개 방향(yaw, pitch) 추정. 도(degree) 단위 반환."""
        image_points = np.array([
            (lm[i].x * w, lm[i].y * h) for i in HEAD_POSE_LANDMARKS
        ], dtype=np.float64)

        focal_length = w
        camera_matrix = np.array([
            [focal_length, 0, w / 2],
            [0, focal_length, h / 2],
            [0, 0, 1],
        ], dtype=np.float64)

        success, rvec, tvec = cv2.solvePnP(
            HEAD_POSE_3D, image_points, camera_matrix, self._dist_coeffs,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
        if not success:
            return 0.0, 0.0

        rmat, _ = cv2.Rodrigues(rvec)
        angles, _, _, _, _, _ = cv2.RQDecomp3x3(rmat)
        pitch, yaw, _ = angles
        return float(yaw), float(pitch)

    def _estimate_gaze(self, lm):
        """홍채 위치로 시선 방향 추정. Returns: (looking_at_screen: bool, gaze_score: 0~1)"""
        try:
            l_iris = lm[LEFT_IRIS_CENTER]
            r_iris = lm[RIGHT_IRIS_CENTER]
        except (IndexError, KeyError):
            return True, 1.0  # 홍채 랜드마크 없으면 정면으로 간주

        # 홍채가 눈 중심에서 얼마나 벗어났는지 계산
        # 왼쪽 눈
        l_inner, l_outer = lm[LEFT_EYE_INNER], lm[LEFT_EYE_OUTER]
        l_center_x = (l_inner.x + l_outer.x) / 2
        l_center_y = (lm[LEFT_EYE_TOP].y + lm[LEFT_EYE_BOTTOM].y) / 2
        l_width = abs(l_inner.x - l_outer.x) + 1e-6
        l_height = abs(lm[LEFT_EYE_TOP].y - lm[LEFT_EYE_BOTTOM].y) + 1e-6
        l_h_dev = abs(l_iris.x - l_center_x) / l_width
        l_v_dev = abs(l_iris.y - l_center_y) / l_height

        # 오른쪽 눈
        r_inner, r_outer = lm[RIGHT_EYE_INNER], lm[RIGHT_EYE_OUTER]
        r_center_x = (r_inner.x + r_outer.x) / 2
        r_center_y = (lm[RIGHT_EYE_TOP].y + lm[RIGHT_EYE_BOTTOM].y) / 2
        r_width = abs(r_inner.x - r_outer.x) + 1e-6
        r_height = abs(lm[RIGHT_EYE_TOP].y - lm[RIGHT_EYE_BOTTOM].y) + 1e-6
        r_h_dev = abs(r_iris.x - r_center_x) / r_width
        r_v_dev = abs(r_iris.y - r_center_y) / r_height

        avg_dev = ((l_h_dev + r_h_dev) / 2 + (l_v_dev + r_v_dev) / 2) / 2
        gaze_score = max(0.0, min(1.0, 1.0 - avg_dev * 2.5))
        looking = gaze_score > 0.55

        return looking, float(gaze_score)

    def _get_all_landmarks(self, image):
        """BGR 이미지에서 모든 얼굴의 랜드마크 반환"""
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        results = self.landmarker.detect(mp_image)

        if not results.face_landmarks:
            return []
        return results.face_landmarks

    def _dist(self, lm, i, j, h, w):
        p1 = lm[i]
        p2 = lm[j]
        return np.sqrt(((p1.x - p2.x) * w) ** 2 + ((p1.y - p2.y) * h) ** 2)

    def _compute_features(self, lm, h, w):
        face_height = self._dist(lm, FOREHEAD, CHIN, h, w)
        if face_height == 0:
            return None

        left_ear = self._dist(lm, LEFT_EYE_TOP, LEFT_EYE_BOTTOM, h, w) / \
                   self._dist(lm, LEFT_EYE_INNER, LEFT_EYE_OUTER, h, w)
        right_ear = self._dist(lm, RIGHT_EYE_TOP, RIGHT_EYE_BOTTOM, h, w) / \
                    self._dist(lm, RIGHT_EYE_INNER, RIGHT_EYE_OUTER, h, w)
        eye_openness = (left_ear + right_ear) / 2

        left_brow_height = sum(
            (lm[FOREHEAD].y - lm[i].y) for i in LEFT_EYEBROW
        ) / len(LEFT_EYEBROW) / (lm[FOREHEAD].y - lm[CHIN].y + 1e-6)
        right_brow_height = sum(
            (lm[FOREHEAD].y - lm[i].y) for i in RIGHT_EYEBROW
        ) / len(RIGHT_EYEBROW) / (lm[FOREHEAD].y - lm[CHIN].y + 1e-6)
        brow_height = (left_brow_height + right_brow_height) / 2

        mouth_ver = self._dist(lm, MOUTH_TOP, MOUTH_BOTTOM, h, w)
        mouth_hor = self._dist(lm, MOUTH_LEFT, MOUTH_RIGHT, h, w)
        mouth_openness = mouth_ver / (mouth_hor + 1e-6)

        mouth_center_y = (lm[MOUTH_TOP].y + lm[MOUTH_BOTTOM].y) / 2
        left_corner_y = lm[MOUTH_LEFT].y
        right_corner_y = lm[MOUTH_RIGHT].y
        avg_corner_y = (left_corner_y + right_corner_y) / 2
        mouth_curve = (avg_corner_y - mouth_center_y) * h / face_height

        return {
            'eye_openness': eye_openness,
            'brow_height': brow_height,
            'mouth_openness': mouth_openness,
            'mouth_curve': mouth_curve,
        }

    def analyze(self, image):
        """
        모든 얼굴의 랜드마크를 분석하여 감정 보정 힌트 반환.

        Returns:
            dict with keys:
                'calibrated': 캘리브레이션 완료 여부
                'faces': list of dict, 각각 {'center': (x,y), 'correction': str|None}
        """
        h, w = image.shape[:2]
        all_landmarks = self._get_all_landmarks(image)

        if not all_landmarks:
            return {'calibrated': self.baseline is not None, 'faces': []}

        face_results = []

        for lm in all_landmarks:
            center = (int(lm[NOSE_TIP].x * w), int(lm[NOSE_TIP].y * h))

            # EAR (Eye Aspect Ratio) — 캘리브레이션 전에도 계산
            left_ear_val = self._dist(lm, LEFT_EYE_TOP, LEFT_EYE_BOTTOM, h, w) / \
                           (self._dist(lm, LEFT_EYE_INNER, LEFT_EYE_OUTER, h, w) + 1e-6)
            right_ear_val = self._dist(lm, RIGHT_EYE_TOP, RIGHT_EYE_BOTTOM, h, w) / \
                            (self._dist(lm, RIGHT_EYE_INNER, RIGHT_EYE_OUTER, h, w) + 1e-6)
            ear = (left_ear_val + right_ear_val) / 2

            features = self._compute_features(lm, h, w)
            if features is None:
                continue

            # 고개 방향 추정
            yaw, pitch = self._estimate_head_pose(lm, h, w)

            # 캘리브레이션: 첫 번째 얼굴의 첫 N프레임으로 기준선 설정
            if self.baseline is None:
                self.calibration_frames.append(features)
                if len(self.calibration_frames) >= self.CALIBRATION_COUNT:
                    self.baseline = {}
                    for key in features:
                        self.baseline[key] = np.mean([f[key] for f in self.calibration_frames])
                    self.calibration_frames = []
                return {'calibrated': False, 'faces': []}

            deltas = {k: features[k] - self.baseline[k] for k in features}
            correction = self._get_correction(deltas)
            looking, gaze_score = self._estimate_gaze(lm)

            face_results.append({
                'center': center,
                'correction': correction,
                'deltas': deltas,
                'yaw': yaw,
                'pitch': pitch,
                'ear': ear,
                'looking_at_screen': looking,
                'gaze_score': gaze_score,
            })

        return {'calibrated': self.baseline is not None, 'faces': face_results}

    def _get_correction(self, deltas):
        eye = deltas['eye_openness']
        brow = deltas['brow_height']
        mouth_open = deltas['mouth_openness']
        curve = deltas['mouth_curve']

        # 입꼬리 올라감 → Happy
        if curve < -0.035:
            return 'Happy'
        # 눈 찡그림 + 입꼬리 살짝 올라감 → 웃음 (눈웃음)
        if eye < -0.06 and curve < -0.01:
            return 'Happy'

        if eye > 0.05 and mouth_open > 0.1 and brow > 0.02:
            return 'Surprise'

        if brow < -0.03 and curve > 0.1:
            return 'Angry'

        if curve > 0.12 and brow > 0.01:
            return 'Sad'

        if eye > 0.05 and brow > 0.03 and abs(mouth_open) < 0.08:
            return 'Fear'

        # 모든 변화가 작으면 Neutral
        if abs(eye) < 0.06 and abs(brow) < 0.025 and abs(mouth_open) < 0.06 and abs(curve) < 0.035:
            return 'Neutral'

        return None
