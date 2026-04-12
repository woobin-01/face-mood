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

    # solvePnP + RQDecomp3x3가 pitch를 ±180° 근처로 반환하는 경우 정규화
    if abs(yaw) > 90:
        yaw = (180 - yaw) if yaw > 0 else -(180 + yaw)
    if abs(pitch) > 90:
        pitch = (180 - pitch) if pitch > 0 else -(180 + pitch)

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


def analyze_frame(image: np.ndarray, detector, classifier, tracker=None, analyzer=None) -> dict:
    """단일 BGR 프레임을 분석해 결과 dict를 반환한다.

    tracker=None이면 Stage 2 호환 모드 (ID 없음).
    tracker가 있으면 ID 할당 + 평활화 + 전환 감지.
    analyzer가 있으면 고개 방향 페널티 + 랜드마크 감정 보정.
    """
    h_img, w_img = image.shape[:2]
    detected = detector.find_faces(image)

    # 트래커 ID 할당
    if tracker is not None:
        tracked = tracker.update(detected)
    else:
        tracked = [(None, det) for det in detected]

    # 랜드마크 분석
    calibrating = False
    calibration_remaining = 0
    landmark_faces = []
    if analyzer is not None:
        landmark_result = analyzer.analyze(image)
        if not landmark_result.get("calibrated", True):
            calibrating = True
            calibration_remaining = max(
                0, analyzer.CALIBRATION_COUNT - len(analyzer.calibration_frames)
            )
        landmark_faces = landmark_result.get("faces", [])

    transitions = []
    faces_out = []

    for face_id, det in tracked:
        x, y, w, h = det[0], det[1], det[2], det[3]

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
        bbox = [x1, y1, x2 - x1, y2 - y1]

        # 랜드마크 보정
        head_pose = None
        lm_face = match_landmark_to_face(bbox, landmark_faces)
        if lm_face is not None:
            emotion, confidence = combine_emotion(
                emotion,
                confidence,
                lm_face.get("correction"),
                lm_face.get("yaw", 0.0),
                lm_face.get("pitch", 0.0),
            )
            head_pose = {
                "yaw": round(lm_face["yaw"], 1),
                "pitch": round(lm_face["pitch"], 1),
            }

        face_entry = {
            "bbox": bbox,
            "emotion": str(emotion),
            "confidence": float(round(confidence, 4)),
        }

        # 트래커 있으면 ID + 평활화 + 전환 감지
        if face_id is not None:
            face_entry["id"] = face_id
            event = tracker.add_emotion(face_id, emotion, confidence)
            face_entry["emotion"] = tracker.get_smoothed_emotion(face_id)
            if event.get("transition"):
                transitions.append(
                    {
                        "face_id": face_id,
                        "from": event["transition"][0],
                        "to": event["transition"][1],
                    }
                )

        if head_pose is not None:
            face_entry["head_pose"] = head_pose

        faces_out.append(face_entry)

    result = {"type": "result", "faces": faces_out}

    if tracker is not None:
        result["transitions"] = transitions
        result["calibrating"] = calibrating
        result["calibration_remaining"] = calibration_remaining

    return result
