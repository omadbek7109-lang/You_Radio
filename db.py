"""Qo'shiqlar kutubxonasi (SQLite)."""
import sqlite3
import time

from config import CFG

_con = sqlite3.connect(CFG.db_path, check_same_thread=False)
_con.row_factory = sqlite3.Row
_con.execute(
    """CREATE TABLE IF NOT EXISTS tracks(
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        artist TEXT DEFAULT '',
        path TEXT UNIQUE NOT NULL,
        lang TEXT,
        duration INTEGER DEFAULT 0,
        plays INTEGER DEFAULT 0,
        added_at INTEGER
    )"""
)
_con.commit()


def add(title, artist, path, lang=None, duration=0):
    """Yangi qo'shiq qo'shadi. Agar fayl allaqachon bo'lsa None qaytaradi."""
    try:
        cur = _con.execute(
            "INSERT INTO tracks(title, artist, path, lang, duration, added_at) VALUES(?,?,?,?,?,?)",
            (title, artist or "", path, lang, int(duration or 0), int(time.time())),
        )
        _con.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def get(track_id):
    return _con.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()


def exists_path(path):
    return _con.execute("SELECT 1 FROM tracks WHERE path=?", (path,)).fetchone() is not None


def delete(track_id):
    row = get(track_id)
    _con.execute("DELETE FROM tracks WHERE id=?", (track_id,))
    _con.commit()
    return row


def search(query, limit=10):
    q = f"%{query.lower()}%"
    return _con.execute(
        "SELECT * FROM tracks WHERE lower(title) LIKE ? OR lower(artist) LIKE ? ORDER BY plays DESC LIMIT ?",
        (q, q, limit),
    ).fetchall()


def page(offset=0, limit=20):
    return _con.execute("SELECT * FROM tracks ORDER BY id LIMIT ? OFFSET ?", (limit, offset)).fetchall()


def count(lang=None):
    if lang:
        return _con.execute("SELECT COUNT(*) FROM tracks WHERE lang=?", (lang,)).fetchone()[0]
    return _con.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]


def ids_for_mode(mode):
    if mode == "mix":
        rows = _con.execute("SELECT id FROM tracks").fetchall()
    else:
        rows = _con.execute("SELECT id FROM tracks WHERE lang=?", (mode,)).fetchall()
    return [r[0] for r in rows]


def inc_plays(track_id):
    _con.execute("UPDATE tracks SET plays = plays + 1 WHERE id=?", (track_id,))
    _con.commit()


def set_lang(track_id, lang):
    _con.execute("UPDATE tracks SET lang=? WHERE id=?", (lang, track_id))
    _con.commit()


def label(row):
    name = f"{row['artist']} — {row['title']}" if row["artist"] else row["title"]
    return name
