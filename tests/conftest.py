# tests/conftest.py
"""테스트 공용 fixture.

- server.state에 페이크 detector/classifier를 주입해 실제 모델 로딩을 우회.
- pipeline.analyze_frame이 사용하는 인터페이스만 흉내냄.
"""
import pytest

import server.state as state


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


@pytest.fixture(autouse=True)
def fake_models():
    """모든 테스트에서 server.state에 페이크 모델을 주입."""
    state._detector = FakeDetector()
    state._classifier = FakeClassifier()
    yield
    state._detector = None
    state._classifier = None
