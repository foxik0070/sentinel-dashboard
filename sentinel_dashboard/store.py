"""The only thing on disk: the displays, the open pairing codes and the Sentinels handed to this service. Keys and tokens
of displays are kept as SHA-256 only; the key and secret of a linked Sentinel have to be used, so they are kept as they are,
in a file only the service reads."""
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import sqlite3
import time
from collections import Counter

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"        # without 0 O 1 I L
CODE_S = 600
COLLECT_S = 60                   # an approved code lives at least this long: the screen still has to ask for its key
MAX_DISPLAYS, MAX_CODES, MAX_CODES_PER_ADDRESS = 20, 50, 2
MAX_LINKED = 10
MODES, LANGS, LAYOUTS = ("full", "public"), ("cs", "en"), ("auto", "landscape", "portrait")


ADDED = "added"                  # what poll() says when the asking display got one more Sentinel
CONSOLE = "console"              # the "address" of a code asked for on this machine; no network address reads so


def network(address):
    """Who counts as one asker: an IPv4 address, or an IPv6 /64, which a single machine has all to itself."""
    try:
        ip = ipaddress.ip_address(address.partition("%")[0])
    except ValueError:
        return address
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)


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
                code TEXT PRIMARY KEY, poll TEXT, address TEXT, expires REAL, display TEXT, browser TEXT, secret TEXT, adds TEXT);
            CREATE TABLE IF NOT EXISTS sentinels (
                id TEXT PRIMARY KEY, name TEXT, url TEXT, ca_bundle TEXT, key TEXT, secret TEXT, created REAL, fingerprint TEXT);
            CREATE TABLE IF NOT EXISTS remote (sentinel TEXT PRIMARY KEY, settings TEXT);
            CREATE TABLE IF NOT EXISTS retired (id TEXT PRIMARY KEY);
            DROP TABLE IF EXISTS setup;
        """)
        for table, column in (("displays", "approved_by"), ("codes", "browser"), ("codes", "secret"), ("codes", "adds"),
                              ("sentinels", "fingerprint")):                                   # made by an earlier copy
            if column not in [r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")]:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")

    def close(self):
        self.db.close()

    # ── pairing ────────────────────────────────────────────────────────────
    def open_code(self, address, now=None, browser="", secret="", adds=""):
        """A new display asks. Returns (code, poll token); only the holder of the token gets the key. `secret` is what the
        QR code carries to the application; `adds` is the paired display that asks for one more Sentinel.

        Asking is never refused: anybody in the network can ask, so a full table drops the oldest code of the network that
        holds the most of them, and the screen that had it gets a new one."""
        now = now or time.time()
        self.db.execute("DELETE FROM codes WHERE expires <= ?", (now,))
        if adds:                                    # asked with a cookie: one a display, never pushed out by the others
            self.db.execute("DELETE FROM codes WHERE adds = ?", (adds,))
        else:
            open_ones = [(r["code"], network(r["address"])) for r in self.db.execute(
                "SELECT code, address FROM codes WHERE display IS NULL AND COALESCE(adds, '') = '' ORDER BY expires, rowid")]
            # a screen that was reloaded a few times replaces its own oldest code
            mine = [c for c, net in open_ones if net == network(address)]
            gone = mine[:max(0, len(mine) - MAX_CODES_PER_ADDRESS + 1)]
            left = [(c, net) for c, net in open_ones if c not in gone]
            while len(left) >= MAX_CODES:
                held = Counter(net for _, net in left)
                oldest = next(c for c, net in left if held[net] == max(held.values()))
                gone.append(oldest)
                left = [(c, net) for c, net in left if c != oldest]
            self.db.executemany("DELETE FROM codes WHERE code = ?", [(c,) for c in gone])
        code = "".join(secrets.choice(ALPHABET) for _ in range(8))
        poll = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO codes (code, poll, address, expires, browser, secret, adds) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (code, _hash(poll), address, now + CODE_S, browser[:120], secret and _hash(secret), adds))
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
            self.db.execute("UPDATE codes SET display = ?, expires = MAX(expires, ?) WHERE code = ?", (display, now + COLLECT_S, code))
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
            row = self.db.execute("SELECT code, display, adds FROM codes WHERE poll = ? AND expires > ?", (_hash(token), now)).fetchone()
            key = None if not row else ""
            if row and row["display"] and row["adds"]:          # one more Sentinel for a display that has its key
                self.db.execute("DELETE FROM codes WHERE code = ?", (row["code"],))
                key = ADDED
            elif row and row["display"]:
                secret = secrets.token_urlsafe(32)
                changed = self.db.execute("UPDATE displays SET hash = ? WHERE id = ?", (_hash(secret), row["display"])).rowcount
                self.db.execute("DELETE FROM codes WHERE code = ?", (row["code"],))
                key = f"dev_{row['display']}_{secret}" if changed else None
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return key

    # ── Sentinels handed to this service ───────────────────────────────────
    def claimable(self, *, code=None, secret=None, now=None):
        """The open code a claim proves to know, or None."""
        now = now or time.time()
        if secret:
            where, value = "secret", _hash(secret)
        else:
            where, value = "code", str(code or "").upper().replace("-", "").replace(" ", "")
        row = self.db.execute(f"SELECT code, adds, address FROM codes WHERE {where} = ? AND expires > ? AND display IS NULL",
                              (value, now)).fetchone()
        return row and dict(row)

    def open_codes(self, now=None):
        """[(code, adds, address)] that wait."""
        return [(r["code"], r["adds"] or "", r["address"]) for r in self.db.execute(
            "SELECT code, adds, address FROM codes WHERE expires > ? AND display IS NULL", (now or time.time(),))]

    def added(self, code, display, sid, now=None):
        """The Sentinel `sid` now belongs to the display that asked for one more; the code is used."""
        row = self.db.execute("SELECT sentinels FROM displays WHERE id = ?", (display,)).fetchone()
        if not row:
            return False
        ids = [i for i in row["sentinels"].split(",") if i]
        self.db.execute("UPDATE displays SET sentinels = ? WHERE id = ?", (",".join(ids if sid in ids else [*ids, sid]), display))
        self.db.execute("UPDATE codes SET display = ?, expires = MAX(expires, ?) WHERE code = ?",
                        (display, (now or time.time()) + COLLECT_S, code))
        return True

    def console_code(self, now=None):
        """A one-time code for the first Sentinel, asked for on this machine; the one before it ends."""
        self.db.execute("DELETE FROM codes WHERE address = ?", (CONSOLE,))
        return self.open_code(CONSOLE, now)[0]

    def drop_codes(self):
        self.db.execute("DELETE FROM codes")

    def drop_other_codes(self, code):
        """After the first Sentinel the other screens get a new code of the usual kind."""
        self.db.execute("DELETE FROM codes WHERE code != ?", (code,))

    def linked(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM sentinels ORDER BY created, id")]

    def link(self, sid, name, url, ca_bundle, key, secret, fingerprint="", now=None):
        """Stores a Sentinel (again: the same id gets the new key)."""
        self.db.execute("INSERT OR REPLACE INTO sentinels (id, name, url, ca_bundle, key, secret, created, fingerprint) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (sid, name, url, ca_bundle, key, secret, now or time.time(), fingerprint))

    def forget(self, sid):
        """Removes a handed Sentinel, also from the displays. Its id is never given again: what still names it (a
        display, a public one too) must not start to show the data of the next one."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            found = self.db.execute("DELETE FROM sentinels WHERE id = ?", (sid,)).rowcount == 1
            if found:
                self.db.execute("DELETE FROM remote WHERE sentinel = ?", (sid,))
                self.db.execute("INSERT OR IGNORE INTO retired (id) VALUES (?)", (sid,))
                for row in self.db.execute("SELECT id, sentinels FROM displays").fetchall():
                    ids = row["sentinels"].split(",")
                    if sid in ids:
                        self.db.execute("UPDATE displays SET sentinels = ? WHERE id = ?",
                                        (",".join(i for i in ids if i != sid), row["id"]))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return found

    def used_ids(self):
        """Ids a new Sentinel must not get: forgotten ones, and (from before they were remembered) those a display names."""
        used = {r["id"] for r in self.db.execute("SELECT id FROM retired")}
        for row in self.db.execute("SELECT sentinels FROM displays"):
            used.update(row["sentinels"].split(","))
        return used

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

    def edit(self, display, **changes):
        """Changes settings of a paired display; what is not given stays."""
        if not changes or set(changes) - {"name", "lang", "night", "sound", "weak", "layout", "sentinels"}:
            raise StoreError("nothing to change")
        if changes.get("lang") not in (None, *LANGS) or changes.get("layout") not in (None, *LAYOUTS) \
                or "night" in changes and parse_night(changes["night"]) is None:
            raise StoreError("wrong language, layout or night hours")
        if "name" in changes:
            changes["name"] = changes["name"][:60]
        if "sentinels" in changes:
            if not changes["sentinels"]:
                raise StoreError("at least one Sentinel")
            changes["sentinels"] = ",".join(changes["sentinels"])
        columns = ", ".join(f"{k} = ?" for k in changes)        # the names are checked above
        return self.db.execute(f"UPDATE displays SET {columns} WHERE id = ?",
                               (*(int(v) if isinstance(v, bool) else v for v in changes.values()), display)).rowcount == 1

    def revoke(self, display):
        return self.db.execute("DELETE FROM displays WHERE id = ?", (display,)).rowcount == 1

    def languages(self, known=None):
        return {self.remote(self.first(r["sentinels"], known)).get("lang") or r["lang"]
                for r in self.db.execute("SELECT lang, sentinels FROM displays")}

    # ── settings made in a Sentinel ────────────────────────────────────────
    # They are kept on disk so that a public display does not come back full after a restart.
    def first(self, sentinels, known=None):
        """The Sentinel that controls a display: of those it has, the one that added it first."""
        ids = sentinels.split(",")
        return next((i for i in ids if known is None or i in known), ids[0])

    def controls(self, sid, known):
        """Whether the settings of this Sentinel count for any display."""
        rows = self.db.execute("SELECT sentinels FROM displays").fetchall()
        return not rows or any(self.first(r["sentinels"], known) == sid for r in rows)

    def remote(self, sid):
        row = self.db.execute("SELECT settings FROM remote WHERE sentinel = ?", (sid,)).fetchone()
        return json.loads(row["settings"]) if row else {}

    def keep_remote(self, sid, settings):
        if settings != self.remote(sid):
            self.db.execute("INSERT OR REPLACE INTO remote (sentinel, settings) VALUES (?, ?)", (sid, json.dumps(settings)))


def parse_night(text):
    """"22-6" -> (22, 6); "off" -> (); anything else None."""
    if text == "off":
        return ()
    try:
        start, end = (int(x) for x in text.split("-"))
    except ValueError:
        return None
    return (start, end) if 0 <= start <= 23 and 0 <= end <= 23 and start != end else None
