from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import (
    ai_consent,
    collab_participant,
    current_user,
    get_ai_provider,
    get_business_access_reader,
    get_content_store,
    get_demo_world,
    require_verified_business,
)
from app.core.errors import AppError, ErrorCode
from app.core.schemas import AIGeneratedMeta, DataResponse
from app.domain.ai import AIProvider, IdeaDraft
from app.domain.auth import AuthenticatedOwner
from app.domain.collab_request import CollabRequest, CollabType, RequestStatus
from app.domain.repositories import BusinessAccessReader
from app.infra.memory.content_store import InMemoryContentStore
from app.infra.memory.demo_world import DemoWorld

router = APIRouter(tags=["ideas"])

User = Annotated[AuthenticatedOwner, Depends(current_user)]
Reader = Annotated[BusinessAccessReader, Depends(get_business_access_reader)]
World = Annotated[DemoWorld, Depends(get_demo_world)]
Provider = Annotated[AIProvider, Depends(get_ai_provider)]
Store = Annotated[InMemoryContentStore, Depends(get_content_store)]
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


class GeneratedContent(AIGeneratedMeta):
    content_id: int
    format: str
    title: str
    body: str
    hashtags: list[str]


@router.post("/v1/ai/request-message", response_model=DataResponse[RequestMessageDraft])
def request_message(body: RequestMessageCreate, user: User, reader: Reader, world: World, ai: Provider):
    require_verified_business(reader, user, body.sender_business_id)
    ai_consent(user)
    receiver = body.receiver_business_id
    if reader.get_business_access(receiver) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    draft = ai.generate_request_message(
        world.names[body.sender_business_id], world.names[receiver], tuple(body.collaboration_types)
    )
    return DataResponse(data=RequestMessageDraft(draft=draft))


@router.post(
    "/v1/collab-requests/{id}/ideas", status_code=201, response_model=DataResponse[Ideas]
)
def create_ideas(req: Participant, world: World, ai: Provider, store: Store, _=Consent):
    if req.status != RequestStatus.ACCEPTED:
        raise AppError(ErrorCode.REQUEST_INVALID_STATE, "Request is not accepted.")
    drafts = ai.generate_ideas(world.names[req.sender_business_id], world.names[req.receiver_business_id])
    saved = store.save_ideas(req.id, drafts)
    return DataResponse(data=Ideas(ideas=[Idea(idea_id=i, **vars(d)) for i, d in saved.items()]))


@router.post(
    "/v1/collab-requests/{id}/ideas/{idea_id}/select",
    response_model=DataResponse[IdeaSelected],
)
def select_idea(idea_id: Annotated[int, Path(ge=1)], req: Participant, store: Store):
    if not store.select(req.id, idea_id):
        raise AppError(ErrorCode.NOT_FOUND, "Idea not found.")
    return DataResponse(data=IdeaSelected(idea_id=idea_id))


@router.post(
    "/v1/collab-requests/{id}/contents", status_code=201, response_model=DataResponse[GeneratedContent]
)
def create_content(body: ContentCreate, req: Participant, ai: Provider, store: Store, _=Consent):
    idea: IdeaDraft | None = store.selected(req.id)
    if idea is None:
        raise AppError(ErrorCode.REQUEST_INVALID_STATE, "No idea selected.")
    draft = ai.generate_content(idea, body.format)
    content_id = store.save_content(req.id, body.format, draft)
    return DataResponse(
        data=GeneratedContent(
            content_id=content_id,
            format=body.format,
            title=draft.title,
            body=draft.body,
            hashtags=list(draft.hashtags),
        )
    )
