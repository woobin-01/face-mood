# pages/dashboard.py
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from modules.emotion_logger import EmotionLogger

st.set_page_config(page_title="감정 통계 대시보드", layout="wide")
st.title("감정 통계 대시보드")

logger = EmotionLogger()
logger.purge_old_logs(retention_days=30)

# --- 필터: 기간 + 세션 ---
col_date1, col_date2, col_session = st.columns(3)
with col_date1:
    start_date = st.date_input("시작 날짜", value=datetime.now().date() - timedelta(days=7))
with col_date2:
    end_date = st.date_input("종료 날짜", value=datetime.now().date())

start_str = datetime.combine(start_date, datetime.min.time()).isoformat()
end_str = datetime.combine(end_date, datetime.max.time()).isoformat()

sessions = logger.get_sessions(limit=30)
session_options = {"전체": None}
for s in sessions:
    label = f"{s[1]} ({s[2][:16]})"
    session_options[label] = s[0]

with col_session:
    selected_session_label = st.selectbox("세션 필터", list(session_options.keys()))
    selected_session_id = session_options[selected_session_label]

# --- 데이터 로드 ---
logs = logger.get_logs_between(start_str, end_str, session_id=selected_session_id)

if not logs:
    st.warning("선택한 기간에 기록된 데이터가 없습니다.")
    st.stop()

df = pd.DataFrame(logs, columns=["timestamp", "emotion", "face_id", "face_count"])
df["timestamp"] = pd.to_datetime(df["timestamp"])

# --- 요약 지표 ---
st.subheader("요약")
col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("총 감지 횟수", len(df))
with col2:
    most_common = df["emotion"].mode()[0]
    st.metric("가장 많은 감정", most_common)
with col3:
    negative_emotions = {"Sad", "Angry", "Disgust", "Fear"}
    negative_ratio = df["emotion"].isin(negative_emotions).mean() * 100
    st.metric("부정 감정 비율", f"{negative_ratio:.1f}%")
with col4:
    unique_faces = df["face_id"].dropna().nunique()
    st.metric("감지된 인원 수", unique_faces if unique_faces > 0 else "-")

# --- 감정 분포 ---
st.subheader("감정 분포")
emotion_counts = df["emotion"].value_counts().reset_index()
emotion_counts.columns = ["emotion", "count"]
st.bar_chart(emotion_counts, x="emotion", y="count", horizontal=True)

# --- 개인별 감정 분포 ---
if unique_faces > 0:
    st.subheader("개인별 감정 분포")
    face_df = df[df["face_id"].notna()].copy()
    face_df["face_id"] = face_df["face_id"].astype(int)
    face_emotion = face_df.groupby(["face_id", "emotion"]).size().reset_index(name="count")
    face_pivot = face_emotion.pivot(index="face_id", columns="emotion", values="count").fillna(0)
    st.bar_chart(face_pivot)

# --- 시간대별 감정 타임라인 ---
st.subheader("시간대별 감정 변화")
df["hour"] = df["timestamp"].dt.floor("h")
timeline = df.groupby(["hour", "emotion"]).size().reset_index(name="count")
timeline_pivot = timeline.pivot(index="hour", columns="emotion", values="count").fillna(0)
st.line_chart(timeline_pivot)

# --- 일별 감정 추이 ---
st.subheader("일별 감정 추이")
df["date"] = df["timestamp"].dt.date
daily = df.groupby(["date", "emotion"]).size().reset_index(name="count")
daily_pivot = daily.pivot(index="date", columns="emotion", values="count").fillna(0)
st.bar_chart(daily_pivot)

# --- 부정 감정 피크 시간대 ---
st.subheader("부정 감정 피크 시간대")
negative_df = df[df["emotion"].isin(negative_emotions)].copy()
if negative_df.empty:
    st.info("선택한 기간에 부정 감정이 감지되지 않았습니다.")
else:
    negative_df["hour_of_day"] = negative_df["timestamp"].dt.hour
    hourly_neg = negative_df.groupby("hour_of_day").size().reset_index(name="count")
    hourly_neg.columns = ["시간", "부정 감정 횟수"]
    st.bar_chart(hourly_neg, x="시간", y="부정 감정 횟수")
    peak_hour = hourly_neg.loc[hourly_neg["부정 감정 횟수"].idxmax(), "시간"]
    st.info(f"부정 감정이 가장 많이 감지된 시간대: **{int(peak_hour)}시**")

# --- 감정 전환 패턴 ---
st.subheader("감정 전환 패턴")
transition_counts = logger.get_transition_counts(start_str, end_str)
if transition_counts:
    tc_df = pd.DataFrame(transition_counts, columns=["전환", "횟수"])
    col_tc1, col_tc2 = st.columns([2, 1])
    with col_tc1:
        st.bar_chart(tc_df.head(10), x="전환", y="횟수")
    with col_tc2:
        st.dataframe(tc_df.head(10), hide_index=True)

    recent_transitions = logger.get_transitions(start_str, end_str, limit=20, session_id=selected_session_id)
    if recent_transitions:
        rt_df = pd.DataFrame(recent_transitions, columns=["시간", "Face ID", "이전 감정", "이후 감정"])
        rt_df["시간"] = pd.to_datetime(rt_df["시간"]).dt.strftime("%m/%d %H:%M:%S")
        st.caption("최근 감정 전환 이벤트")
        st.dataframe(rt_df, hide_index=True, width="stretch")
else:
    st.info("선택한 기간에 감정 전환 이벤트가 없습니다.")

# --- 최근 로그 테이블 ---
st.subheader("최근 감정 로그")
recent = df.sort_values("timestamp", ascending=False).head(50)
display_cols = ["timestamp", "emotion", "face_id", "face_count"]
rename_map = {"timestamp": "시간", "emotion": "감정", "face_id": "Face ID", "face_count": "감지 인원"}
st.dataframe(
    recent[display_cols].rename(columns=rename_map),
    width="stretch",
    hide_index=True,
)

# --- 데이터 관리 ---
st.divider()
st.subheader("데이터 관리")
st.caption("저장된 데이터는 감정 라벨과 시간 정보만 포함하며, 개인을 식별할 수 없습니다.")

col_del1, col_del2 = st.columns(2)
with col_del1:
    retention = st.selectbox("자동 삭제 기준", ["7일", "14일", "30일", "90일"], index=2)
    retention_map = {"7일": 7, "14일": 14, "30일": 30, "90일": 90}
    if st.button("기준 이전 데이터 삭제"):
        logger.purge_old_logs(retention_days=retention_map[retention])
        st.success(f"{retention} 이전 데이터를 삭제했습니다.")
        st.rerun()
with col_del2:
    st.warning("아래 버튼을 누르면 모든 감정 로그가 영구 삭제됩니다.")
    if st.button("전체 데이터 삭제", type="primary"):
        logger.delete_all()
        st.success("모든 데이터가 삭제되었습니다.")
        st.rerun()
