# tests/test_pipeline.py
import cv2
import numpy as np

from server.pipeline import analyze_frame, decode_frame
from tests.conftest import FakeClassifier, FakeDetector


def test_decode_frame_returns_bgr_array():
    original = np.full((100, 200, 3), 128, dtype=np.uint8)
    success, encoded = cv2.imencode(".jpg", original)
    assert success

    decoded = decode_frame(encoded.tobytes())

    assert decoded is not None
    assert decoded.shape == (100, 200, 3)
    assert decoded.dtype == np.uint8


def test_decode_frame_returns_none_for_invalid_bytes():
    result = decode_frame(b"this is not a jpeg")
    assert result is None


def test_decode_frame_returns_none_for_empty_bytes():
    result = decode_frame(b"")
    assert result is None


def test_analyze_frame_with_one_face():
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    detector = FakeDetector()
    classifier = FakeClassifier()

    result = analyze_frame(image, detector, classifier)

    assert result["type"] == "result"
    assert isinstance(result["faces"], list)
    assert len(result["faces"]) == 1

    face = result["faces"][0]
    assert face["bbox"] == [10, 20, 100, 120]
    assert face["emotion"] == "Happy"
    assert 0.0 <= face["confidence"] <= 1.0
    assert face["confidence"] == 0.9


def test_analyze_frame_with_no_faces():
    class EmptyDetector:
        def find_faces(self, image):
            return []

    image = np.zeros((480, 640, 3), dtype=np.uint8)
    result = analyze_frame(image, EmptyDetector(), FakeClassifier())

    assert result["type"] == "result"
    assert result["faces"] == []


def test_analyze_frame_skips_zero_size_crop():
    """detector가 이미지 경계를 벗어난 bbox를 반환해도 크래시하지 않아야 한다."""

    class OutOfBoundsDetector:
        def find_faces(self, image):
            return [(700, 700, 100, 100, None, None)]  # 640x480 밖

    image = np.zeros((480, 640, 3), dtype=np.uint8)
    result = analyze_frame(image, OutOfBoundsDetector(), FakeClassifier())

    assert result["type"] == "result"
    assert result["faces"] == []
