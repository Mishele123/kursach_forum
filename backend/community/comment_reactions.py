"""Reactions to comments: like/dislike, one per user, idempotent toggles and batch summaries."""
from typing import Annotated, Literal

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, HTTPException, Path, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from auth.current_user import current_user
from auth.models import UserModel
from auth.repositories import RedisCache
from community.models import Comment, CommentReaction, Post
from community.routes import PostId

Reaction = Literal['like', 'dislike']
REACTIONS: tuple[Reaction, ...] = ('like', 'dislike')
REACTION_ORDER = {reaction: index for index, reaction in enumerate(REACTIONS)}
CommentId = Annotated[int, Path(ge=1, le=2147483647)]

router = APIRouter(prefix='/posts', tags=['Comment reactions'], route_class=DishkaRoute)


class CommentReactionResponse(BaseModel):
    comment_id: int
    reactions: dict[str, int]
    my_reactions: list[str]


def empty_reactions() -> dict[str, int]:
    return {reaction: 0 for reaction in REACTIONS}


async def reaction_summaries(db: AsyncSession, comment_ids: list[int],
                             viewer: int | None) -> dict[int, tuple[dict[str, int], list[str]]]:
    if not comment_ids:
        return {}
    counts = {comment_id: empty_reactions() for comment_id in comment_ids}
    rows = await db.execute(
        select(CommentReaction.comment_id, CommentReaction.reaction, func.count())
        .join(UserModel, CommentReaction.user_id == UserModel.id)
        .where(CommentReaction.comment_id.in_(comment_ids), UserModel.deleted_at.is_(None))
        .group_by(CommentReaction.comment_id, CommentReaction.reaction)
    )
    for comment_id, reaction, count in rows:
        counts[comment_id][reaction] = count
    mine: dict[int, list[str]] = {comment_id: [] for comment_id in comment_ids}
    if viewer is not None:
        rows = await db.execute(
            select(CommentReaction.comment_id, CommentReaction.reaction)
            .join(UserModel, CommentReaction.user_id == UserModel.id)
            .where(CommentReaction.comment_id.in_(comment_ids),
                   CommentReaction.user_id == viewer, UserModel.deleted_at.is_(None))
        )
        for comment_id, reaction in rows:
            mine[comment_id].append(reaction)
    return {comment_id: (counts[comment_id], sorted(mine[comment_id], key=REACTION_ORDER.get))
            for comment_id in comment_ids}


async def locked_comment(db: AsyncSession, post_id: int, comment_id: int) -> Comment:
    comment = await db.scalar(
        select(Comment).join(Post, Comment.post_id == Post.id)
        .join(UserModel, Post.author_id == UserModel.id)
        .where(Comment.id == comment_id, Comment.post_id == post_id, UserModel.deleted_at.is_(None))
        .with_for_update(of=Comment)
    )
    if comment is None:
        raise HTTPException(404, 'Комментарий не найден')
    return comment


async def summary_response(db: AsyncSession, comment_id: int, viewer: int) -> CommentReactionResponse:
    reactions, mine = (await reaction_summaries(db, [comment_id], viewer))[comment_id]
    return CommentReactionResponse(comment_id=comment_id, reactions=reactions, my_reactions=mine)


@router.put('/{post_id}/comments/{comment_id}/reactions/{reaction}')
async def set_comment_reaction(post_id: PostId, comment_id: CommentId, reaction: Reaction,
                               request: Request, response: Response,
                               db: FromDishka[AsyncSession],
                               sessions: FromDishka[RedisCache]) -> CommentReactionResponse:
    user = await current_user(request, db, sessions)
    await locked_comment(db, post_id, comment_id)
    # A user has at most one reaction per comment: the opposite reaction is replaced.
    await db.execute(delete(CommentReaction).where(
        CommentReaction.comment_id == comment_id,
        CommentReaction.user_id == user.id,
        CommentReaction.reaction != reaction,
    ))
    await db.execute(insert(CommentReaction)
                     .values(comment_id=comment_id, user_id=user.id, reaction=reaction)
                     .on_conflict_do_nothing(index_elements=['comment_id', 'user_id', 'reaction']))
    result = await summary_response(db, comment_id, user.id)
    await db.commit()
    response.headers['Cache-Control'] = 'private, no-store'
    return result


@router.delete('/{post_id}/comments/{comment_id}/reactions/{reaction}')
async def remove_comment_reaction(post_id: PostId, comment_id: CommentId, reaction: Reaction,
                                  request: Request, response: Response,
                                  db: FromDishka[AsyncSession],
                                  sessions: FromDishka[RedisCache]) -> CommentReactionResponse:
    user = await current_user(request, db, sessions)
    await locked_comment(db, post_id, comment_id)
    await db.execute(delete(CommentReaction).where(
        CommentReaction.comment_id == comment_id,
        CommentReaction.user_id == user.id,
        CommentReaction.reaction == reaction,
    ))
    result = await summary_response(db, comment_id, user.id)
    await db.commit()
    response.headers['Cache-Control'] = 'private, no-store'
    return result
