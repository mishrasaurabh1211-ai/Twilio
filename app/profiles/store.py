from __future__ import annotations

import json
import os
import sqlite3
import threading
from pathlib import Path
from typing import List, Optional

from cryptography.fernet import Fernet, InvalidToken

from app.profiles.models import UserProfile


class ProfileStore:
    """SQLite-backed user profile store with Fernet encryption at rest."""

    def __init__(
        self,
        db_path: str = "data/profiles.db",
        encryption_key: Optional[str | bytes] = None,
    ) -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

        raw_key = encryption_key or os.getenv("PROFILE_ENCRYPTION_KEY")
        if raw_key is None:
            if db_path != ":memory:":
                raise ValueError(
                    "PROFILE_ENCRYPTION_KEY must be set for persistent SQLite profile storage."
                )
            raw_key = Fernet.generate_key()
        elif isinstance(raw_key, str):
            raw_key = raw_key.encode("utf-8")

        self._fernet = Fernet(raw_key)
        self._lock = threading.RLock()
        self._tx_depth = 0
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=10.0, isolation_level=None)
        self._init_schema()


    def transaction(self):
        from contextlib import contextmanager

        @contextmanager
        def _tx():
            with self._lock:
                if self._tx_depth == 0:
                    self._conn.execute("BEGIN IMMEDIATE")
                self._tx_depth += 1
                try:
                    yield
                except BaseException:
                    self._tx_depth -= 1
                    if self._tx_depth == 0 and self._conn.in_transaction:
                        self._conn.execute("ROLLBACK")
                    raise
                else:
                    self._tx_depth -= 1
                    if self._tx_depth == 0 and self._conn.in_transaction:
                        self._conn.execute("COMMIT")

        return _tx()

    def _init_schema(self) -> None:
        with self.transaction():
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_profiles (
                    user_id TEXT PRIMARY KEY,
                    payload_encrypted BLOB NOT NULL,
                    consent_status TEXT NOT NULL,
                    sms_enabled INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def _encrypt(self, profile: UserProfile) -> bytes:
        plaintext = profile.model_dump_json().encode("utf-8")
        return self._fernet.encrypt(plaintext)

    def _decrypt(self, token: bytes) -> UserProfile:
        try:
            plaintext = self._fernet.decrypt(token).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Unable to decrypt profile payload (invalid key or corrupted data).") from exc
        return UserProfile.model_validate(json.loads(plaintext))

    def save(self, profile: UserProfile) -> UserProfile:
        encrypted = self._encrypt(profile)
        with self.transaction():
            self._conn.execute(
                """
                INSERT INTO user_profiles (user_id, payload_encrypted, consent_status, sms_enabled, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    payload_encrypted = excluded.payload_encrypted,
                    consent_status = excluded.consent_status,
                    sms_enabled = excluded.sms_enabled,
                    updated_at = excluded.updated_at
                """,
                (
                    profile.user_id,
                    encrypted,
                    profile.consent.status.value,
                    int(profile.preferences.sms_enabled),
                    profile.updated_at.isoformat(),
                ),
            )
        return profile

    def get(self, user_id: str) -> Optional[UserProfile]:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_encrypted FROM user_profiles WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return self._decrypt(row[0])

    def delete(self, user_id: str) -> bool:
        with self.transaction():
            cursor = self._conn.execute(
                "DELETE FROM user_profiles WHERE user_id = ?",
                (user_id,),
            )
        return cursor.rowcount > 0

    def list_consented(self, sms_only: bool = False) -> List[UserProfile]:
        """Return profiles with granted consent (optionally filtered to SMS opt-in) for Feature B matching."""
        with self._lock:
            if sms_only:
                rows = self._conn.execute(
                    "SELECT payload_encrypted FROM user_profiles WHERE consent_status = 'granted' AND sms_enabled = 1"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT payload_encrypted FROM user_profiles WHERE consent_status = 'granted'"
                ).fetchall()
        return [self._decrypt(row[0]) for row in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
