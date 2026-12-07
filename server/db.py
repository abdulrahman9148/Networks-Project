import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time

USERNAME_RE = re.compile(r"^[\w.\-]{1,32}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  username   TEXT PRIMARY KEY,
  salt       BLOB NOT NULL,
  pw_hash    BLOB NOT NULL,
  created_at REAL NOT NULL);

CREATE TABLE IF NOT EXISTS tokens(
  token      TEXT PRIMARY KEY,
  username   TEXT NOT NULL REFERENCES users(username),
  created_at REAL NOT NULL);

CREATE TABLE IF NOT EXISTS conversations(
  conv_id TEXT PRIMARY KEY,
  a       TEXT NOT NULL,
  b       TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_conv_a ON conversations(a);
CREATE INDEX IF NOT EXISTS idx_conv_b ON conversations(b);

CREATE TABLE IF NOT EXISTS messages(
  conv_id TEXT    NOT NULL,
  seq     INTEGER NOT NULL,
  msg_id  TEXT    NOT NULL UNIQUE,
  sender  TEXT    NOT NULL,
  body    TEXT    NOT NULL,
  enc     INTEGER NOT NULL DEFAULT 0,
  ts      REAL    NOT NULL,
  PRIMARY KEY(conv_id, seq));
"""


def dm_id(a: str, b: str) -> str:
    x, y = sorted((a, b))
    return f"dm:{x}:{y}"


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def _msg(r) -> dict:
    return {"conv": r[0], "seq": r[1], "id": r[2], "sender": r[3],
            "body": r[4], "enc": bool(r[5]), "ts": r[6]}


class Storage:
    def __init__(self, path: str = "chat.db"):
        self.path = path
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._lock = threading.RLock()
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL") 
        self._db.executescript(SCHEMA)

    def close(self):
        with self._lock:
            self._db.close()

    def register(self, username: str, password: str) -> bool:
        if not USERNAME_RE.match(username):
            raise ValueError("bad_username")
        if len(password) < 4:
            raise ValueError("weak_password")
        salt = os.urandom(16)
        pw_hash = _hash(password, salt)
        with self._lock:
            try:
                self._db.execute("INSERT INTO users VALUES(?,?,?,?)",
                                 (username, salt, pw_hash, time.time()))
            except sqlite3.IntegrityError:
                return False
        return True

    def ensure_user(self, username: str) -> None:
        if self.user_exists(username):
            return
        try:
            self.register(username, secrets.token_urlsafe(12))
        except ValueError:
            pass

    def login(self, username: str, password: str):
        with self._lock:
            row = self._db.execute("SELECT salt, pw_hash FROM users WHERE username=?",
                                   (username,)).fetchone()
        salt, expected = row if row else (b"\0" * 16, b"\0" * 32)  # same work either way
        ok = hmac.compare_digest(_hash(password, salt), expected) and row is not None
        if not ok:
            return None
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._db.execute("INSERT INTO tokens VALUES(?,?,?)", (token, username, time.time()))
        return token

    def user_for_token(self, token: str):
        with self._lock:
            r = self._db.execute("SELECT username FROM tokens WHERE token=?", (token,)).fetchone()
        return r[0] if r else None

    def user_exists(self, username: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM users WHERE username=?",
                                    (username,)).fetchone() is not None

    def all_users(self) -> list:
        with self._lock:
            return [r[0] for r in self._db.execute("SELECT username FROM users ORDER BY username")]

    # ------------------------------------------------------------------ messages
    def add_message(self, conv_id, a, b, msg_id, sender, body, enc, ts):
        """
        Store a message exactly once.
        Returns (message_dict, is_new). If msg_id was already stored (a client
        retry), returns the ORIGINAL record with is_new=False -> idempotent.
        """
        with self._lock:
            row = self._db.execute(
                "SELECT conv_id,seq,msg_id,sender,body,enc,ts FROM messages WHERE msg_id=?",
                (msg_id,)).fetchone()
            if row:
                return _msg(row), False
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._db.execute("INSERT OR IGNORE INTO conversations VALUES(?,?,?)",
                                 (conv_id, *sorted((a, b))))
                seq = self._db.execute(
                    "SELECT COALESCE(MAX(seq),0)+1 FROM messages WHERE conv_id=?",
                    (conv_id,)).fetchone()[0]
                self._db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",
                                 (conv_id, seq, msg_id, sender, body, int(enc), ts))
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
            return {"conv": conv_id, "seq": seq, "id": msg_id, "sender": sender,
                    "body": body, "enc": bool(enc), "ts": ts}, True

    def messages_after(self, conv_id: str, after_seq: int, limit: int = 200) -> list:
        with self._lock:
            rows = self._db.execute(
                "SELECT conv_id,seq,msg_id,sender,body,enc,ts FROM messages "
                "WHERE conv_id=? AND seq>? ORDER BY seq LIMIT ?",
                (conv_id, after_seq, limit)).fetchall()
        return [_msg(r) for r in rows]

    def conversations_for(self, username: str) -> list:
        with self._lock:
            rows = self._db.execute(
                "SELECT c.conv_id, c.a, c.b, COALESCE(MAX(m.seq),0) FROM conversations c "
                "LEFT JOIN messages m ON m.conv_id=c.conv_id "
                "WHERE c.a=? OR c.b=? GROUP BY c.conv_id", (username, username)).fetchall()
        return [(cid, b if a == username else a, last) for cid, a, b, last in rows]

    def is_member(self, conv_id: str, username: str) -> bool:
        parts = conv_id.split(":")
        return len(parts) == 3 and parts[0] == "dm" and username in parts[1:]
