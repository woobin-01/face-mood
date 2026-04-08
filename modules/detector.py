# modules/detector.py — 얼굴 감지 + 정렬 (MediaPipe BlazeFace)
import cv2
import time
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import urllib.request
import os

MODEL_PATH = os.path.join(os.path.dirname(__file__), "blaze_face_short_range.tflite")
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite"

# 이전 프레임 결과 유지 시간 (초)
CACHE_EXPIRE_SEC = 0.5


class FaceDetector:
    def __init__(self, min_detection_confidence=0.5):
        """MediaPipe BlazeFace 기반 얼굴 감지기 초기화"""
        if not os.path.exists(MODEL_PATH):
            try:
                urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
            except Exception:
                if os.path.exists(MODEL_PATH):
                    os.remove(MODEL_PATH)
                raise RuntimeError(f"얼굴 감지 모델 다운로드 실패: {MODEL_URL}")

        base_options = python.BaseOptions(model_asset_path=MODEL_PATH)
        options = vision.FaceDetectorOptions(
            base_options=base_options,
            min_detection_confidence=min_detection_confidence,
        )
        self.detector = vision.FaceDetector.create_from_options(options)

        # 저조도 보정용 CLAHE
        self.clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

        # 이전 프레임 결과 캐시
        self._last_faces = []
        self._last_time = 0.0

    def _enhance_low_light(self, image):
        """저조도 환경 대응: CLAHE 기반 밝기 보정"""
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = self.clahe.apply(l)
        enhanced = cv2.merge([l, a, b])
        return cv2.cvtColor(enhanced, cv2.COLOR_LAB2BGR)

    def find_faces(self, image):
        """BGR 이미지를 받아 (x, y, w, h, left_eye, right_eye) 리스트를 반환. 감지 실패 시 이전 프레임 결과 유지."""
        h, w, _ = image.shape

        # 저조도 보정 적용 후 감지
        enhanced = self._enhance_low_light(image)
        rgb = cv2.cvtColor(enhanced, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        results = self.detector.detect(mp_image)

        faces = []
        for detection in results.detections:
            box = detection.bounding_box
            x1 = max(0, box.origin_x)
            y1 = max(0, box.origin_y)
            bw = min(box.width, w - x1)
            bh = min(box.height, h - y1)
            if bw <= 0 or bh <= 0:
                continue

            # keypoint 0 = right eye, keypoint 1 = left eye
            keypoints = detection.keypoints
            if keypoints and len(keypoints) >= 2:
                right_eye = (int(keypoints[0].x * w), int(keypoints[0].y * h))
                left_eye = (int(keypoints[1].x * w), int(keypoints[1].y * h))
            else:
                right_eye = None
                left_eye = None

            faces.append((x1, y1, bw, bh, left_eye, right_eye))

        # 감지 실패 시 이전 프레임 결과를 짧은 시간 동안 유지
        if faces:
            self._last_faces = faces
            self._last_time = time.time()
        elif time.time() - self._last_time < CACHE_EXPIRE_SEC:
            faces = self._last_faces

        return faces

    @staticmethod
    def align_face(image, left_eye, right_eye):
        """눈 좌표를 기준으로 얼굴을 수평 정렬. 눈 좌표가 없으면 원본 반환."""
        if left_eye is None or right_eye is None:
            return image

        dx = right_eye[0] - left_eye[0]
        dy = right_eye[1] - left_eye[1]
        angle = np.degrees(np.arctan2(dy, dx))

        # 회전 각도가 미미하면 정렬 생략
        if abs(angle) < 1.0:
            return image

        eye_center = (
            (left_eye[0] + right_eye[0]) // 2,
            (left_eye[1] + right_eye[1]) // 2,
        )
        h, w = image.shape[:2]
        M = cv2.getRotationMatrix2D(eye_center, angle, scale=1.0)
        aligned = cv2.warpAffine(image, M, (w, h), flags=cv2.INTER_CUBIC)
        return aligned
