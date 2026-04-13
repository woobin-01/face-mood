# modules/database.py
import sqlite3
import time
import os
from datetime import datetime, timedelta


DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "emotion_logs.db")


class EmotionLogger:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._init_db()
        self._migrate_db()
        # 배치 쓰기 버퍼
        self._log_buffer = []
        self._transition_buffer = []
        self._flush_interval = 5.0
        self._last_flush = time.time()

    def _init_db(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS emotion_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                emotion TEXT NOT NULL,
                face_id INTEGER,
                face_count INTEGER NOT NULL DEFAULT 1,
                session_id INTEGER
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS emotion_transitions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                face_id INTEGER NOT NULL,
                from_emotion TEXT NOT NULL,
                to_emotion TEXT NOT NULL,
                session_id INTEGER
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                description TEXT,
                session_id INTEGER
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT
            )
        """)
        self.conn.commit()

    def _migrate_db(self):
        """기존 테이블에 새 컬럼 추가 (이미 있으면 무시)"""
        migrations = [
            ("emotion_logs", "face_id", "INTEGER"),
            ("emotion_logs", "session_id", "INTEGER"),
            ("emotion_transitions", "session_id", "INTEGER"),
        ]
        for table, column, col_type in migrations:
            try:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
            except sqlite3.OperationalError:
                pass
        self.conn.commit()

    # --- 배치 쓰기 ---

    def log(self, emotion, face_id=None, face_count=1, session_id=None):
        self._log_buffer.append(
            (datetime.now().isoformat(), emotion, face_id, face_count, session_id)
        )
        self._maybe_flush()

    def log_transition(self, face_id, from_emotion, to_emotion, session_id=None):
        self._transition_buffer.append(
            (datetime.now().isoformat(), face_id, from_emotion, to_emotion, session_id)
        )
        self._maybe_flush()

    def _maybe_flush(self):
        now = time.time()
        if len(self._log_buffer) >= 50 or now - self._last_flush >= self._flush_interval:
            self.flush()

    def flush(self):
        if self._log_buffer:
            self.conn.executemany(
                "INSERT INTO emotion_logs (timestamp, emotion, face_id, face_count, session_id) VALUES (?, ?, ?, ?, ?)",
                self._log_buffer,
            )
            self._log_buffer.clear()
        if self._transition_buffer:
            self.conn.executemany(
                "INSERT INTO emotion_transitions (timestamp, face_id, from_emotion, to_emotion, session_id) VALUES (?, ?, ?, ?, ?)",
                self._transition_buffer,
            )
            self._transition_buffer.clear()
        self.conn.commit()
        self._last_flush = time.time()

    # --- 세션 관리 ---

    def start_session(self, name):
        cur = self.conn.execute(
            "INSERT INTO sessions (name, start_time) VALUES (?, ?)",
            (name, datetime.now().isoformat()),
        )
        self.conn.commit()
        return cur.lastrowid

    def end_session(self, session_id):
        if session_id is None:
            return
        self.flush()
        self.conn.execute(
            "UPDATE sessions SET end_time = ? WHERE id = ?",
            (datetime.now().isoformat(), session_id),
        )
        self.conn.commit()

    def get_sessions(self, limit=50):
        return self.conn.execute(
            "SELECT id, name, start_time, end_time FROM sessions ORDER BY start_time DESC LIMIT ?",
            (limit,),
        ).fetchall()

    def get_session(self, session_id):
        return self.conn.execute(
            "SELECT id, name, start_time, end_time FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()

    # --- 이벤트 ---

    def log_event(self, event_type, description, session_id=None):
        self.conn.execute(
            "INSERT INTO events (timestamp, event_type, description, session_id) VALUES (?, ?, ?, ?)",
            (datetime.now().isoformat(), event_type, description, session_id),
        )
        self.conn.commit()

    def get_events(self, start=None, end=None, session_id=None, limit=50):
        self.flush()
        if session_id:
            return self.conn.execute(
                "SELECT timestamp, event_type, description FROM events WHERE session_id = ? ORDER BY timestamp DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        if start and end:
            return self.conn.execute(
                "SELECT timestamp, event_type, description FROM events WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp DESC LIMIT ?",
                (start, end, limit),
            ).fetchall()
        return self.conn.execute(
            "SELECT timestamp, event_type, description FROM events ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()

    # --- 요약 ---

    def get_session_summary(self, session_id):
        """세션의 감정 통계를 집계해 반환한다. 세션이 없으면 None."""
        self.flush()
        session = self.get_session(session_id)
        if session is None:
            return None

        sid, name, start_time, end_time = session

        rows = self.conn.execute(
            "SELECT emotion, COUNT(*) as cnt FROM emotion_logs "
            "WHERE session_id = ? GROUP BY emotion ORDER BY cnt DESC",
            (session_id,),
        ).fetchall()
        emotion_counts = {row[0]: row[1] for row in rows}
        total_logs = sum(emotion_counts.values())
        dominant_emotion = rows[0][0] if rows else None

        duration_sec = 0
        if start_time and end_time:
            start = datetime.fromisoformat(start_time)
            end = datetime.fromisoformat(end_time)
            duration_sec = int((end - start).total_seconds())

        return {
            "emotion_counts": emotion_counts,
            "dominant_emotion": dominant_emotion,
            "total_logs": total_logs,
            "duration_sec": duration_sec,
        }

    def get_stats(self):
        """전체 통계를 반환한다."""
        self.flush()
        total_sessions = self.conn.execute(
            "SELECT COUNT(*) FROM sessions"
        ).fetchone()[0]
        total_logs = self.conn.execute(
            "SELECT COUNT(*) FROM emotion_logs"
        ).fetchone()[0]

        rows = self.conn.execute(
            "SELECT emotion, COUNT(*) FROM emotion_logs "
            "GROUP BY emotion ORDER BY COUNT(*) DESC"
        ).fetchall()
        emotion_counts = {row[0]: row[1] for row in rows}

        last_session = self.conn.execute(
            "SELECT id, name, start_time, end_time FROM sessions "
            "ORDER BY start_time DESC LIMIT 1"
        ).fetchone()

        return {
            "total_sessions": total_sessions,
            "total_logs": total_logs,
            "emotion_counts": emotion_counts,
            "last_session": {
                "id": last_session[0],
                "name": last_session[1],
                "start_time": last_session[2],
                "end_time": last_session[3],
            } if last_session else None,
        }

    # --- 조회 ---

    def get_logs(self, limit=None):
        query = "SELECT timestamp, emotion, face_count FROM emotion_logs ORDER BY timestamp DESC"
        if limit:
            query += f" LIMIT {int(limit)}"
        return self.conn.execute(query).fetchall()

    def get_logs_between(self, start, end, session_id=None):
        self.flush()
        if session_id:
            return self.conn.execute(
                "SELECT timestamp, emotion, face_id, face_count FROM emotion_logs WHERE timestamp BETWEEN ? AND ? AND session_id = ? ORDER BY timestamp",
                (start, end, session_id),
            ).fetchall()
        return self.conn.execute(
            "SELECT timestamp, emotion, face_id, face_count FROM emotion_logs WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp",
            (start, end),
        ).fetchall()

    def get_emotion_counts(self, start=None, end=None):
        self.flush()
        if start and end:
            return self.conn.execute(
                "SELECT emotion, COUNT(*) as cnt FROM emotion_logs WHERE timestamp BETWEEN ? AND ? GROUP BY emotion ORDER BY cnt DESC",
                (start, end),
            ).fetchall()
        return self.conn.execute(
            "SELECT emotion, COUNT(*) as cnt FROM emotion_logs GROUP BY emotion ORDER BY cnt DESC"
        ).fetchall()

    def get_hourly_negative_counts(self, date_str):
        self.flush()
        return self.conn.execute(
            """
            SELECT CAST(strftime('%H', timestamp) AS INTEGER) as hour, COUNT(*) as cnt
            FROM emotion_logs
            WHERE date(timestamp) = ? AND emotion IN ('Sad', 'Angry', 'Disgust', 'Fear')
            GROUP BY hour ORDER BY hour
            """,
            (date_str,),
        ).fetchall()

    def get_transitions(self, start=None, end=None, limit=50, session_id=None):
        self.flush()
        if session_id:
            return self.conn.execute(
                "SELECT timestamp, face_id, from_emotion, to_emotion FROM emotion_transitions WHERE session_id = ? ORDER BY timestamp DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        if start and end:
            return self.conn.execute(
                "SELECT timestamp, face_id, from_emotion, to_emotion FROM emotion_transitions WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp DESC LIMIT ?",
                (start, end, limit),
            ).fetchall()
        return self.conn.execute(
            "SELECT timestamp, face_id, from_emotion, to_emotion FROM emotion_transitions ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()

    def get_transition_counts(self, start=None, end=None):
        self.flush()
        if start and end:
            return self.conn.execute(
                "SELECT from_emotion || ' → ' || to_emotion as transition, COUNT(*) as cnt FROM emotion_transitions WHERE timestamp BETWEEN ? AND ? GROUP BY transition ORDER BY cnt DESC",
                (start, end),
            ).fetchall()
        return self.conn.execute(
            "SELECT from_emotion || ' → ' || to_emotion as transition, COUNT(*) as cnt FROM emotion_transitions GROUP BY transition ORDER BY cnt DESC"
        ).fetchall()

    # --- 삭제 ---

    def delete_before(self, before_date):
        self.conn.execute("DELETE FROM emotion_logs WHERE timestamp < ?", (before_date,))
        self.conn.commit()

    def delete_all(self):
        self.conn.execute("DELETE FROM emotion_logs")
        self.conn.execute("DELETE FROM emotion_transitions")
        self.conn.execute("DELETE FROM events")
        self.conn.execute("DELETE FROM sessions")
        self.conn.commit()

    def purge_old_logs(self, retention_days=30):
        cutoff = (datetime.now() - timedelta(days=retention_days)).isoformat()
        self.conn.execute("DELETE FROM emotion_logs WHERE timestamp < ?", (cutoff,))
        self.conn.execute("DELETE FROM emotion_transitions WHERE timestamp < ?", (cutoff,))
        self.conn.commit()

    def close(self):
        self.flush()
        self.conn.close()
