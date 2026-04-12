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


# ---- combine_emotion ---------------------------------------------------


from server.pipeline import combine_emotion


def test_combine_emotion_no_correction():
    """랜드마크 보정 없이 정면을 보면 분류기 결과 그대로."""
    emotion, conf = combine_emotion("Happy", 0.9, None, 0.0, 0.0)
    assert emotion == "Happy"
    assert conf == 0.9


def test_combine_emotion_landmark_override():
    """랜드마크 correction이 있으면 감정을 오버라이드한다."""
    emotion, conf = combine_emotion("Neutral", 0.8, "Happy", 0.0, 0.0)
    assert emotion == "Happy"
    assert conf == 0.8


def test_combine_emotion_yaw_penalty():
    """yaw 30도: 15도 초과분 15도 × 0.02 = 0.30 페널티."""
    emotion, conf = combine_emotion("Happy", 1.0, None, 30.0, 0.0)
    # confidence = 1.0 * max(0.3, 1.0 - 0.30) = 0.70
    assert emotion == "Happy"
    assert abs(conf - 0.70) < 0.01


def test_combine_emotion_extreme_angle_floors_at_30pct():
    """극단적 각도에서도 신뢰도가 30% 아래로 내려가지 않는다."""
    emotion, conf = combine_emotion("Happy", 1.0, None, 80.0, 80.0)
    assert conf == 0.3


def test_combine_emotion_normalizes_pitch_near_180():
    """solvePnP가 pitch를 -170도로 반환해도 -10도로 정규화된다."""
    # pitch=-170 → 정규화 → -10도 → 페널티 0 (15도 이내)
    emotion, conf = combine_emotion("Happy", 0.9, None, 0.0, -170.0)
    assert emotion == "Happy"
    assert conf == 0.9  # 페널티 없음


def test_combine_emotion_normalizes_positive_pitch_near_180():
    """pitch=175도 → 정규화 → 5도 → 페널티 없음."""
    emotion, conf = combine_emotion("Happy", 0.8, None, 0.0, 175.0)
    assert conf == 0.8


# ---- match_landmark_to_face --------------------------------------------


from server.pipeline import match_landmark_to_face


def test_match_landmark_center_inside_bbox():
    """center가 bbox 안에 있으면 매칭된다."""
    bbox = [10, 20, 100, 120]
    landmark_faces = [{"center": (60, 80), "yaw": 5.0, "pitch": -3.0}]
    result = match_landmark_to_face(bbox, landmark_faces)
    assert result is not None
    assert result["center"] == (60, 80)


def test_match_landmark_center_outside_bbox():
    """center가 bbox 밖이면 None."""
    bbox = [10, 20, 100, 120]
    landmark_faces = [{"center": (300, 300), "yaw": 0.0, "pitch": 0.0}]
    result = match_landmark_to_face(bbox, landmark_faces)
    assert result is None


def test_match_landmark_empty_list():
    """landmark_faces가 비어있으면 None."""
    bbox = [10, 20, 100, 120]
    result = match_landmark_to_face(bbox, [])
    assert result is None


def test_match_landmark_picks_first_match():
    """여러 후보 중 첫 번째 매칭을 반환한다."""
    bbox = [0, 0, 200, 200]
    landmark_faces = [
        {"center": (50, 50), "yaw": 1.0},
        {"center": (100, 100), "yaw": 2.0},
    ]
    result = match_landmark_to_face(bbox, landmark_faces)
    assert result["yaw"] == 1.0


# ---- analyze_frame with tracker + analyzer ------------------------------


from modules.face_tracker import FaceTracker
from tests.conftest import FakeAnalyzer


def test_analyze_frame_with_tracker_assigns_id():
    """tracker가 있으면 faces에 id 필드가 추가된다."""
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    detector = FakeDetector()
    classifier = FakeClassifier()
    tracker = FaceTracker()
    analyzer = FakeAnalyzer()

    result = analyze_frame(image, detector, classifier, tracker, analyzer)

    assert result["type"] == "result"
    assert len(result["faces"]) == 1
    face = result["faces"][0]
    assert "id" in face
    assert face["id"] == 1


def test_analyze_frame_with_tracker_includes_head_pose():
    """analyzer가 캘리브레이션 완료 상태이면 head_pose가 포함된다."""
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    detector = FakeDetector()
    classifier = FakeClassifier()
    tracker = FaceTracker()
    analyzer = FakeAnalyzer()

    result = analyze_frame(image, detector, classifier, tracker, analyzer)

    face = result["faces"][0]
    assert "head_pose" in face
    assert face["head_pose"]["yaw"] == 0.0
    assert face["head_pose"]["pitch"] == 0.0


def test_analyze_frame_with_tracker_returns_calibrating_false():
    """캘리브레이션 완료 후 calibrating=false."""
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    result = analyze_frame(
        image, FakeDetector(), FakeClassifier(), FaceTracker(), FakeAnalyzer()
    )
    assert result["calibrating"] is False
    assert result["calibration_remaining"] == 0


def test_analyze_frame_calibrating_state():
    """캘리브레이션 중에는 calibrating=true, head_pose 없음."""

    class CalibratingAnalyzer:
        CALIBRATION_COUNT = 15

        def __init__(self):
            self.calibration_frames = [None] * 5  # 5/15 진행
            self.baseline = None

        def analyze(self, image):
            return {"calibrated": False, "faces": []}

    image = np.zeros((480, 640, 3), dtype=np.uint8)
    result = analyze_frame(
        image, FakeDetector(), FakeClassifier(), FaceTracker(), CalibratingAnalyzer()
    )

    assert result["calibrating"] is True
    assert result["calibration_remaining"] == 10
    face = result["faces"][0]
    assert "head_pose" not in face


def test_analyze_frame_transitions_empty_on_first_frame():
    """첫 프레임에서는 전환이 없다."""
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    result = analyze_frame(
        image, FakeDetector(), FakeClassifier(), FaceTracker(), FakeAnalyzer()
    )
    assert result["transitions"] == []


def test_analyze_frame_without_tracker_backward_compatible():
    """tracker/analyzer 없이 호출하면 기존 Stage 2 응답 shape."""
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    result = analyze_frame(image, FakeDetector(), FakeClassifier())

    assert result["type"] == "result"
    assert len(result["faces"]) == 1
    face = result["faces"][0]
    assert "id" not in face
    assert "transitions" not in result
    assert "calibrating" not in result
