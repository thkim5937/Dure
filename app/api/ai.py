import json
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import (
    ai_consent,
    collab_participant,
    current_user,
    get_ai_gateway,
    get_ai_provider,
    get_business_access_reader,
    get_candidate_reader,
    get_collab_content_repository,
    get_collab_project_repository,
    require_verified_business,
)
from app.core.errors import AppError, ErrorCode
from app.core.schemas import AIGeneratedMeta, DataResponse
from app.domain.ai import AIProvider, IdeaDraft, shop_summary_from_profile
from app.domain.ai_gateway import (
    AIGateway,
    validate_content,
    validate_ideas,
    validate_request_message,
)
from app.domain.auth import AuthenticatedOwner
from app.domain.collab_request import CollabRequest, CollabType, RequestStatus
from app.domain.repositories import (
    VERIFIED,
    BusinessAccessReader,
    CandidateReader,
    CollabContentRepository,
    CollabProjectRepository,
    NewIdea,
    NewPost,
)

router = APIRouter(tags=["ideas"])

User = Annotated[AuthenticatedOwner, Depends(current_user)]
Reader = Annotated[BusinessAccessReader, Depends(get_business_access_reader)]
Candidates = Annotated[CandidateReader, Depends(get_candidate_reader)]
Gateway = Annotated[AIGateway, Depends(get_ai_gateway)]
Provider = Annotated[AIProvider, Depends(get_ai_provider)]
Contents = Annotated[CollabContentRepository, Depends(get_collab_content_repository)]
Projects = Annotated[CollabProjectRepository, Depends(get_collab_project_repository)]
# participant check first, then consent (E-19, E-22)
Participant = Annotated[CollabRequest, Depends(collab_participant)]
Consent = Depends(ai_consent)
RequestId = Annotated[int, Path(ge=1)]


class RequestMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sender_business_id: Annotated[int, Field(strict=True, ge=1)]
    receiver_business_id: Annotated[int, Field(strict=True, ge=1)]
    collaboration_types: Annotated[list[CollabType], Field(min_length=1)]


class RequestMessageDraft(AIGeneratedMeta):
    draft: str


class Idea(BaseModel):
    idea_id: int
    title: str
    description: str
    expected_effect: str


class Ideas(AIGeneratedMeta):
    ideas: list[Idea]


class IdeaSelected(BaseModel):
    idea_id: int
    is_selected: Literal[True] = True
    stage: Literal["idea_ready"] = "idea_ready"


class ContentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["post", "story", "caption"]


# contract format -> collab_contents.asset_format (assumption)
_ASSET_FORMAT = {"post": "post", "story": "story", "caption": "copy"}


class GeneratedContent(AIGeneratedMeta):
    content_id: int
    format: str
    title: str
    body: str
    hashtags: list[str]


@router.post("/v1/ai/request-message", response_model=DataResponse[RequestMessageDraft])
def request_message(
    body: RequestMessageCreate, user: User, reader: Reader, candidates: Candidates, gateway: Gateway, ai: Provider
):
    require_verified_business(reader, user, body.sender_business_id)
    ai_consent(user)
    # Receiver missing or not verified -> 404 (assumption, same as E-13 step 5)
    access = reader.get_business_access(body.receiver_business_id)
    receiver = candidates.load_profile(body.receiver_business_id)
    sender = candidates.load_profile(body.sender_business_id)
    if access is None or access.verification_status != VERIFIED or receiver is None or sender is None:
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    s, r = shop_summary_from_profile(sender), shop_summary_from_profile(receiver)
    types = tuple(body.collaboration_types)
    draft = gateway.call(
        user_id=user.owner_id,
        op_name="request_message",
        fn=lambda timeout_s: ai.generate_request_message(s, r, types, timeout_s=timeout_s),
        validate=validate_request_message,
        input_chars=len(json.dumps([asdict(s), asdict(r), types], ensure_ascii=False)),
    )
    return DataResponse(data=RequestMessageDraft(draft=draft))


@router.post(
    "/v1/collab-requests/{id}/ideas", status_code=201, response_model=DataResponse[Ideas]
)
def create_ideas(
    req: Participant,
    user: User,
    candidates: Candidates,
    gateway: Gateway,
    ai: Provider,
    projects: Projects,
    contents: Contents,
    _=Consent,
):
    if req.status != RequestStatus.ACCEPTED:
        raise AppError(ErrorCode.REQUEST_INVALID_STATE, "Request is not accepted.")
    if projects.get_by_request(req.id) is None:  # acceptance always creates one (DB trigger / memory repo)
        raise AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")
    sender, receiver = candidates.load_profile(req.sender_business_id), candidates.load_profile(req.receiver_business_id)
    if sender is None or receiver is None:
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    s, r = shop_summary_from_profile(sender), shop_summary_from_profile(receiver)
    types, message = tuple(str(t) for t in req.collaboration_types), req.message
    drafts = gateway.call(
        user_id=user.owner_id,
        op_name="ideas",
        fn=lambda timeout_s: ai.generate_ideas(s, r, types, message, timeout_s=timeout_s),
        validate=validate_ideas,
        input_chars=len(json.dumps([asdict(s), asdict(r), types, message], ensure_ascii=False)),
    )
    saved = contents.add_ideas(
        req.id,
        [NewIdea(d.title, f"{d.description}\n{d.expected_effect}") for d in drafts],
        {"ai_generated": True, "op_name": "ideas"},
    )
    return DataResponse(
        data=Ideas(ideas=[Idea(idea_id=i.id, title=d.title, description=d.description, expected_effect=d.expected_effect) for i, d in zip(saved, drafts, strict=True)])
    )


@router.post(
    "/v1/collab-requests/{id}/ideas/{idea_id}/select",
    response_model=DataResponse[IdeaSelected],
)
def select_idea(idea_id: Annotated[int, Path(ge=1)], req: Participant, contents: Contents, projects: Projects):
    if contents.select_idea(req.id, idea_id) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Idea not found.")
    # BR-REQ-32: raise to idea_ready, never lower (a no-op at or above target)
    if projects.get_by_request(req.id) is None or projects.advance_stage(req.id, "idea_ready") is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "Internal error.")
    # response is the contract's idea_ready even when the stored stage is already content_ready
    return DataResponse(data=IdeaSelected(idea_id=idea_id))


@router.post(
    "/v1/collab-requests/{id}/contents", status_code=201, response_model=DataResponse[GeneratedContent]
)
def create_content(
    body: ContentCreate,
    req: Participant,
    user: User,
    candidates: Candidates,
    gateway: Gateway,
    ai: Provider,
    contents: Contents,
    projects: Projects,
    _=Consent,
):
    selected = contents.selected_idea(req.id)
    if selected is None:
        raise AppError(ErrorCode.REQUEST_INVALID_STATE, "No idea selected.")
    if projects.get_by_request(req.id) is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")
    sender, receiver = candidates.load_profile(req.sender_business_id), candidates.load_profile(req.receiver_business_id)
    if sender is None or receiver is None:
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    s, r = shop_summary_from_profile(sender), shop_summary_from_profile(receiver)
    idea = IdeaDraft(selected.title, selected.idea_text, "")
    fmt = body.format
    draft = gateway.call(
        user_id=user.owner_id,
        op_name="content",
        fn=lambda timeout_s: ai.generate_content(idea, s, r, fmt, timeout_s=timeout_s),
        validate=validate_content,
        input_chars=len(json.dumps([asdict(idea), asdict(s), asdict(r), fmt], ensure_ascii=False)),
    )
    saved = contents.add_post(
        req.id,
        NewPost(draft.title, draft.body, draft.hashtags),
        {"ai_generated": True, "op_name": "content", "format": fmt},
        _ASSET_FORMAT[fmt],
    )
    if projects.advance_stage(req.id, "content_ready") is None:
        raise AppError(ErrorCode.INTERNAL_ERROR, "Internal error.")
    return DataResponse(
        data=GeneratedContent(
            content_id=saved.id, format=fmt, title=draft.title, body=draft.body, hashtags=list(draft.hashtags)
        )
    )
