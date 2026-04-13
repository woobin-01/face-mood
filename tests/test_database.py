# tests/test_database.py
import server.state as state


def test_get_session_summary_returns_emotion_counts():
    """세션의 감정 로그를 집계해 summary를 반환한다."""
    logger = state.get_logger()
    sid = logger.start_session("Test Session")
    logger.log("Happy", face_id=1, face_count=1, session_id=sid)
    logger.log("Happy", face_id=1, face_count=1, session_id=sid)
    logger.log("Sad", face_id=1, face_count=1, session_id=sid)
    logger.end_session(sid)

    summary = logger.get_session_summary(sid)

    assert summary["emotion_counts"] == {"Happy": 2, "Sad": 1}
    assert summary["dominant_emotion"] == "Happy"
    assert summary["total_logs"] == 3
    assert summary["duration_sec"] >= 0


def test_get_session_summary_empty_session():
    """감정 로그가 없는 세션은 빈 counts를 반환한다."""
    logger = state.get_logger()
    sid = logger.start_session("Empty Session")
    logger.end_session(sid)

    summary = logger.get_session_summary(sid)

    assert summary["emotion_counts"] == {}
    assert summary["dominant_emotion"] is None
    assert summary["total_logs"] == 0


def test_get_session_summary_nonexistent_session():
    """존재하지 않는 세션 ID는 None을 반환한다."""
    logger = state.get_logger()
    summary = logger.get_session_summary(9999)
    assert summary is None


def test_get_stats_with_sessions():
    """전체 통계를 반환한다."""
    logger = state.get_logger()
    sid = logger.start_session("Stats Session")
    logger.log("Happy", face_id=1, face_count=1, session_id=sid)
    logger.log("Neutral", face_id=1, face_count=1, session_id=sid)
    logger.end_session(sid)

    stats = logger.get_stats()

    assert stats["total_sessions"] == 1
    assert stats["total_logs"] == 2
    assert stats["emotion_counts"]["Happy"] == 1
    assert stats["emotion_counts"]["Neutral"] == 1
    assert stats["last_session"] is not None
    assert stats["last_session"]["name"] == "Stats Session"


def test_get_stats_empty_db():
    """데이터가 없을 때도 정상 반환한다."""
    logger = state.get_logger()
    stats = logger.get_stats()

    assert stats["total_sessions"] == 0
    assert stats["total_logs"] == 0
    assert stats["emotion_counts"] == {}
    assert stats["last_session"] is None
