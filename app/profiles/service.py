from __future__ import annotations

import uuid
from typing import Optional

from app.profiles.models import (
    ConsentRecord,
    ConsentStatus,
    ConsentUpdateRequest,
    NotificationPreferences,
    ProfileCreateRequest,
    ProfileUpdateRequest,
    UserProfile,
    utc_now,
)
from app.profiles.store import ProfileStore


class ConsentRequiredError(PermissionError):
    """Raised when persistent profile creation or update is attempted without active consent."""


class ProfileNotFoundError(KeyError):
    """Raised when a profile does not exist."""


class ProfileService:
    def __init__(self, store: Optional[ProfileStore] = None) -> None:
        self.store = store or ProfileStore()

    def create_profile(self, req: ProfileCreateRequest) -> UserProfile:
        if not req.consent_given:
            raise ConsentRequiredError("Explicit user consent is required before storing a persistent profile.")
        now = utc_now()
        profile = UserProfile(
            user_id=f"usr_{uuid.uuid4().hex[:12]}",
            attributes=req.attributes,
            areas_of_interest=req.areas_of_interest,
            preferences=req.preferences,
            consent=ConsentRecord(status=ConsentStatus.GRANTED, timestamp=now),
            created_at=now,
            updated_at=now,
        )
        return self.store.save(profile)

    def _get_raw(self, user_id: str) -> UserProfile:
        profile = self.store.get(user_id)
        if profile is None:
            raise ProfileNotFoundError(f"Profile '{user_id}' not found.")
        return profile

    def get_profile(self, user_id: str) -> UserProfile:
        with self.store.transaction():
            profile = self._get_raw(user_id)
            if profile.consent.status != ConsentStatus.GRANTED:
                raise ConsentRequiredError("Profile data is unavailable after consent withdrawal.")
            return profile

    def update_profile(self, user_id: str, req: ProfileUpdateRequest) -> UserProfile:
        with self.store.transaction():
            profile = self.get_profile(user_id)
            if profile.consent.status != ConsentStatus.GRANTED:
                raise ConsentRequiredError("Cannot update profile attributes after consent withdrawal.")
            merged = dict(profile.attributes)
            merged.update(req.attributes)
            profile.attributes = merged
            if req.areas_of_interest is not None:
                profile.areas_of_interest = req.areas_of_interest
            profile.updated_at = utc_now()
            return self.store.save(profile)

    def update_preferences(self, user_id: str, prefs: NotificationPreferences) -> UserProfile:
        with self.store.transaction():
            profile = self.get_profile(user_id)
            if prefs.sms_enabled and profile.consent.status != ConsentStatus.GRANTED:
                raise ConsentRequiredError("Cannot enable SMS notifications without active consent.")
            profile.preferences = prefs
            profile.updated_at = utc_now()
            return self.store.save(profile)

    def update_consent(self, user_id: str, req: ConsentUpdateRequest) -> UserProfile:
        with self.store.transaction():
            profile = self._get_raw(user_id)
            now = utc_now()
            if req.consent_given:
                profile.consent = ConsentRecord(status=ConsentStatus.GRANTED, timestamp=now, purpose=req.purpose)
            else:
                profile.consent = ConsentRecord(status=ConsentStatus.WITHDRAWN, timestamp=now, purpose=req.purpose)
                # Automatically disable proactive SMS on consent withdrawal
                profile.preferences.sms_enabled = False
                profile.preferences.scheme_updates = False
                profile.preferences.deadline_reminders = False
                profile.attributes = {}
                profile.areas_of_interest = []
            profile.updated_at = now
            return self.store.save(profile)

    def delete_profile(self, user_id: str) -> None:
        with self.store.transaction():
            if not self.store.delete(user_id):
                raise ProfileNotFoundError(f"Profile '{user_id}' not found.")
