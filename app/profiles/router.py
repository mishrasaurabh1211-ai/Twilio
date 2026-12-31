from __future__ import annotations

import os
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status

from app.profiles.models import (
    ConsentUpdateRequest,
    NotificationPreferences,
    ProfileCreateRequest,
    ProfileUpdateRequest,
    UserProfile,
)
from app.profiles.service import ConsentRequiredError, ProfileNotFoundError, ProfileService


def verify_profile_api_key(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> None:
    expected = os.getenv("PROFILE_API_KEY")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Profile service is disabled: PROFILE_API_KEY is not configured.",
        )
    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )


def _verify_owner(user_id: str, x_profile_owner: Optional[str]) -> None:
    """Private server-only ownership check.

    Never expose PROFILE_API_KEY to browser/mobile clients. The calling backend
    must authenticate the end user first and pass X-Profile-Owner.
    """
    if not x_profile_owner or not secrets.compare_digest(x_profile_owner, user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Caller is not authorized to access this profile.",
        )


def create_profiles_router(service: Optional[ProfileService] = None) -> APIRouter:
    profile_service = service or ProfileService()
    router = APIRouter(
        prefix="/api/profiles",
        tags=["profiles"],
        dependencies=[Depends(verify_profile_api_key)],
    )

    @router.post("", response_model=UserProfile, status_code=status.HTTP_201_CREATED)
    def create_profile(payload: ProfileCreateRequest) -> UserProfile:
        try:
            return profile_service.create_profile(payload)
        except ConsentRequiredError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    @router.get("/{user_id}", response_model=UserProfile)
    def get_profile(
        user_id: str,
        x_profile_owner: Optional[str] = Header(default=None, alias="X-Profile-Owner"),
    ) -> UserProfile:
        _verify_owner(user_id, x_profile_owner)
        try:
            return profile_service.get_profile(user_id)
        except ProfileNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ConsentRequiredError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    @router.put("/{user_id}", response_model=UserProfile)
    def update_profile(
        user_id: str,
        payload: ProfileUpdateRequest,
        x_profile_owner: Optional[str] = Header(default=None, alias="X-Profile-Owner"),
    ) -> UserProfile:
        _verify_owner(user_id, x_profile_owner)
        try:
            return profile_service.update_profile(user_id, payload)
        except ProfileNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ConsentRequiredError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    @router.patch("/{user_id}/preferences", response_model=UserProfile)
    def update_preferences(
        user_id: str,
        payload: NotificationPreferences,
        x_profile_owner: Optional[str] = Header(default=None, alias="X-Profile-Owner"),
    ) -> UserProfile:
        _verify_owner(user_id, x_profile_owner)
        try:
            return profile_service.update_preferences(user_id, payload)
        except ProfileNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ConsentRequiredError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    @router.post("/{user_id}/consent", response_model=UserProfile)
    def update_consent(
        user_id: str,
        payload: ConsentUpdateRequest,
        x_profile_owner: Optional[str] = Header(default=None, alias="X-Profile-Owner"),
    ) -> UserProfile:
        _verify_owner(user_id, x_profile_owner)
        try:
            return profile_service.update_consent(user_id, payload)
        except ProfileNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_profile(
        user_id: str,
        x_profile_owner: Optional[str] = Header(default=None, alias="X-Profile-Owner"),
    ) -> Response:
        _verify_owner(user_id, x_profile_owner)
        try:
            profile_service.delete_profile(user_id)
        except ProfileNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
