"""Accounts, sessions and permissions.

Two kinds of account sign in here: dashboard users (managers and staff, by email or username) and workers (by company
code + employee ID). Both need a password and both belong to exactly one company. The company always comes from the
signed-in account, never from the request, so a client cannot ask for another company's data.

Sessions: a short-lived access token plus a refresh token that is replaced on every use. Only SHA-256 hashes of the
tokens are stored, so a copy of the database does not let anyone sign in. Using an old refresh token again means it was
copied: the whole session is revoked.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Callable

import bcrypt
from fastapi import Depends, Header, HTTPException

ACCESS_SECONDS = 15 * 60
# client -> (seconds a refresh token lives unused, seconds a session lives at most)
REFRESH_LIFETIME = {"web": (30 * 60, 12 * 3600), "mobile": (7 * 86400, 30 * 86400)}
RESET_TOKEN_SECONDS = 15 * 60
MAX_PASSWORD_BYTES = 72  # bcrypt reads no further than this

STAFF_ROLES = ("project_manager", "hse", "site_engineer", "hr_manager")
ROLE_PERMISSIONS: dict[str, list[str]] = {
    "project_manager": ["view_stats", "view_alerts", "view_users", "view_reports", "manage_users",
                        "view_workers", "manage_workers", "manage_alerts", "manage_company"],
    "hse": ["view_stats", "view_alerts", "check_image", "view_reports", "view_workers", "manage_alerts"],
    "site_engineer": ["view_stats", "view_alerts", "check_image", "view_workers", "manage_alerts"],
    "hr_manager": ["view_stats", "view_users", "view_workers", "manage_workers"],
    "worker": ["view_own"],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT    NOT NULL UNIQUE,
    name          TEXT    NOT NULL,
    role          TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    created_at    TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    kind            TEXT    NOT NULL,              -- user | worker
    subject_id      INTEGER NOT NULL,
    client          TEXT    NOT NULL,              -- web | mobile
    access_hash     TEXT    NOT NULL UNIQUE,
    access_expires  INTEGER NOT NULL,
    refresh_hash    TEXT    NOT NULL UNIQUE,
    previous_hash   TEXT,                          -- the refresh token before the current one, to notice reuse
    refresh_expires INTEGER NOT NULL,
    ends_at         INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_subject ON auth_sessions(kind, subject_id);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_previous ON auth_sessions(previous_hash);
CREATE TABLE IF NOT EXISTS reset_tokens (
    token_hash TEXT    PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);
"""

USER_COLUMNS = {
    "company_id": "INTEGER",
    "username": "TEXT",
    "source": "TEXT NOT NULL DEFAULT 'app'",       # seed = from the server settings, demo, app = added in the dashboard
    "disabled": "INTEGER NOT NULL DEFAULT 0",
    "must_change_password": "INTEGER NOT NULL DEFAULT 0",
    "seed_hash": "TEXT",                           # the seed file's password, to notice when the file changes
}


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8")[:MAX_PASSWORD_BYTES], bcrypt.gensalt()).decode("ascii")


def check_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:MAX_PASSWORD_BYTES], password_hash.encode("ascii"))
    except ValueError:
        return False


_DUMMY_HASH = hash_password(secrets.token_hex(8))  # checked for unknown accounts, so they take as long as real ones


def check_new_password(password: str, *identifiers: str) -> None:
    if len(password) < 8:
        raise HTTPException(status_code=422, detail="The password must be at least 8 characters")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise HTTPException(status_code=422, detail="The password is too long")
    if not re.search(r"[^\W\d_]", password) or not re.search(r"\d", password):
        raise HTTPException(status_code=422, detail="The password needs at least one letter and one number")
    if password.strip().lower() in {i.strip().lower() for i in identifiers if i}:
        raise HTTPException(status_code=422, detail="The password must not be your ID, name or email")


WORDS = ("Crane", "Bridge", "Tower", "Steel", "Safety", "Anchor", "Girder", "Mason", "Copper", "Harbor", "Summit", "Beacon")


def readable_password() -> str:
    return f"{secrets.choice(WORDS)}-{secrets.choice(WORDS)}-{secrets.randbelow(900000) + 100000}"


def read_seed_users(path: Path) -> list[dict]:
    """The accounts from seed_users.json or the SAFESIGHT_SEED_USERS setting on the host.

    That setting is typed by hand in a web form, so small slips are forgiven: one account without the [ ], and text
    pasted after the list. Real mistakes stop the server with a message that says where; passwords are never printed."""
    text = path.read_text(encoding="utf-8-sig").strip()
    try:
        users, end = json.JSONDecoder().raw_decode(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"{path.name}: the accounts are not valid JSON (line {e.lineno}, column {e.colno}: {e.msg}). "
                         'Expected: [{"email": ..., "password": ..., "name": ..., "role": ...}]') from None
    if text[end:].strip():
        print(f"{path.name}: ignored {len(text) - end} characters after the accounts list")
    if isinstance(users, dict):
        users = [users]
    if not isinstance(users, list) or not all(isinstance(u, dict) for u in users):
        raise ValueError(f"{path.name}: the accounts must be a list of objects")
    for u in users:
        missing = [k for k in ("email", "password", "name", "role") if not u.get(k)]
        if missing:
            raise ValueError(f"{path.name}: account {u.get('email', '?')!r} is missing {', '.join(missing)}")
    return users


def add_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    for name, kind in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


class RateLimiter:
    """Counts recent attempts per key in memory (one server process, as this project runs)."""

    def __init__(self, limit: int, seconds: int):
        self.limit, self.seconds = limit, seconds
        self.hits: dict[str, deque] = {}
        self.lock = threading.Lock()

    def _recent(self, key: str) -> deque:
        hits = self.hits.get(key) or deque()
        while hits and hits[0] <= time.monotonic() - self.seconds:
            hits.popleft()
        return hits

    def check(self, key: str) -> None:
        with self.lock:
            hits = self._recent(key)
            if len(hits) >= self.limit:
                wait = int(hits[0] + self.seconds - time.monotonic()) + 1
                raise HTTPException(status_code=429, detail="Too many attempts. Try again later.",
                                    headers={"Retry-After": str(wait)})

    def hit(self, key: str) -> None:
        with self.lock:
            if len(self.hits) > 10000:
                self.hits = {k: h for k, h in self.hits.items() if self._recent(k)}
            hits = self._recent(key)
            hits.append(time.monotonic())
            self.hits[key] = hits

    def clear(self, key: str) -> None:
        with self.lock:
            self.hits.pop(key, None)


def user_payload(user: dict) -> dict:
    """What the client may know about the signed-in account. Never the password hash."""
    out = {"kind": user["kind"], "id": user["id"], "name": user["name"], "role": user["role"],
           "permissions": ROLE_PERMISSIONS.get(user["role"], []),
           "must_change_password": bool(user["must_change_password"]),
           "company": {"id": user["company_id"], "code": user["company_code"], "name": user["company_name"],
                       "is_demo": bool(user["company_demo"])}}
    out["employee_id" if user["kind"] == "worker" else "email"] = user["login"]
    return out


COMPANY_COLUMNS = "c.code AS company_code, c.name AS company_name, c.is_demo AS company_demo"
SUBJECT_SQL = {
    "user": f"SELECT s.*, s.email AS login, {COMPANY_COLUMNS} FROM users s JOIN companies c ON c.id = s.company_id",
    "worker": f"SELECT s.*, s.employee_id AS login, 'worker' AS role, {COMPANY_COLUMNS} "
              "FROM workers s JOIN companies c ON c.id = s.company_id",
}


class Auth:

    def __init__(self, connect: Callable[[], sqlite3.Connection], seed_file: Path | None, default_company: int):
        self.connect = connect
        self.account_limit = RateLimiter(5, 5 * 60)    # wrong passwords per account from one address
        self.spread_limit = RateLimiter(20, 5 * 60)    # wrong passwords per account from all addresses
        self.address_limit = RateLimiter(60, 5 * 60)   # wrong passwords per network address
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            add_columns(conn, "users", USER_COLUMNS)
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username) WHERE username IS NOT NULL")
            conn.execute("UPDATE users SET company_id = ? WHERE company_id IS NULL", (default_company,))
            # Tables of the first version kept usable tokens in plain text.
            conn.execute("DROP TABLE IF EXISTS sessions")
            conn.execute("DROP TABLE IF EXISTS password_resets")
            if seed_file is not None and seed_file.exists():
                self._sync_users(conn, seed_file, default_company)

    # ---------------- accounts from the server settings ----------------

    def _sync_users(self, conn: sqlite3.Connection, seed_file: Path, default_company: int) -> None:
        wanted = {}
        for u in read_seed_users(seed_file):
            if u["role"] not in STAFF_ROLES:
                raise ValueError(f"{seed_file.name}: unknown role {u['role']!r} for {u['email']}")
            wanted[u["email"].strip().lower()] = u
        companies = {r["code"]: r["id"] for r in conn.execute("SELECT id, code FROM companies")}
        existing = {r["email"]: r for r in conn.execute("SELECT * FROM users")}
        for email, u in wanted.items():
            company = companies[u["company"].upper()] if u.get("company") else default_company
            row = existing.get(email)
            if row is None:
                h = hash_password(u["password"])
                conn.execute("INSERT INTO users (email, name, role, password_hash, created_at, company_id, source, seed_hash) "
                             "VALUES (?, ?, ?, ?, ?, ?, 'seed', ?)",
                             (email, u["name"], u["role"], h, datetime.now().isoformat(timespec="seconds"), company, h))
                continue
            # A password the person changed in the app stays, until the password in the file itself changes.
            seed_changed = not check_password(u["password"], row["seed_hash"] or row["password_hash"])
            h = hash_password(u["password"]) if seed_changed else row["password_hash"]
            conn.execute("UPDATE users SET name = ?, role = ?, company_id = ?, source = 'seed', password_hash = ?, "
                         "seed_hash = ? WHERE id = ?",
                         (u["name"], u["role"], company, h, h if seed_changed else (row["seed_hash"] or h), row["id"]))
            if seed_changed or row["role"] != u["role"] or row["company_id"] != company:
                self.revoke_all(conn, "user", row["id"])
        for email, row in existing.items():
            if row["source"] == "seed" and email not in wanted:
                self.revoke_all(conn, "user", row["id"])
                conn.execute("DELETE FROM users WHERE id = ?", (row["id"],))

    # ---------------- signing in ----------------

    def login(self, name: str, password: str, address: str, client: str = "web", company: str | None = None) -> dict:
        """`company` is the one chosen in the app. It only has to match the account: what a session may see always
        comes from the account's own company. The website does not send it."""
        name = name.strip().lower()
        with self.connect() as conn:
            row = conn.execute(SUBJECT_SQL["user"] + " WHERE s.email = ? OR s.username = ?", (name, name)).fetchone()
        if row and company is not None and row["company_code"] != company.strip().upper():
            row = None  # the same answer and the same attempt limit as a wrong password
        return self._sign_in("user", row, password, f"user:{name}", address, client)

    def worker_login(self, company: str, employee_id: str, password: str, address: str, client: str = "mobile") -> dict:
        company, employee_id = company.strip().upper(), employee_id.strip().upper()
        with self.connect() as conn:
            row = conn.execute(SUBJECT_SQL["worker"] + " WHERE c.code = ? AND s.employee_id = ?",
                               (company, employee_id)).fetchone()
        return self._sign_in("worker", row, password, f"worker:{company}:{employee_id}", address, client)

    def _sign_in(self, kind: str, row, password: str, key: str, address: str, client: str) -> dict:
        self.account_limit.check(f"{key}@{address}")
        self.spread_limit.check(key)
        self.address_limit.check(address)
        # The same answer for an unknown account and a wrong password, so nobody can find out which IDs exist.
        if not check_password(password, row["password_hash"] if row else _DUMMY_HASH) or row is None:
            self.account_limit.hit(f"{key}@{address}")
            self.spread_limit.hit(key)
            self.address_limit.hit(address)
            raise HTTPException(status_code=401, detail="Wrong sign-in details")
        self.account_limit.clear(f"{key}@{address}")
        if row["disabled"]:
            raise HTTPException(status_code=403, detail="This account is turned off")
        now = int(time.time())
        idle, longest = REFRESH_LIFETIME[client]
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        with self.connect() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE refresh_expires < ?", (now,))
            conn.execute("INSERT INTO auth_sessions (kind, subject_id, client, access_hash, access_expires, refresh_hash, "
                         "refresh_expires, ends_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (kind, row["id"], client, digest(access), now + ACCESS_SECONDS, digest(refresh),
                          now + idle, now + longest))
        return {"token": access, "refresh_token": refresh, "expires_in": ACCESS_SECONDS,
                "user": user_payload(dict(row, kind=kind))}

    def refresh(self, token: str) -> dict:
        h, now = digest(token), int(time.time())
        access, new = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            s = conn.execute("SELECT * FROM auth_sessions WHERE refresh_hash = ? OR previous_hash = ?", (h, h)).fetchone()
            valid = s is not None and s["refresh_hash"] == h and s["refresh_expires"] > now
            if s is not None and not valid:
                conn.execute("DELETE FROM auth_sessions WHERE id = ?", (s["id"],))
            if valid:
                idle, _ = REFRESH_LIFETIME[s["client"]]
                conn.execute("UPDATE auth_sessions SET access_hash = ?, access_expires = ?, refresh_hash = ?, "
                             "previous_hash = ?, refresh_expires = ? WHERE id = ?",
                             (digest(access), min(now + ACCESS_SECONDS, s["ends_at"]), digest(new), h,
                              min(now + idle, s["ends_at"]), s["id"]))
        if not valid:
            raise HTTPException(status_code=401, detail="Session expired")
        return {"token": access, "refresh_token": new, "expires_in": ACCESS_SECONDS,
                "user": user_payload(self.user_for_token(access))}

    def logout(self, token: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE access_hash = ? OR refresh_hash = ?", (digest(token),) * 2)

    @staticmethod
    def revoke_all(conn: sqlite3.Connection, kind: str, subject_id: int) -> None:
        conn.execute("DELETE FROM auth_sessions WHERE kind = ? AND subject_id = ?", (kind, subject_id))

    def user_for_token(self, token: str) -> dict:
        with self.connect() as conn:
            s = conn.execute("SELECT * FROM auth_sessions WHERE access_hash = ? AND access_expires > ?",
                             (digest(token), int(time.time()))).fetchone()
            row = s and conn.execute(SUBJECT_SQL[s["kind"]] + " WHERE s.id = ? AND s.disabled = 0",
                                     (s["subject_id"],)).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Not signed in or session expired")
        return dict(row, kind=s["kind"], session_id=s["id"])

    def session_alive(self, session_id: int) -> bool:
        with self.connect() as conn:
            return conn.execute("SELECT 1 FROM auth_sessions WHERE id = ? AND refresh_expires > ?",
                                (session_id, int(time.time()))).fetchone() is not None

    # ---------------- passwords ----------------

    def create_reset_token(self, email: str) -> tuple[str, str] | None:
        """A one-time reset token and the account's name, or None for an unknown or turned-off account."""
        with self.connect() as conn:
            row = conn.execute("SELECT id, name FROM users WHERE email = ? AND disabled = 0", (email.strip().lower(),)).fetchone()
            if row is None:
                return None
            token = secrets.token_urlsafe(32)
            conn.execute("DELETE FROM reset_tokens WHERE user_id = ? OR expires_at < ?", (row["id"], int(time.time())))
            conn.execute("INSERT INTO reset_tokens (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                         (digest(token), row["id"], int(time.time()) + RESET_TOKEN_SECONDS))
        return token, row["name"]

    def reset_password(self, token: str, new_password: str) -> None:
        with self.connect() as conn:
            row = conn.execute("SELECT r.user_id, u.email, u.name FROM reset_tokens r JOIN users u ON u.id = r.user_id "
                               "WHERE r.token_hash = ? AND r.expires_at > ?", (digest(token), int(time.time()))).fetchone()
            if row is None:
                raise HTTPException(status_code=400, detail="Reset link is invalid or expired")
            check_new_password(new_password, row["email"], row["name"])
            conn.execute("UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
                         (hash_password(new_password), row["user_id"]))
            conn.execute("DELETE FROM reset_tokens WHERE user_id = ?", (row["user_id"],))
            self.revoke_all(conn, "user", row["user_id"])

    def change_password(self, user: dict, current: str, new: str) -> dict:
        key = f"change:{user['kind']}:{user['id']}"
        self.account_limit.check(key)
        if not check_password(current, user["password_hash"]):
            self.account_limit.hit(key)
            raise HTTPException(status_code=400, detail="The current password is wrong")
        if current == new:
            raise HTTPException(status_code=400, detail="Choose a different password")
        check_new_password(new, user["login"], user["name"])
        table = "workers" if user["kind"] == "worker" else "users"
        with self.connect() as conn:
            conn.execute(f"UPDATE {table} SET password_hash = ?, must_change_password = 0 WHERE id = ?",
                         (hash_password(new), user["id"]))
            conn.execute("DELETE FROM auth_sessions WHERE kind = ? AND subject_id = ? AND id != ?",
                         (user["kind"], user["id"], user["session_id"]))  # sign out every other device
        return user_payload(dict(user, must_change_password=0))

    def set_temporary_password(self, conn: sqlite3.Connection, kind: str, subject_id: int) -> str:
        password = readable_password()
        table = "workers" if kind == "worker" else "users"
        conn.execute(f"UPDATE {table} SET password_hash = ?, must_change_password = 1 WHERE id = ?",
                     (hash_password(password), subject_id))
        self.revoke_all(conn, kind, subject_id)
        return password

    # ---------------- request dependencies ----------------

    def current_user(self) -> Callable:
        """Anyone signed in, also with a temporary password that still has to be changed."""
        def dependency(authorization: str = Header(default="")) -> dict:
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() != "bearer" or not token:
                raise HTTPException(status_code=401, detail="Not signed in")
            return self.user_for_token(token)
        return dependency

    def require(self, *permissions: str) -> Callable:
        """Signed in, password already chosen, and the role has at least one of these permissions (any role if none)."""
        current = self.current_user()

        def dependency(user: dict = Depends(current)) -> dict:
            if user["must_change_password"]:
                raise HTTPException(status_code=403, detail="Choose your own password first")
            if permissions and not has_permission(user, *permissions):
                raise HTTPException(status_code=403, detail=f"Your role cannot {permissions[0]}")
            return user
        return dependency


def has_permission(user: dict, *permissions: str) -> bool:
    return any(p in ROLE_PERMISSIONS.get(user["role"], []) for p in permissions)
