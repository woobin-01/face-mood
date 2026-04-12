# server/pipeline.py
"""프레임 디코드 + 분석 파이프라인.

브라우저에서 JPEG 바이트를 받아 BGR numpy 배열로 디코드하고,
detector + classifier를 호출해 얼굴 위치 및 감정을 추론한다.

함수는 detector/classifier를 인자로 받기 때문에 페이크로 단위 테스트
가능하다. 실제 모델 인스턴스 주입은 main.py에서 server.state를 통해 한다.
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np


def combine_emotion(
    classifier_emotion: str,
    classifier_confidence: float,
    landmark_correction,
    yaw: float,
    pitch: float,
) -> tuple:
    """분류기 결과와 랜드마크 보정을 합쳐 최종 감정 + 신뢰도를 반환한다.

    - landmark_correction이 None이 아니면 감정을 오버라이드.
    - yaw/pitch가 15도 초과하면 초과분 × 2%씩 신뢰도 감쇠.
    - 신뢰도 하한 30%.
    """
    emotion = classifier_emotion
    confidence = classifier_confidence

    if landmark_correction is not None:
        emotion = landmark_correction

    yaw_penalty = max(0.0, (abs(yaw) - 15.0) * 0.02)
    pitch_penalty = max(0.0, (abs(pitch) - 15.0) * 0.02)
    confidence = confidence * max(0.3, 1.0 - yaw_penalty - pitch_penalty)

    return emotion, round(confidence, 4)


def match_landmark_to_face(bbox: list, landmark_faces: list):
    """detector bbox 안에 center가 포함되는 landmark 결과를 찾는다.

    bbox: [x, y, w, h]
    landmark_faces: LandmarkAnalyzer.analyze()["faces"] 리스트
    Returns: 매칭된 dict 또는 None
    """
    x, y, w, h = bbox
    for lf in landmark_faces:
        cx, cy = lf["center"]
        if x <= cx <= x + w and y <= cy <= y + h:
            return lf
    return None


def decode_frame(jpeg_bytes: bytes) -> Optional[np.ndarray]:
    """JPEG 바이트를 BGR numpy 배열로 디코드한다.

    실패 시 None을 반환한다 (호출자가 에러 응답을 보내고 다음 프레임을 기다림).
    """
    if not jpeg_bytes:
        return None
    arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        return None
    return image


def analyze_frame(image: np.ndarray, detector, classifier) -> dict:
    """단일 BGR 프레임을 분석해 결과 dict를 반환한다.

    Returns:
        {
            "type": "result",
            "faces": [
                {"bbox": [x, y, w, h], "emotion": str, "confidence": float},
                ...
            ],
        }
    """
    h_img, w_img = image.shape[:2]
    detected = detector.find_faces(image)

    faces_out = []
    for det in detected:
        x, y, w, h = det[0], det[1], det[2], det[3]

        # 경계 클램프 및 양수 검사
        x1 = max(0, int(x))
        y1 = max(0, int(y))
        x2 = min(w_img, int(x) + int(w))
        y2 = min(h_img, int(y) + int(h))
        if x2 <= x1 or y2 <= y1:
            continue

        crop = image[y1:y2, x1:x2]
        if crop.size == 0:
            continue

        emotion, confidence, _probs = classifier.predict(crop)
        faces_out.append(
            {
                "bbox": [x1, y1, x2 - x1, y2 - y1],
                "emotion": str(emotion),
                "confidence": float(confidence),
            }
        )

    return {"type": "result", "faces": faces_out}
