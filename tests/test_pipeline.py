# tests/test_pipeline.py
import cv2
import numpy as np

from server.pipeline import decode_frame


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
