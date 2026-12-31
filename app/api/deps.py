"""Auth plug-in points. Routers get the caller ONLY via `current_owner`."""

import time
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request
from pydantic import SecretStr

from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.domain.admin_verification import AdminVerificationRepository
from app.domain.ai import AIProvider
from app.domain.ai_gateway import AIGateway, DailyCallLimiter
from app.domain.auth import AuthenticatedOwner, AuthenticationFailed, Authenticator
from app.domain.business_registration import BusinessRegistrationRepository
from app.domain.collab_request import CollabRequest
from app.domain.collab_request_service import Clock, CollabRequestService, utc_now
from app.domain.consents import ConsentRepository, consent_accepted
from app.domain.repositories import (
    VERIFIED,
    BusinessAccess,
    BusinessAccessReader,
    BusinessOwnership,
    CandidateReader,
    CollabContentRepository,
    CollabProjectRepository,
    CollabRequestRepository,
    RecommendationSnapshotRepository,
)
from app.infra.anthropic_ai import AnthropicAIProvider
from app.infra.auth.not_configured import NotConfiguredAuthenticator
from app.infra.auth.supabase_authenticator import SupabaseAuthenticator
from app.infra.auth.supabase_jwt import JwksKeyProvider, SupabaseJwtVerifier
from app.infra.fake_ai import FakeAIProvider
from app.infra.memory.admin_verification_repository import InMemoryAdminVerificationRepository
from app.infra.memory.business_registration_repository import InMemoryBusinessRegistrationRepository
from app.infra.memory.candidate_reader import InMemoryCandidateReader
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.memory.consent_repository import InMemoryConsentRepository
from app.infra.memory.content_repository import InMemoryCollabContentRepository
from app.infra.memory.content_store import InMemoryContentStore
from app.infra.memory.demo_world import DemoWorld, parse_demo_owners
from app.infra.memory.project_repository import InMemoryCollabProjectRepository
from app.infra.memory.recommendation_snapshot_repository import (
    InMemoryRecommendationSnapshotRepository,
)
from app.infra.memory.recommendation_store import InMemoryRecommendationStore
from app.infra.supabase.admin_verification_repository import SupabaseAdminVerificationRepository
from app.infra.supabase.ai_usage_limiter import SupabaseDailyCallLimiter
from app.infra.supabase.business_ownership import SupabaseBusinessOwnership
from app.infra.supabase.business_registration_repository import (
    SupabaseBusinessRegistrationRepository,
)
from app.infra.supabase.candidate_reader import SupabaseCandidateReader
from app.infra.supabase.collab_request_repository import SupabaseCollabRequestRepository
from app.infra.supabase.consent_repository import SupabaseConsentRepository
from app.infra.supabase.content_repository import SupabaseCollabContentRepository
from app.infra.supabase.project_repository import SupabaseCollabProjectRepository
from app.infra.supabase.recommendation_snapshot_repository import (
    SupabaseRecommendationSnapshotRepository,
)
from app.infra.supabase_rest import SupabaseRestClient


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


def _supabase() -> bool:
    return settings.REPO_BACKEND == "supabase"


@lru_cache
def _client_for(url: str, service_key: str) -> SupabaseRestClient:
    # One client (one connection pool) per process; building it makes no network call.
    return SupabaseRestClient(url.rstrip("/") + "/rest/v1", SecretStr(service_key))  # PostgREST base


def get_supabase_client() -> SupabaseRestClient:
    # Only called in supabase mode, where Settings validation guarantees both values.
    return _client_for(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY.get_secret_value())


@lru_cache
def get_demo_world() -> DemoWorld:
    # MEMORY_DEMO_OWNERS is ignored in supabase mode (the fake E-10..E-12/AI handlers still use the world)
    return DemoWorld(None if _supabase() else parse_demo_owners(settings.MEMORY_DEMO_OWNERS))


def get_business_access_reader(
    world: Annotated[DemoWorld, Depends(get_demo_world)],
) -> BusinessAccessReader:
    return SupabaseBusinessOwnership(get_supabase_client()) if _supabase() else world


def require_verified_business(
    reader: BusinessAccessReader, user: AuthenticatedOwner, business_id: int
) -> BusinessAccess:
    """PRD D-73 order: token -> exists (404) -> owner (403) -> verified (403)."""
    access = reader.get_business_access(business_id)
    if access is None:
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    if access.owner_id != user.owner_id:
        raise AppError(ErrorCode.AUTH_FORBIDDEN, "Not the owner of this business.")
    if access.verification_status != VERIFIED:
        raise AppError(ErrorCode.BUSINESS_NOT_VERIFIED, "Business is not verified.")
    return access


def verified_business(
    business_id: int,
    user: Annotated[AuthenticatedOwner, Depends(current_user)],
    reader: Annotated[BusinessAccessReader, Depends(get_business_access_reader)],
) -> BusinessAccess:
    return require_verified_business(reader, user, business_id)


def ai_consent(user: Annotated[AuthenticatedOwner, Depends(current_user)]) -> AuthenticatedOwner:
    # Reads the token's claims: a consent recorded by E-23 shows up after the client refreshes its session.
    consents = user.app_metadata.get(CONSENT_KEY)
    if not isinstance(consents, dict) or not consent_accepted(consents.get(AI_CONSENT_ITEM)):
        raise AppError(ErrorCode.CONSENT_REQUIRED, "AI external transfer consent required.")
    return user


@lru_cache
def _memory_consents() -> ConsentRepository:
    return InMemoryConsentRepository()


@lru_cache
def _supabase_consents(base_url: str, secret_key: str) -> ConsentRepository:
    return SupabaseConsentRepository(base_url, SecretStr(secret_key))  # one connection pool per process


def get_consent_repository() -> ConsentRepository:
    if _supabase():
        # Settings validation guarantees both values in supabase mode.
        base = settings.SUPABASE_URL.rstrip("/") + "/auth/v1"
        return _supabase_consents(base, settings.SUPABASE_SERVICE_ROLE_KEY.get_secret_value())
    return _memory_consents()


@lru_cache
def _memory_business_registrations() -> InMemoryBusinessRegistrationRepository:
    return InMemoryBusinessRegistrationRepository()


def get_business_registration_repository() -> BusinessRegistrationRepository:
    if _supabase():
        return SupabaseBusinessRegistrationRepository(get_supabase_client())
    return _memory_business_registrations()


@lru_cache
def _memory_admin_verifications() -> InMemoryAdminVerificationRepository:
    return InMemoryAdminVerificationRepository()  # no staff: every admin route is 403 until seeded


def get_admin_verification_repository() -> AdminVerificationRepository:
    if _supabase():
        return SupabaseAdminVerificationRepository(get_supabase_client())
    return _memory_admin_verifications()


def require_staff(
    user: Annotated[AuthenticatedOwner, Depends(current_user)],
    repo: Annotated[AdminVerificationRepository, Depends(get_admin_verification_repository)],
) -> AuthenticatedOwner:
    if not repo.is_staff(user.owner_id):
        raise AppError(ErrorCode.AUTH_FORBIDDEN, "Staff only.")
    return user


@lru_cache
def _memory_projects() -> InMemoryCollabProjectRepository:
    return InMemoryCollabProjectRepository()


@lru_cache
def _memory_collab_repository() -> CollabRequestRepository:
    return InMemoryCollabRequestRepository(_memory_projects())  # process-wide, like the demo deploy


def get_collab_repository() -> CollabRequestRepository:
    return SupabaseCollabRequestRepository(get_supabase_client()) if _supabase() else _memory_collab_repository()


def get_business_ownership(world: Annotated[DemoWorld, Depends(get_demo_world)]) -> BusinessOwnership:
    return SupabaseBusinessOwnership(get_supabase_client()) if _supabase() else world


def get_candidate_reader(world: Annotated[DemoWorld, Depends(get_demo_world)]) -> CandidateReader:
    return SupabaseCandidateReader(get_supabase_client()) if _supabase() else InMemoryCandidateReader(world)


@lru_cache
def _memory_snapshots() -> RecommendationSnapshotRepository:
    return InMemoryRecommendationSnapshotRepository()


@lru_cache
def _memory_content() -> CollabContentRepository:
    return InMemoryCollabContentRepository()


def get_snapshot_repository() -> RecommendationSnapshotRepository:
    return SupabaseRecommendationSnapshotRepository(get_supabase_client()) if _supabase() else _memory_snapshots()


def get_collab_content_repository() -> CollabContentRepository:
    return SupabaseCollabContentRepository(get_supabase_client()) if _supabase() else _memory_content()


def get_collab_project_repository() -> CollabProjectRepository:
    return SupabaseCollabProjectRepository(get_supabase_client()) if _supabase() else _memory_projects()


@lru_cache
def get_recommendation_store() -> InMemoryRecommendationStore:
    return InMemoryRecommendationStore(get_demo_world(), utc_now)


@lru_cache
def get_content_store() -> InMemoryContentStore:
    return InMemoryContentStore()


@lru_cache
def _memory_ai_gateway() -> AIGateway:
    return AIGateway(DailyCallLimiter(settings.LLM_DAILY_CALL_LIMIT, utc_now), time.monotonic)


def get_ai_gateway() -> AIGateway:
    if _supabase():  # the count lives in the DB so it survives restarts
        limiter = SupabaseDailyCallLimiter(get_supabase_client(), settings.LLM_DAILY_CALL_LIMIT, utc_now)
        return AIGateway(limiter, time.monotonic)
    return _memory_ai_gateway()


@lru_cache
def _anthropic_provider(api_key: str, model: str, workspace_id: str | None) -> AnthropicAIProvider:
    # One httpx.Client (connection pool) per process; building it makes no network call.
    return AnthropicAIProvider(SecretStr(api_key), model, workspace_id)


def get_ai_provider() -> AIProvider:
    if settings.AI_BACKEND == "anthropic":
        # Settings validation guarantees LLM_API_KEY in anthropic mode.
        key = settings.LLM_API_KEY.get_secret_value()
        return _anthropic_provider(key, settings.AI_MODEL, settings.LLM_WORKSPACE_ID)
    return FakeAIProvider()


def collab_participant(
    id: int,
    user: Annotated[AuthenticatedOwner, Depends(current_user)],
    reader: Annotated[BusinessAccessReader, Depends(get_business_access_reader)],
    repo: Annotated[CollabRequestRepository, Depends(get_collab_repository)],
) -> CollabRequest:
    """Request exists (404) -> caller owns its sender or receiver (403) -> that business verified."""
    req = repo.get(id)
    if req is None:
        raise AppError(ErrorCode.NOT_FOUND, "Collaboration request not found.")
    for business_id in (req.sender_business_id, req.receiver_business_id):
        access = reader.get_business_access(business_id)
        if access is not None and access.owner_id == user.owner_id:
            require_verified_business(reader, user, business_id)
            return req
    raise AppError(ErrorCode.AUTH_FORBIDDEN, "Not a participant of this request.")


def get_clock() -> Clock:
    return utc_now


def get_collab_service(
    repo: Annotated[CollabRequestRepository, Depends(get_collab_repository)],
    ownership: Annotated[BusinessOwnership, Depends(get_business_ownership)],
    clock: Annotated[Clock, Depends(get_clock)],
    access: Annotated[BusinessAccessReader, Depends(get_business_access_reader)],
    snapshots: Annotated[RecommendationSnapshotRepository, Depends(get_snapshot_repository)],
    candidates: Annotated[CandidateReader, Depends(get_candidate_reader)],
) -> CollabRequestService:
    return CollabRequestService(repo, ownership, access, snapshots, candidates, clock)
