"""The only thing on disk: the displays and the open pairing codes. Keys and tokens are kept as SHA-256 only."""
import hashlib
import hmac
import os
import secrets
import sqlite3
import time

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"        # without 0 O 1 I L
CODE_S = 600
MAX_DISPLAYS, MAX_CODES, MAX_CODES_PER_ADDRESS = 20, 5, 2
MODES, LANGS, LAYOUTS = ("full", "public"), ("cs", "en"), ("auto", "landscape", "portrait")


class StoreError(Exception):
    pass


def _hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path) or ".", mode=0o700, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=5, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        os.chmod(path, 0o600)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS displays (
                id TEXT PRIMARY KEY, name TEXT, hash TEXT, mode TEXT, lang TEXT, sentinels TEXT, layout TEXT,
                night TEXT, sound INTEGER, weak INTEGER, created REAL,
                last_seen REAL, address TEXT, version TEXT, two_at REAL, approved_by TEXT);
            CREATE TABLE IF NOT EXISTS codes (
                code TEXT PRIMARY KEY, poll TEXT, address TEXT, expires REAL, display TEXT, browser TEXT);
        """)
        for table, column in (("displays", "approved_by"), ("codes", "browser")):       # made by an earlier copy
            if column not in [r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")]:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")

    def close(self):
        self.db.close()

    # ── pairing ────────────────────────────────────────────────────────────
    def open_code(self, address, now=None, browser=""):
        """A new display asks. Returns (code, poll token); only the holder of the token gets the key."""
        now = now or time.time()
        self.db.execute("DELETE FROM codes WHERE expires <= ?", (now,))
        # a screen that was reloaded a few times replaces its own oldest code and is not locked out
        self.db.execute("DELETE FROM codes WHERE code IN (SELECT code FROM codes WHERE address = ? AND display IS NULL "
                        "ORDER BY expires DESC LIMIT -1 OFFSET ?)", (address, MAX_CODES_PER_ADDRESS - 1))
        if self.db.execute("SELECT COUNT(*) FROM codes").fetchone()[0] >= MAX_CODES:
            raise StoreError("too many open codes")
        code = "".join(secrets.choice(ALPHABET) for _ in range(8))
        poll = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO codes (code, poll, address, expires, browser) VALUES (?, ?, ?, ?, ?)",
                        (code, _hash(poll), address, now + CODE_S, browser[:120]))
        return code, poll

    def waiting(self, code, now=None):
        """Who asks with this code (address, browser, seconds ago), or None when it cannot be approved."""
        now = now or time.time()
        row = self.db.execute("SELECT * FROM codes WHERE code = ? AND expires > ? AND display IS NULL", (code, now)).fetchone()
        return row and {"address": row["address"], "browser": row["browser"] or "", "age_s": int(now - row["expires"] + CODE_S)}

    def approve(self, code, *, name, mode, sentinels, lang="cs", layout="auto", night="22-6", sound=False, weak=False, approved_by="", now=None):
        """The single way a display gets paired: from the command line, or after a signed approval of a Sentinel."""
        now = now or time.time()
        code = code.upper().replace("-", "").strip()
        if mode not in MODES:
            raise StoreError("the mode must be full or public")
        if lang not in LANGS or layout not in LAYOUTS or parse_night(night) is None:
            raise StoreError("wrong language, layout or night hours")
        if not sentinels:
            raise StoreError("at least one Sentinel")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT * FROM codes WHERE code = ? AND expires > ? AND display IS NULL", (code, now)).fetchone()
            if not row:
                raise StoreError("unknown, used or expired code")
            if self.db.execute("SELECT COUNT(*) FROM displays").fetchone()[0] >= MAX_DISPLAYS:
                raise StoreError(f"there are already {MAX_DISPLAYS} displays")
            display = secrets.token_hex(4)
            self.db.execute("INSERT INTO displays (id, name, mode, lang, sentinels, layout, night, sound, weak, created, approved_by) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (display, name[:60], mode, lang, ",".join(sentinels), layout, night, int(sound), int(weak), now, approved_by[:90]))
            self.db.execute("UPDATE codes SET display = ? WHERE code = ?", (display, code))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return display

    def poll(self, token, now=None):
        """None = the code is gone, "" = still waiting, else the key of the new display (given once)."""
        now = now or time.time()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute("SELECT code, display FROM codes WHERE poll = ? AND expires > ?", (_hash(token), now)).fetchone()
            key = None if not row else ""
            if row and row["display"]:
                secret = secrets.token_urlsafe(32)
                changed = self.db.execute("UPDATE displays SET hash = ? WHERE id = ?", (_hash(secret), row["display"])).rowcount
                self.db.execute("DELETE FROM codes WHERE code = ?", (row["code"],))
                key = f"dev_{row['display']}_{secret}" if changed else None
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return key

    # ── displays ───────────────────────────────────────────────────────────
    def check(self, key):
        """The display of a key, or None."""
        parts = (key or "").split("_", 2)
        if len(parts) != 3 or parts[0] != "dev":
            return None
        row = self.db.execute("SELECT * FROM displays WHERE id = ?", (parts[1],)).fetchone()
        if not row or not row["hash"] or not hmac.compare_digest(row["hash"], _hash(parts[2])):
            return None
        return dict(row)

    def seen(self, display, address, version, now=None):
        now = now or time.time()
        two = display["two_at"]
        # the same key from two addresses at once: somebody copied the cookie, or so it looks
        if display["address"] and display["address"] != address and now - (display["last_seen"] or 0) < 30:
            two = now
        if now - (display["last_seen"] or 0) >= 60 or address != display["address"] or two != display["two_at"]:
            self.db.execute("UPDATE displays SET last_seen = ?, address = ?, version = ?, two_at = ? WHERE id = ?",
                            (now, address, version[:20], two, display["id"]))

    def displays(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM displays ORDER BY created")]

    def revoke(self, display):
        return self.db.execute("DELETE FROM displays WHERE id = ?", (display,)).rowcount == 1

    def languages(self):
        return {r[0] for r in self.db.execute("SELECT DISTINCT lang FROM displays")}


def parse_night(text):
    """"22-6" -> (22, 6); "off" -> (); anything else None."""
    if text == "off":
        return ()
    try:
        start, end = (int(x) for x in text.split("-"))
    except ValueError:
        return None
    return (start, end) if 0 <= start <= 23 and 0 <= end <= 23 and start != end else None
