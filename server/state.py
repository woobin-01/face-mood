# server/state.py
"""모델 싱글톤 보관소.

main.py의 lifespan에서 load_models()를 호출해 detector/classifier/
tracker/analyzer/logger를 1회 로드한다. WebSocket 핸들러는 get_*()로
인스턴스를 가져온다.

테스트에서는 _detector / _classifier 등에 페이크 객체를 직접 할당해
실제 모델 로딩을 우회한다 (tests/conftest.py 참고).
"""

_detector = None
_classifier = None
_tracker = None
_analyzer = None
_logger = None


def load_models() -> None:
    """실제 모델을 로드해 모듈 변수에 보관한다.

    무거운 import를 함수 안에 둔 이유: 테스트가 페이크를 주입할 때
    modules/* 의 무거운 import (mediapipe, torch, hsemotion)가
    트리거되지 않도록 하기 위함.
    """
    global _detector, _classifier, _tracker, _analyzer, _logger
    from modules.detector import FaceDetector
    from modules.classifier import EmotionClassifier
    from modules.face_tracker import FaceTracker
    from modules.landmark_analyzer import LandmarkAnalyzer
    from modules.database import EmotionLogger

    _detector = FaceDetector()
    _classifier = EmotionClassifier()
    _tracker = FaceTracker()
    _analyzer = LandmarkAnalyzer()
    _logger = EmotionLogger()


def get_detector():
    if _detector is None:
        raise RuntimeError("FaceDetector가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _detector


def get_classifier():
    if _classifier is None:
        raise RuntimeError("EmotionClassifier가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _classifier


def get_tracker():
    if _tracker is None:
        raise RuntimeError("FaceTracker가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _tracker


def get_analyzer():
    if _analyzer is None:
        raise RuntimeError("LandmarkAnalyzer가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _analyzer


def get_logger():
    if _logger is None:
        raise RuntimeError("EmotionLogger가 로드되지 않았습니다. load_models() 또는 테스트 fixture를 확인하세요.")
    return _logger
