"""Auth plug-in points. Routers get the caller ONLY via `current_owner`."""

from functools import lru_cache
from itertools import count
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.domain.auth import AuthenticatedOwner, AuthenticationFailed, Authenticator
from app.domain.collab_request_service import Clock, CollabRequestService, utc_now
from app.domain.repositories import (
    BusinessAccess,
    BusinessAccessReader,
    BusinessOwnership,
    CollabRequestRepository,
)
from app.infra.auth.not_configured import NotConfiguredAuthenticator
from app.infra.auth.supabase_authenticator import SupabaseAuthenticator
from app.infra.auth.supabase_jwt import JwksKeyProvider, SupabaseJwtVerifier
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.not_configured_ownership import (
    NotConfiguredBusinessAccess,
    NotConfiguredBusinessOwnership,
)


def extract_credentials(request: Request) -> str | None:
    """The single place that knows where credentials come from.

    A cookie-based variant (e.g. request.cookies.get("session")) would only change this function.
    """
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    token = token.strip()
    return token if scheme.lower() == "bearer" and token else None


@lru_cache
def _supabase_authenticator(jwks_url: str, issuer: str, audience: str) -> Authenticator:
    # Cached so the JwksKeyProvider (and its key cache) lives once per process.
    verifier = SupabaseJwtVerifier(issuer, audience, JwksKeyProvider(jwks_url))
    return SupabaseAuthenticator(verifier)


def get_authenticator() -> Authenticator:
    jwks_url, issuer = settings.supabase_jwks_url, settings.supabase_issuer
    if jwks_url and issuer:
        return _supabase_authenticator(jwks_url, issuer, settings.SUPABASE_JWT_AUDIENCE)
    return NotConfiguredAuthenticator()


def current_owner(
    credentials: Annotated[str | None, Depends(extract_credentials)],
    authenticator: Annotated[Authenticator, Depends(get_authenticator)],
) -> AuthenticatedOwner:
    try:
        return authenticator.authenticate(credentials)
    except AuthenticationFailed:
        raise AppError(ErrorCode.AUTH_REQUIRED, "Authentication required.") from None


current_user = current_owner  # same guard: ES256, aud/role "authenticated", non-anonymous -> else 401

CONSENT_KEY = "consents"  # assumption: TRD 4.6, finalize with M7-03 seed
AI_CONSENT_ITEM = "ai_external_transfer"  # assumption: TRD 4.6, finalize with M7-03 seed


def get_business_access_reader() -> BusinessAccessReader:
    return NotConfiguredBusinessAccess()  # default-deny until a database adapter exists


def verified_business(
    business_id: int,
    user: Annotated[AuthenticatedOwner, Depends(current_user)],
    reader: Annotated[BusinessAccessReader, Depends(get_business_access_reader)],
) -> BusinessAccess:
    """PRD D-73 order: token -> exists (404) -> owner (403) -> verified (403)."""
    access = reader.get_business_access(business_id)
    if access is None:
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    if access.owner_id != user.owner_id:
        raise AppError(ErrorCode.AUTH_FORBIDDEN, "Not the owner of this business.")
    if access.verification_status != "verified":
        raise AppError(ErrorCode.BUSINESS_NOT_VERIFIED, "Business is not verified.")
    return access


def ai_consent(user: Annotated[AuthenticatedOwner, Depends(current_user)]) -> AuthenticatedOwner:
    consents = user.app_metadata.get(CONSENT_KEY)
    if not isinstance(consents, dict) or consents.get(AI_CONSENT_ITEM) is not True:
        raise AppError(ErrorCode.CONSENT_REQUIRED, "AI external transfer consent required.")
    return user


@lru_cache
def get_collab_repository() -> CollabRequestRepository:
    # ponytail: process-wide in-memory store; replaced by a database repository later
    return InMemoryCollabRequestRepository()


def get_business_ownership() -> BusinessOwnership:
    return NotConfiguredBusinessOwnership()  # denies every write until a database adapter exists


def get_clock() -> Clock:
    return utc_now


_next_id = count(1).__next__  # ids must stay unique although the service is built per request


def get_collab_service(
    repo: Annotated[CollabRequestRepository, Depends(get_collab_repository)],
    ownership: Annotated[BusinessOwnership, Depends(get_business_ownership)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> CollabRequestService:
    return CollabRequestService(repo, ownership, clock, next_id=_next_id)
