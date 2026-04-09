# modules/classifier.py
import cv2
import numpy as np
import torch

# PyTorch 2.6+ 호환 패치:
# - hsemotion의 .pt 파일은 full-model pickle 포맷 → weights_only=False 필요
# - 일부 체크포인트는 CUDA 디바이스로 저장되어 있음 → map_location='cpu' 강제
# 모델은 hsemotion 공식 GitHub에서만 받음.
_orig_torch_load = torch.load
def _torch_load_compat(*args, **kwargs):
    kwargs.setdefault("weights_only", False)
    kwargs.setdefault("map_location", torch.device("cpu"))
    return _orig_torch_load(*args, **kwargs)
torch.load = _torch_load_compat

from hsemotion.facial_emotions import HSEmotionRecognizer

# 최소 얼굴 크기 (이하면 분류 건너뜀)
MIN_FACE_SIZE = 64


class EmotionClassifier:
    def __init__(self):
        # HSEmotion (EfficientNet-B0, AFEW 학습)
        # NOTE: 감정 모델 정확도 개선은 마이그레이션 완료 후 별도 태스크로 진행 예정.
        self.hs_model = HSEmotionRecognizer(
            model_name='enet_b0_8_best_afew', device='cpu'
        )
        self.hs_labels = [
            'Anger', 'Contempt', 'Disgust', 'Fear',
            'Happiness', 'Neutral', 'Sadness', 'Surprise',
        ]
        self.hs_label_map = {
            'Anger': 'Angry', 'Contempt': 'Disgust', 'Disgust': 'Disgust',
            'Fear': 'Fear', 'Happiness': 'Happy', 'Neutral': 'Neutral',
            'Sadness': 'Sad', 'Surprise': 'Surprise',
        }

        # CLAHE 조명 보정기
        self.clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

        # 통합 감정 라벨
        self.emotions = ['Happy', 'Sad', 'Angry', 'Disgust', 'Fear', 'Surprise', 'Neutral']

    def _preprocess(self, face_image):
        lab = cv2.cvtColor(face_image, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = self.clahe.apply(l)
        lab = cv2.merge([l, a, b])
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

    def _hs_predict(self, rgb_image):
        """HSEmotion 예측 → 확률 딕셔너리 반환"""
        _, scores = self.hs_model.predict_emotions(rgb_image, logits=True)
        scores = np.array(scores)
        probs = np.exp(scores - scores.max()) / np.exp(scores - scores.max()).sum()

        prob_dict = {e: 0.0 for e in self.emotions}
        for i, label in enumerate(self.hs_labels):
            mapped = self.hs_label_map[label]
            prob_dict[mapped] += float(probs[i])
        return prob_dict

    def predict(self, face_image, detail=False):
        """
        HSEmotion 단독 예측.
        Returns: (emotion, confidence, prob_dict)
        detail=True이면 추가로 디버그 정보도 반환.
        """
        h, w = face_image.shape[:2]

        if h < MIN_FACE_SIZE or w < MIN_FACE_SIZE:
            empty = {e: 0.0 for e in self.emotions}
            if detail:
                return 'Neutral', 0.0, empty, {'hs_top': 'Neutral', 'hs_conf': 0.0}
            return 'Neutral', 0.0, empty

        face_image = self._preprocess(face_image)
        rgb = cv2.cvtColor(face_image, cv2.COLOR_BGR2RGB)

        hs_probs = self._hs_predict(rgb)
        top_emotion = max(hs_probs, key=hs_probs.get)
        confidence = hs_probs[top_emotion]

        if detail:
            debug_info = {
                'hs_top': top_emotion,
                'hs_conf': float(confidence),
            }
            return top_emotion, float(confidence), hs_probs, debug_info

        return top_emotion, float(confidence), hs_probs
