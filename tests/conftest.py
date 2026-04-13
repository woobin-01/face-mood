# tests/conftest.py
"""테스트 공용 fixture.

- server.state에 페이크 detector/classifier/analyzer를 주입해 실제 모델 로딩을 우회.
- tracker는 가벼우므로 실제 FaceTracker를 사용.
- logger는 실제 EmotionLogger를 임시 DB로 사용.
- pipeline.analyze_frame이 사용하는 인터페이스만 흉내냄.
"""
import os
import tempfile

import pytest

import server.state as state
from modules.database import EmotionLogger
from modules.face_tracker import FaceTracker


class FakeDetector:
    """1명을 항상 동일한 위치에서 찾는 페이크 detector."""

    def find_faces(self, image):
        # FaceDetector.find_faces 반환 형식:
        # [(x, y, w, h, left_eye, right_eye), ...]
        return [(10, 20, 100, 120, None, None)]


class FakeClassifier:
    """항상 Happy 0.9를 반환하는 페이크 classifier."""

    def predict(self, face_image):
        # EmotionClassifier.predict 반환 형식:
        # (emotion: str, confidence: float, prob_dict: dict)
        probs = {
            "Happy": 0.9,
            "Sad": 0.02,
            "Angry": 0.02,
            "Disgust": 0.02,
            "Fear": 0.02,
            "Surprise": 0.01,
            "Neutral": 0.01,
        }
        return ("Happy", 0.9, probs)


class FakeAnalyzer:
    """캘리브레이션 완료 상태를 반환하는 페이크 analyzer.

    FakeDetector의 bbox (10, 20, 100, 120)의 중심 (60, 80)에
    매칭되는 얼굴 1개를 반환한다.
    """

    CALIBRATION_COUNT = 15

    def __init__(self):
        self.calibration_frames = []
        self.baseline = True  # non-None = calibrated

    def analyze(self, image):
        return {
            "calibrated": True,
            "faces": [
                {
                    "center": (60, 80),
                    "correction": None,
                    "deltas": {},
                    "yaw": 0.0,
                    "pitch": 0.0,
                    "ear": 0.3,
                    "looking_at_screen": True,
                    "gaze_score": 1.0,
                }
            ],
        }


@pytest.fixture(autouse=True)
def fake_models():
    """모든 테스트에서 server.state에 페이크 모델 + 실제 트래커 + 임시 DB 로거를 주입."""
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    state._detector = FakeDetector()
    state._classifier = FakeClassifier()
    state._tracker = FaceTracker()
    state._analyzer = FakeAnalyzer()
    state._logger = EmotionLogger(db_path=db_path)
    yield
    state._logger.close()
    os.unlink(db_path)
    state._detector = None
    state._classifier = None
    state._tracker = None
    state._analyzer = None
    state._logger = None
