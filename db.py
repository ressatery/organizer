import os
from contextlib import contextmanager
from datetime import datetime, time, timedelta

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

load_dotenv()  # читає налаштування з файлу .env

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    username      VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(200) NOT NULL,
    created_at    TIMESTAMP NOT NULL DEFAULT NOW()
);

-- календарі, підключені з файлів .ics
CREATE TABLE IF NOT EXISTS calendars (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    name        VARCHAR(100) NOT NULL,
    file_name   VARCHAR(255),
    imported_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_calendar_name UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS events (
    id           SERIAL PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    calendar_id  INTEGER REFERENCES calendars (id) ON DELETE CASCADE,
    title        VARCHAR(200) NOT NULL,
    description  TEXT,
    start_time   TIMESTAMP NOT NULL,
    end_time     TIMESTAMP NOT NULL,
    source       VARCHAR(50) NOT NULL DEFAULT 'manual',
    external_uid VARCHAR(255),
    created_at   TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_event_time CHECK (end_time > start_time)
);

CREATE TABLE IF NOT EXISTS tasks (
    id                SERIAL PRIMARY KEY,
    user_id           INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    event_id          INTEGER REFERENCES events (id) ON DELETE SET NULL,
    title             VARCHAR(200) NOT NULL,
    description       TEXT,
    due_date          DATE NOT NULL,
    priority          SMALLINT NOT NULL DEFAULT 2 CHECK (priority BETWEEN 1 AND 3),
    estimated_minutes INTEGER NOT NULL DEFAULT 30 CHECK (estimated_minutes > 0),
    is_done           BOOLEAN NOT NULL DEFAULT FALSE,
    completed_at      TIMESTAMP,
    created_at        TIMESTAMP NOT NULL DEFAULT NOW()
);

-- оновлення бази, яку створила попередня версія (там не було цих колонок)
ALTER TABLE events ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users (id) ON DELETE CASCADE;
ALTER TABLE events ADD COLUMN IF NOT EXISTS calendar_id INTEGER REFERENCES calendars (id) ON DELETE CASCADE;
ALTER TABLE events DROP CONSTRAINT IF EXISTS events_external_uid_key;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users (id) ON DELETE CASCADE;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS event_id INTEGER REFERENCES events (id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_events_start ON events (start_time);
CREATE INDEX IF NOT EXISTS idx_events_user ON events (user_id);
CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks (due_date);
CREATE INDEX IF NOT EXISTS idx_tasks_user ON tasks (user_id);
CREATE INDEX IF NOT EXISTS idx_tasks_event ON tasks (event_id);
-- одна й та сама подія з .ics не дублюється в межах календаря
CREATE UNIQUE INDEX IF NOT EXISTS uq_events_calendar_uid ON events (calendar_id, external_uid);
"""

# завдання разом з назвою і часом пов'язаної події
TASKS_SELECT = """SELECT t.*, e.title AS event_title, e.start_time AS event_start
                  FROM tasks t LEFT JOIN events e ON e.id = t.event_id"""


def get_connection():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "organizer_db"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", ""),
    )


@contextmanager
def get_cursor():
    conn = get_connection()
    try:
        with conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                yield cur
    finally:
        conn.close()


def init_db():
    with get_cursor() as cur:
        cur.execute(SCHEMA_SQL)


# users

def create_user(username, password_hash):
    with get_cursor() as cur:
        cur.execute(
            """INSERT INTO users (username, password_hash)
               VALUES (%s, %s) RETURNING id, username""",
            (username, password_hash),
        )
        return dict(cur.fetchone())


def claim_old_records(user_id):
    with get_cursor() as cur:
        cur.execute("UPDATE events SET user_id = %s WHERE user_id IS NULL", (user_id,))
        cur.execute("UPDATE tasks SET user_id = %s WHERE user_id IS NULL", (user_id,))


def get_user(username):
    with get_cursor() as cur:
        cur.execute("SELECT * FROM users WHERE username = %s", (username,))
        return cur.fetchone()


# calendars

def save_calendar(user_id, name, file_name):
    with get_cursor() as cur:
        cur.execute(
            """INSERT INTO calendars (user_id, name, file_name)
               VALUES (%s, %s, %s)
               ON CONFLICT (user_id, name)
               DO UPDATE SET file_name = EXCLUDED.file_name, imported_at = NOW()
               RETURNING id""",
            (user_id, name, file_name),
        )
        return cur.fetchone()["id"]


def save_calendar_events(user_id, calendar_id, events, first_day, last_day):
    start = datetime.combine(first_day, time.min)
    end = datetime.combine(last_day + timedelta(days=1), time.min)
    uids = []
    with get_cursor() as cur:
        for e in events:
            cur.execute(
                """INSERT INTO events (user_id, calendar_id, title, description,
                                       start_time, end_time, source, external_uid)
                   VALUES (%s, %s, %s, %s, %s, %s, 'ics', %s)
                   ON CONFLICT (calendar_id, external_uid)
                   DO UPDATE SET title = EXCLUDED.title,
                                 description = EXCLUDED.description,
                                 start_time = EXCLUDED.start_time,
                                 end_time = EXCLUDED.end_time""",
                (user_id, calendar_id, e["title"], e["description"],
                 e["start_time"], e["end_time"], e["uid"]),
            )
            uids.append(e["uid"])
        cur.execute(
            """DELETE FROM events
               WHERE calendar_id = %s AND user_id = %s
                 AND start_time < %s AND end_time > %s
                 AND NOT (external_uid = ANY(%s))""",
            (calendar_id, user_id, end, start, uids),
        )


def get_calendars(user_id):
    """Календарі користувача з кількістю подій у кожному."""
    with get_cursor() as cur:
        cur.execute(
            """SELECT c.*, COUNT(e.id) AS events_count
               FROM calendars c LEFT JOIN events e ON e.calendar_id = c.id
               WHERE c.user_id = %s
               GROUP BY c.id
               ORDER BY c.name""",
            (user_id,),
        )
        return cur.fetchall()


def delete_calendar(user_id, calendar_id):
    """Видаляє календар разом з його подіями (ON DELETE CASCADE)."""
    with get_cursor() as cur:
        cur.execute("DELETE FROM calendars WHERE id = %s AND user_id = %s",
                    (calendar_id, user_id))


# events

def add_event(user_id, title, description, start_time, end_time):
    with get_cursor() as cur:
        cur.execute(
            """INSERT INTO events (user_id, title, description, start_time, end_time)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (user_id, title, description, start_time, end_time),
        )
        return cur.fetchone()["id"]


def get_events(user_id, range_start, range_end):
    """Події користувача, які перетинаються з проміжком часу."""
    with get_cursor() as cur:
        cur.execute(
            """SELECT e.*, c.name AS calendar_name
               FROM events e LEFT JOIN calendars c ON c.id = e.calendar_id
               WHERE e.user_id = %s AND e.start_time < %s AND e.end_time > %s
               ORDER BY e.start_time""",
            (user_id, range_end, range_start),
        )
        return cur.fetchall()


def get_event(user_id, event_id):
    """Одна подія за номером (або None)."""
    with get_cursor() as cur:
        cur.execute("SELECT * FROM events WHERE id = %s AND user_id = %s",
                    (event_id, user_id))
        return cur.fetchone()


def delete_event(user_id, event_id):
    with get_cursor() as cur:
        cur.execute("DELETE FROM events WHERE id = %s AND user_id = %s",
                    (event_id, user_id))


def update_event(user_id, event_id, title, description, start_time, end_time):
    with get_cursor() as cur:
        cur.execute(
            """UPDATE events
               SET title = %s, description = %s, start_time = %s, end_time = %s
               WHERE id = %s AND user_id = %s""",
            (title, description, start_time, end_time, event_id, user_id),
        )


# tasks

def add_task(user_id, title, description, due_date, priority, estimated_minutes,
             event_id=None):
    with get_cursor() as cur:
        cur.execute(
            """INSERT INTO tasks (user_id, title, description, due_date, priority,
                                  estimated_minutes, event_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (user_id, title, description, due_date, priority, estimated_minutes,
             event_id),
        )
        return cur.fetchone()["id"]


def get_open_tasks(user_id):
    """Усі невиконані завдання"""
    with get_cursor() as cur:
        cur.execute(TASKS_SELECT + " WHERE t.user_id = %s AND t.is_done = FALSE"
                                   " ORDER BY t.due_date", (user_id,))
        return cur.fetchall()


def get_tasks_due(user_id, first_day, last_day):
    """Усі завдання (і виконані, і ні) з дедлайном у проміжку днів."""
    with get_cursor() as cur:
        cur.execute(
            TASKS_SELECT + """ WHERE t.user_id = %s AND t.due_date BETWEEN %s AND %s
                               ORDER BY t.due_date""",
            (user_id, first_day, last_day),
        )
        return cur.fetchall()


def get_tasks_for_events(user_id, event_ids):
    """Завдання, прив'язані до будь-якої з цих подій."""
    if not event_ids:
        return []
    with get_cursor() as cur:
        cur.execute(
            TASKS_SELECT + """ WHERE t.user_id = %s AND t.event_id = ANY(%s)
                               ORDER BY t.due_date""",
            (user_id, list(event_ids)),
        )
        return cur.fetchall()


def get_done_tasks(user_id, first_day, last_day):
    """Завдання, виконані в проміжку днів (включно)"""
    start = datetime.combine(first_day, time.min)
    end = datetime.combine(last_day + timedelta(days=1), time.min)
    with get_cursor() as cur:
        cur.execute(
            TASKS_SELECT + """ WHERE t.user_id = %s AND t.is_done = TRUE
                                 AND t.completed_at >= %s AND t.completed_at < %s
                               ORDER BY t.completed_at""",
            (user_id, start, end),
        )
        return cur.fetchall()


def set_task_done(user_id, task_id, done=True):
    completed_at = datetime.now() if done else None
    with get_cursor() as cur:
        cur.execute(
            """UPDATE tasks SET is_done = %s, completed_at = %s
               WHERE id = %s AND user_id = %s""",
            (done, completed_at, task_id, user_id),
        )


def delete_task(user_id, task_id):
    with get_cursor() as cur:
        cur.execute("DELETE FROM tasks WHERE id = %s AND user_id = %s",
                    (task_id, user_id))


def get_task(user_id, task_id):
    """Одне завдання за номером (або None)."""
    with get_cursor() as cur:
        cur.execute(TASKS_SELECT + " WHERE t.id = %s AND t.user_id = %s",
                    (task_id, user_id))
        return cur.fetchone()


def update_task(user_id, task_id, title, description, due_date, priority,
                estimated_minutes, event_id):
    with get_cursor() as cur:
        cur.execute(
            """UPDATE tasks
               SET title = %s, description = %s, due_date = %s,
                   priority = %s, estimated_minutes = %s, event_id = %s
               WHERE id = %s AND user_id = %s""",
            (title, description, due_date, priority, estimated_minutes, event_id,
             task_id, user_id),
        )


if __name__ == "__main__":
    init_db()
    print("Таблиці створено.")
