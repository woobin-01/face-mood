# app.py
import cv2
import time
import streamlit as st
import pandas as pd
from collections import deque
from datetime import datetime
from modules.face_detector import FaceDetector
from modules.emotion_classifier import EmotionClassifier
from modules.emotion_logger import EmotionLogger
from modules.landmark_analyzer import LandmarkAnalyzer
from modules.face_tracker import FaceTracker

# --- 상수 ---
EMOTION_COLORS = {
    'Happy': (0, 255, 0), 'Sad': (255, 0, 0), 'Angry': (0, 0, 255),
    'Disgust': (0, 128, 255), 'Fear': (255, 0, 255),
    'Surprise': (0, 255, 255), 'Neutral': (200, 200, 200),
}
EMOTION_EMOJI = {
    'Happy': '😊', 'Sad': '😢', 'Angry': '😠', 'Disgust': '🤢',
    'Fear': '😨', 'Surprise': '😲', 'Neutral': '😐',
}
EMOTION_SCORE = {
    'Happy': 3, 'Surprise': 2, 'Neutral': 0,
    'Sad': -1, 'Fear': -2, 'Disgust': -2, 'Angry': -3,
}
CAMERA_RETRY_LIMIT = 5
CAMERA_RETRY_DELAY = 0.5
# 고개 방향 임계값: 이 각도 이상이면 신뢰도 감소
YAW_THRESHOLD = 25.0
PITCH_THRESHOLD = 20.0

st.set_page_config(page_title="정서 모니터링 시스템", layout="centered")
st.title("실시간 정서 모니터링 시스템")

# --- 개인정보 동의 ---
if "privacy_agreed" not in st.session_state:
    st.session_state.privacy_agreed = False

if not st.session_state.privacy_agreed:
    st.info("이 시스템은 카메라 영상을 실시간으로 분석하여 감정을 인식합니다.")
    with st.expander("개인정보 처리 안내", expanded=True):
        st.markdown("""
        **수집 항목:** 감정 분류 결과, 감지 인원 수, 타임스탬프
        **수집하지 않는 항목:** 얼굴 이미지, 영상, 생체 정보

        - 모든 영상 처리는 **이 기기에서만** 이루어지며 외부 서버로 전송되지 않습니다.
        - 카메라 영상은 분석 즉시 폐기되며 어디에도 저장되지 않습니다.
        - 저장되는 데이터는 감정 라벨과 시간 정보만 포함하며, 개인을 식별할 수 없습니다.
        - 저장된 데이터는 설정한 보존 기간 이후 자동으로 삭제됩니다.
        - 대시보드에서 언제든 수동으로 데이터를 삭제할 수 있습니다.
        """)
    if st.button("동의하고 시작하기", type="primary", width="stretch"):
        st.session_state.privacy_agreed = True
        st.rerun()
    st.stop()

# --- 사이드바 설정 ---
with st.sidebar:
    st.header("설정")
    confidence_threshold = st.slider("신뢰도 임계값", 0.10, 0.90, 0.30, 0.05)
    smoothing_window = st.slider("평활화 윈도우", 3, 15, 5)
    classify_every_n = st.slider("분류 주기 (프레임)", 1, 5, 2)
    negative_alert_sec = st.slider("부정 감정 알림 (초)", 30, 300, 60, 10)
    face_margin = st.slider("얼굴 마진", 0.0, 0.50, 0.25, 0.05)
    blur_threshold = st.slider("블러 임계값", 10.0, 150.0, 50.0, 5.0)

    st.divider()
    debug_mode = st.checkbox("디버그 모드", value=False, help="각 모델의 raw 예측 결과를 표시합니다")

    st.divider()
    st.header("세션")

# --- 모델 로드 ---
@st.cache_resource
def load_models():
    return FaceDetector(), EmotionClassifier(), LandmarkAnalyzer()

detector, classifier, analyzer = load_models()
logger = EmotionLogger()

# --- session_state 초기화 ---
if "frame_count" not in st.session_state:
    st.session_state.frame_count = 0
if "face_tracker" not in st.session_state:
    st.session_state.face_tracker = FaceTracker(smoothing_window=smoothing_window, decay=0.55)
if "chart_data" not in st.session_state:
    st.session_state.chart_data = deque(maxlen=100)
if "recent_transitions" not in st.session_state:
    st.session_state.recent_transitions = deque(maxlen=5)
if "current_session" not in st.session_state:
    st.session_state.current_session = None

# --- 세션 관리 UI ---
with st.sidebar:
    if st.session_state.current_session is None:
        session_name = st.text_input("세션 이름", placeholder="예: 1교시, 팀 회의")
        if st.button("세션 시작", disabled=not session_name, use_container_width=True):
            sid = logger.start_session(session_name)
            st.session_state.current_session = sid
            st.rerun()
    else:
        session_info = logger.get_session(st.session_state.current_session)
        if session_info:
            st.success(f"**{session_info[1]}** 진행 중")
            st.caption(f"시작: {session_info[2][:19]}")
        if st.button("세션 종료", type="primary", use_container_width=True):
            logger.end_session(st.session_state.current_session)
            st.session_state.current_session = None
            st.rerun()

    # 최근 세션 목록
    recent_sessions = logger.get_sessions(limit=5)
    if recent_sessions:
        st.caption("최근 세션")
        for s in recent_sessions:
            status = "진행중" if s[3] is None else s[3][:16]
            st.text(f"{s[1]} ({s[2][:16]})")

# --- 메인 UI ---
st.caption("🔒 로컬 처리 · 영상 미저장 · 감정 메타데이터만 기록")

FATIGUE_LABEL = {
    'normal': ('정상', (200, 200, 200)),
    'mild': ('경미한 피로', (0, 200, 255)),
    'high': ('피로 누적', (0, 100, 255)),
    'drowsy': ('졸음 주의!', (0, 0, 255)),
}

run = st.checkbox("카메라 시작", value=False)
summary_placeholder = st.empty()
frame_placeholder = st.empty()
status_placeholder = st.empty()
alert_placeholder = st.empty()
transition_placeholder = st.empty()
chart_placeholder = st.empty()
debug_placeholder = st.empty()


def is_blurry(image, threshold):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return cv2.Laplacian(gray, cv2.CV_64F).var() < threshold


def combine_emotion(model_emotion, model_confidence, prob_dict, landmark_correction):
    # 랜드마크 보정이 없으면 모델 결과 사용
    if landmark_correction is None:
        return model_emotion

    # 모델과 랜드마크가 일치하면 확정
    if model_emotion == landmark_correction:
        return model_emotion

    # 랜드마크 보정을 우선: 모델 신뢰도가 높을 때만 모델 결과 사용
    if model_emotion != 'Neutral' and model_confidence >= 0.55:
        return model_emotion

    # 그 외에는 랜드마크 보정을 신뢰
    return landmark_correction


def find_nearest_landmark(landmark_faces, cx, cy):
    """추적된 얼굴에 가장 가까운 랜드마크 결과 매칭"""
    best = None
    best_dist = float('inf')
    for lf in landmark_faces:
        if lf['center'] is None:
            continue
        lx, ly = lf['center']
        d = (cx - lx) ** 2 + (cy - ly) ** 2
        if d < best_dist:
            best_dist = d
            best = lf
    return best


def try_read_frame(cap):
    success, frame = cap.read()
    if success:
        return True, frame, cap
    for _ in range(CAMERA_RETRY_LIMIT):
        time.sleep(CAMERA_RETRY_DELAY)
        cap.release()
        cap = cv2.VideoCapture(0)
        if cap.isOpened():
            success, frame = cap.read()
            if success:
                return True, frame, cap
    return False, None, cap


if run:
    cap = cv2.VideoCapture(0)

    if not cap.isOpened():
        st.error("카메라를 열 수 없습니다.")
    else:
        calibration_placeholder = st.empty()
        status_placeholder.info("정서 모니터링 가동 중... 체크박스를 해제하면 종료됩니다.")
        tracker = st.session_state.face_tracker
        session_id = st.session_state.current_session

        try:
            while run:
                success, frame, cap = try_read_frame(cap)
                if not success:
                    st.warning("카메라 연결이 끊어졌습니다. 재연결에 실패했습니다.")
                    break

                st.session_state.frame_count += 1
                faces = detector.find_faces(frame)

                # 다중 얼굴 랜드마크 분석
                lm_result = analyzer.analyze(frame)
                calibrated = lm_result['calibrated']
                landmark_faces = lm_result['faces']

                if not calibrated:
                    remaining = analyzer.CALIBRATION_COUNT - len(analyzer.calibration_frames)
                    calibration_placeholder.warning(
                        f"캘리브레이션 중... 정면을 바라보고 가만히 계세요. ({remaining}프레임 남음)"
                    )
                else:
                    calibration_placeholder.empty()

                matched_faces = tracker.update(faces)
                active_alerts = []
                debug_faces = []

                for (face_id, (x, y, w, h, left_eye, right_eye)) in matched_faces:
                    # 마진 추가
                    fh, fw = frame.shape[:2]
                    mx = int(w * face_margin)
                    my = int(h * face_margin)
                    x1 = max(0, x - mx)
                    y1 = max(0, y - my)
                    x2 = min(fw, x + w + mx)
                    y2 = min(fh, y + h + my)
                    face_img = frame[y1:y2, x1:x2]
                    if face_img.size == 0:
                        continue

                    # 얼굴 정렬
                    if left_eye and right_eye:
                        local_left = (left_eye[0] - x1, left_eye[1] - y1)
                        local_right = (right_eye[0] - x1, right_eye[1] - y1)
                        face_img = detector.align_face(face_img, local_left, local_right)

                    # 이 얼굴에 가장 가까운 랜드마크 매칭
                    face_cx = x + w // 2
                    face_cy = y + h // 2
                    matched_lm = find_nearest_landmark(landmark_faces, face_cx, face_cy)
                    correction = matched_lm['correction'] if matched_lm else None
                    lm_deltas = matched_lm.get('deltas') if matched_lm else None

                    # 고개 방향에 따른 신뢰도 페널티 계산
                    pose_penalty = 1.0
                    if matched_lm and 'yaw' in matched_lm:
                        abs_yaw = abs(matched_lm['yaw'])
                        abs_pitch = abs(matched_lm['pitch'])
                        if abs_yaw > YAW_THRESHOLD or abs_pitch > PITCH_THRESHOLD:
                            # 각도가 클수록 페널티 증가 (최대 60% 감소)
                            yaw_pen = max(0, (abs_yaw - YAW_THRESHOLD) / 30.0)
                            pitch_pen = max(0, (abs_pitch - PITCH_THRESHOLD) / 25.0)
                            pose_penalty = max(0.4, 1.0 - max(yaw_pen, pitch_pen))

                    # 시선 + 깜빡임 감지 (매 프레임)
                    if matched_lm:
                        if 'ear' in matched_lm:
                            tracker.update_blink(face_id, matched_lm['ear'])
                        if 'gaze_score' in matched_lm:
                            tracker.update_gaze(face_id, matched_lm['looking_at_screen'], matched_lm['gaze_score'])

                    # N프레임마다 감정 분류
                    if st.session_state.frame_count % classify_every_n == 0:
                        if is_blurry(face_img, blur_threshold):
                            emotion = tracker.get_smoothed_emotion(face_id)
                        else:
                            if debug_mode:
                                raw_emotion, confidence, prob_dict, dbg = classifier.predict(face_img, detail=True)
                            else:
                                raw_emotion, confidence, prob_dict = classifier.predict(face_img)
                                dbg = None
                            confidence *= pose_penalty  # 고개 방향 페널티 적용
                            combined = combine_emotion(raw_emotion, confidence, prob_dict, correction)

                            if debug_mode and dbg:
                                delta_str = '-'
                                if lm_deltas:
                                    delta_str = (
                                        f"eye:{lm_deltas['eye_openness']:+.3f} "
                                        f"brow:{lm_deltas['brow_height']:+.3f} "
                                        f"mouth:{lm_deltas['mouth_openness']:+.3f} "
                                        f"curve:{lm_deltas['mouth_curve']:+.3f}"
                                    )
                                debug_faces.append({
                                    'id': face_id,
                                    'hs': f"{dbg['hs_top']} ({dbg['hs_conf']:.0%})",
                                    'model_conf': f"{confidence:.0%}",
                                    'landmark': correction or '-',
                                    'deltas': delta_str,
                                    'final': combined,
                                })

                            # 랜드마크 보정이 적용됐으면 신뢰도 체크 무시
                            landmark_applied = correction is not None and combined == correction
                            if landmark_applied or confidence >= confidence_threshold:
                                effective_conf = max(confidence, 0.5) if landmark_applied else confidence
                                ev = tracker.add_emotion(face_id, combined, effective_conf)

                                if ev['transition']:
                                    from_e, to_e = ev['transition']
                                    logger.log_transition(face_id, from_e, to_e, session_id)
                                    ef = EMOTION_EMOJI.get(from_e, '')
                                    et = EMOTION_EMOJI.get(to_e, '')
                                    st.session_state.recent_transitions.append(
                                        f"#{face_id} {ef} {from_e} → {et} {to_e}"
                                    )

                                    # 급변 이벤트
                                    if ev['rapid']:
                                        desc = f"Face #{face_id}: {from_e} → {to_e} (급변)"
                                        logger.log_event('rapid_change', desc, session_id)
                                        st.session_state.recent_transitions.append(
                                            f"⚡ #{face_id} 급변! {ef}{from_e} → {et}{to_e}"
                                        )

                                    # 그룹 동기화 이벤트
                                    if ev['group_sync']:
                                        others = ', '.join(f'#{fid}' for fid in ev['group_sync'])
                                        desc = f"#{face_id}+{others} → 동시에 {to_e}"
                                        logger.log_event('group_sync', desc, session_id)
                                        st.session_state.recent_transitions.append(
                                            f"🔗 그룹 동기화: #{face_id}+{others} → {et}{to_e}"
                                        )

                            emotion = tracker.get_smoothed_emotion(face_id)

                        logger.log(emotion, face_id=face_id, face_count=len(matched_faces), session_id=session_id)

                        st.session_state.chart_data.append({
                            'time': datetime.now().strftime('%H:%M:%S'),
                            'face': f'Face {face_id}',
                            'emotion': emotion,
                        })
                    else:
                        emotion = tracker.get_last_emotion(face_id)

                    # 부정 감정 알림
                    neg_dur = tracker.get_negative_duration(face_id)
                    if neg_dur >= negative_alert_sec:
                        m, s = int(neg_dur // 60), int(neg_dur % 60)
                        active_alerts.append(f"Face {face_id}: 부정 감정 {m}분 {s}초 지속 중")

                    # 피로도 알림
                    fatigue_level, bpm, prolonged = tracker.get_fatigue_level(face_id)
                    if fatigue_level in ('high', 'drowsy'):
                        fatigue_label, _ = FATIGUE_LABEL[fatigue_level]
                        active_alerts.append(
                            f"Face {face_id}: {fatigue_label} (깜빡임 {bpm}회/분)"
                        )

                    # 영상 위 표시
                    emoji = EMOTION_EMOJI.get(emotion, '')
                    color = EMOTION_COLORS.get(emotion, (200, 200, 200))
                    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
                    cv2.putText(frame, f"#{face_id} {emoji} {emotion}", (x, y - 10),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)

                    # 집중도 + 피로도 + 시선 표시 (박스 아래)
                    focus = tracker.get_focus_score(face_id)
                    looking = tracker.tracks[face_id]['looking_at_screen'] if face_id in tracker.tracks else True
                    gaze_icon = "👁" if looking else "👁‍🗨"

                    info_y = y + h + 18
                    focus_color = (0, 200, 0) if focus >= 70 else (0, 180, 255) if focus >= 40 else (0, 0, 255)
                    cv2.putText(frame, f"{gaze_icon} Focus:{focus}", (x, info_y),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, focus_color, 2)

                    if fatigue_level != 'normal':
                        fatigue_text, fatigue_color = FATIGUE_LABEL[fatigue_level]
                        cv2.putText(frame, f"{fatigue_text}", (x, info_y + 18),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, fatigue_color, 2)

                # 요약 카드
                if matched_faces:
                    face_emotions = [tracker.get_last_emotion(fid) for fid, _ in matched_faces]
                    avg = sum(EMOTION_SCORE.get(e, 0) for e in face_emotions) / len(face_emotions)
                    if avg >= 1.5:
                        mood = "😊 긍정"
                    elif avg >= 0.3:
                        mood = "🙂 약간 긍정"
                    elif avg >= -0.3:
                        mood = "😐 중립"
                    elif avg >= -1.5:
                        mood = "😟 약간 부정"
                    else:
                        mood = "😢 부정"
                    # 피로도 요약
                    fatigue_counts = {}
                    for fid, _ in matched_faces:
                        fl, _, _ = tracker.get_fatigue_level(fid)
                        fatigue_counts[fl] = fatigue_counts.get(fl, 0) + 1
                    fatigue_summary = ""
                    if fatigue_counts.get('drowsy', 0) > 0:
                        fatigue_summary = f" | 😴 졸음 {fatigue_counts['drowsy']}명"
                    elif fatigue_counts.get('high', 0) > 0:
                        fatigue_summary = f" | 😪 피로 {fatigue_counts['high']}명"
                    elif fatigue_counts.get('mild', 0) > 0:
                        fatigue_summary = f" | 🥱 경미한 피로 {fatigue_counts['mild']}명"

                    avg_focus = sum(tracker.get_focus_score(fid) for fid, _ in matched_faces) // len(matched_faces)
                    summary_placeholder.markdown(
                        f"**감지 인원: {len(matched_faces)}명 | 분위기: {mood} | 집중도: {avg_focus}점{fatigue_summary}**"
                    )
                else:
                    summary_placeholder.markdown("**감지 인원: 0명**")

                # 알림
                if active_alerts:
                    alert_placeholder.error("\n\n".join(active_alerts))
                else:
                    alert_placeholder.empty()

                # 전환 이벤트
                if st.session_state.recent_transitions:
                    transition_placeholder.info(
                        "**최근 감정 전환**\n\n" + "\n\n".join(st.session_state.recent_transitions)
                    )

                # 영상 출력
                frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                frame_placeholder.image(frame_rgb, channels="RGB", width="stretch")

                # 실시간 차트
                if st.session_state.frame_count % 20 == 0 and st.session_state.chart_data:
                    df = pd.DataFrame(list(st.session_state.chart_data))
                    df['score'] = df['emotion'].map(EMOTION_SCORE).fillna(0)
                    pivot = df.groupby(['time', 'face'])['score'].mean().reset_index()
                    pivot = pivot.pivot(index='time', columns='face', values='score').fillna(0)
                    chart_placeholder.line_chart(pivot, height=200)

                # 디버그 패널
                if debug_mode and debug_faces:
                    lines = ["| Face | HSEmotion | 신뢰도 | 랜드마크 보정 | 델타값 | 최종 |",
                             "|------|-----------|--------|--------------|--------|------|"]
                    for d in debug_faces:
                        lines.append(
                            f"| #{d['id']} | {d['hs']} | {d['model_conf']} | {d['landmark']} | {d['deltas']} | **{d['final']}** |"
                        )
                    debug_placeholder.markdown("\n".join(lines))

        finally:
            logger.flush()
            cap.release()
else:
    st.info("체크박스를 눌러 카메라를 시작하세요.")
