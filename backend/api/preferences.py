"""需登录的标签维护与团队事件反馈接口。"""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, FiniteFloat
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from backend.api.auth import current_user, require_admin, require_editor
from backend.db import db_session
from backend.models import Event, EventFeedback, Tag, now
from backend.preferences.service import event_summaries, load_tags, set_event_tags
from backend.scoring.ranker import load_scoring_config

router = APIRouter()


class TagCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=2000)
    aliases: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=50)
    base_weight: FiniteFloat = Field(default=1.0, ge=0.0, le=10.0)
    blocked: bool = False


class TagPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    aliases: list[Annotated[str, Field(min_length=1, max_length=200)]] | None = Field(default=None, max_length=50)
    base_weight: FiniteFloat | None = Field(default=None, ge=0.0, le=10.0)
    blocked: bool | None = None


class FeedbackInput(BaseModel):
    value: Literal[-1, 0, 1]


class EventTagsInput(BaseModel):
    tag_ids: list[str] = Field(default_factory=list, max_length=3)


def _policy() -> dict:
    return load_scoring_config().get("preferences", {"enabled": True, "threshold": 0.85, "exploration_rate": 0.1})


@router.get("/api/tags")
def tags(user=Depends(current_user)):
    with db_session() as session:
        return {"items": load_tags(session), "preferences": _policy()}


@router.post("/api/tags")
def create_tag(data: TagCreate, user=Depends(current_user)):
    require_admin(user)
    with db_session() as session:
        if session.scalar(select(Tag).where(Tag.slug == data.slug)):
            raise HTTPException(409, "标签 slug 已存在")
        tag = Tag(**data.model_dump(), is_system=False)
        session.add(tag)
        try:
            session.flush()
        except IntegrityError:
            raise HTTPException(409, "标签 slug 已存在") from None
        return next(item for item in load_tags(session) if item["id"] == tag.id)


@router.patch("/api/tags/{tag_id}")
def update_tag(tag_id: str, data: TagPatch, user=Depends(current_user)):
    require_admin(user)
    with db_session() as session:
        tag = session.get(Tag, tag_id)
        if not tag:
            raise HTTPException(404, "标签不存在")
        updates = data.model_dump(exclude_unset=True)
        if any(value is None for value in updates.values()):
            raise HTTPException(422, "标签字段不能设为 null")
        if tag.is_system and any(key in updates for key in ("aliases", "base_weight", "blocked")):
            raise HTTPException(422, "系统标签的别名、权重和屏蔽状态不可修改")
        for key, value in updates.items():
            setattr(tag, key, value)
        session.flush()
        return next(item for item in load_tags(session) if item["id"] == tag.id)


@router.put("/api/events/{event_id}/feedback")
def update_feedback(event_id: str, data: FeedbackInput, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        if not session.get(Event, event_id):
            raise HTTPException(404, "事件不存在")
        if data.value == 0:
            session.execute(delete(EventFeedback).where(EventFeedback.user_id == user.id, EventFeedback.event_id == event_id))
        else:
            # 唯一键 upsert 让重复提交/并发改票始终只保留一票，不信任客户端用户 ID。
            statement = insert(EventFeedback).values(
                user_id=user.id, event_id=event_id, value=data.value, created_at=now(), updated_at=now()
            ).on_conflict_do_update(
                index_elements=[EventFeedback.user_id, EventFeedback.event_id],
                set_={"value": data.value, "updated_at": now()},
            )
            session.execute(statement)
        session.flush()
        return event_summaries(session, [event_id], user.id, _policy())[event_id]


@router.put("/api/events/{event_id}/tags")
def update_event_tags(event_id: str, data: EventTagsInput, user=Depends(current_user)):
    require_editor(user)
    with db_session() as session:
        if not session.get(Event, event_id):
            raise HTTPException(404, "事件不存在")
        try:
            set_event_tags(session, event_id, data.tag_ids)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return event_summaries(session, [event_id], user.id, _policy())[event_id]
