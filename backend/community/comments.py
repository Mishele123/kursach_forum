from datetime import datetime
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from auth.current_user import current_user
from auth.models import UserModel, UserRole
from auth.repositories import RedisCache
from community.comment_reactions import REACTIONS, empty_reactions, reaction_summaries
from community.models import Comment, Post
from community.post_likes import viewer_id
from community.routes import PostId
from community.schemas import AuthorResponse

router = APIRouter(prefix='/posts', tags=['Comments'], route_class=DishkaRoute)


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]
    parent_id: int | None = Field(default=None, ge=1, le=2147483647)


class CommentReplyResponse(BaseModel):
    id: int
    post_id: int
    parent_id: int | None = None
    author: AuthorResponse
    text: str
    created_at: datetime
    is_pinned: bool = False
    reactions: dict[str, int] = Field(default_factory=empty_reactions)
    my_reactions: list[str] = Field(default_factory=list)


class CommentResponse(CommentReplyResponse):
    replies: list[CommentReplyResponse] = Field(default_factory=list)


class CommentsPage(BaseModel):
    items: list[CommentResponse]
    pinned: CommentResponse | None = None
    next_cursor: int | None


def author_response(user: UserModel) -> AuthorResponse:
    return AuthorResponse(id=user.id, username=user.username, avatar_url=user.avatar_url)


def reply_response(comment: Comment, user: UserModel) -> CommentReplyResponse:
    return CommentReplyResponse(
        id=comment.id, post_id=comment.post_id, parent_id=comment.parent_id,
        author=author_response(user), text=comment.text, created_at=comment.created_at,
        is_pinned=comment.is_pinned, reactions=empty_reactions(), my_reactions=[],
    )


def comment_response(comment: Comment, user: UserModel) -> CommentResponse:
    return CommentResponse(
        id=comment.id, post_id=comment.post_id, parent_id=comment.parent_id,
        author=author_response(user), text=comment.text, created_at=comment.created_at,
        is_pinned=comment.is_pinned, reactions=empty_reactions(), my_reactions=[],
    )


def apply_reactions(items: list[CommentResponse | CommentReplyResponse],
                    stats: dict[int, tuple[dict[str, int], list[str]]]) -> None:
    for item in items:
        reactions, mine = stats.get(item.id, (empty_reactions(), []))
        item.reactions = {reaction: reactions.get(reaction, 0) for reaction in REACTIONS}
        item.my_reactions = list(mine)


async def require_post(db: AsyncSession, post_id: int) -> None:
    exists = await db.scalar(select(Post.id).join(UserModel, Post.author_id == UserModel.id)
                            .where(Post.id == post_id, UserModel.deleted_at.is_(None)))
    if exists is None:
        raise HTTPException(404, 'Публикация не найдена')


async def load_replies(db: AsyncSession, root_ids: list[int]) -> dict[int, list[tuple[Comment, UserModel]]]:
    if not root_ids:
        return {}
    rows = (await db.execute(
        select(Comment, UserModel).join(UserModel, Comment.author_id == UserModel.id)
        .where(Comment.parent_id.in_(root_ids), UserModel.deleted_at.is_(None))
        .order_by(Comment.id.asc())
    )).all()
    grouped: dict[int, list[tuple[Comment, UserModel]]] = {}
    for comment, author in rows:
        if comment.parent_id is not None:
            grouped.setdefault(comment.parent_id, []).append((comment, author))
    return grouped


async def full_comment_response(db: AsyncSession, comment: Comment, author: UserModel,
                                viewer: int | None) -> CommentResponse:
    result = comment_response(comment, author)
    flat: list[CommentResponse | CommentReplyResponse] = [result]
    if comment.parent_id is None:
        replies = await load_replies(db, [comment.id])
        result.replies = [reply_response(reply, reply_author) for reply, reply_author in replies.get(comment.id, [])]
        flat.extend(result.replies)
    stats = await reaction_summaries(db, [item.id for item in flat], viewer)
    apply_reactions(flat, stats)
    return result


@router.post('/{post_id}/comments', status_code=201)
async def create_comment(post_id: PostId, dto: CommentCreate, request: Request,
                         db: FromDishka[AsyncSession], sessions: FromDishka[RedisCache]) -> CommentResponse:
    user = await current_user(request, db, sessions)
    await require_post(db, post_id)
    parent_id = dto.parent_id
    if parent_id is not None:
        parent = await db.scalar(
            select(Comment).join(UserModel, Comment.author_id == UserModel.id)
            .where(Comment.id == parent_id, Comment.post_id == post_id, UserModel.deleted_at.is_(None))
        )
        if parent is None:
            raise HTTPException(422, 'Родительский комментарий не найден')
        # Threads are one level deep: replies to replies belong to the same root comment.
        parent_id = parent.parent_id or parent.id
    comment = Comment(post_id=post_id, author_id=user.id, text=dto.text, parent_id=parent_id)
    db.add(comment)
    await db.flush()
    await db.refresh(comment)
    result = comment_response(comment, user)
    await db.commit()
    return result


@router.get('/{post_id}/comments')
async def comments(post_id: PostId, request: Request, db: FromDishka[AsyncSession],
                   sessions: FromDishka[RedisCache],
                   limit: int = Query(20, ge=1, le=100),
                   cursor: int | None = Query(None, ge=1, le=2147483647)) -> CommentsPage:
    await require_post(db, post_id)
    viewer = await viewer_id(request, db, sessions)
    base = (select(Comment, UserModel).join(UserModel, Comment.author_id == UserModel.id)
            .where(Comment.post_id == post_id, Comment.parent_id.is_(None), UserModel.deleted_at.is_(None)))
    pinned_row = (await db.execute(base.where(Comment.is_pinned.is_(True)))).first()
    query = base.where(Comment.is_pinned.is_(False))
    if cursor is not None:
        query = query.where(Comment.id < cursor)
    rows = (await db.execute(query.order_by(Comment.id.desc()).limit(limit + 1))).all()
    roots = rows[:limit]
    root_responses = [comment_response(comment, author) for comment, author in roots]
    pinned_response = comment_response(*pinned_row) if pinned_row is not None else None
    all_roots = root_responses + ([pinned_response] if pinned_response is not None else [])
    replies = await load_replies(db, [root.id for root in all_roots])
    flat: list[CommentResponse | CommentReplyResponse] = []
    for root in all_roots:
        root.replies = [reply_response(reply, reply_author) for reply, reply_author in replies.get(root.id, [])]
        flat.append(root)
        flat.extend(root.replies)
    stats = await reaction_summaries(db, [item.id for item in flat], viewer)
    apply_reactions(flat, stats)
    return CommentsPage(
        items=root_responses,
        pinned=pinned_response,
        next_cursor=rows[limit - 1][0].id if len(rows) > limit else None,
    )


@router.put('/{post_id}/comments/{comment_id}')
async def update_comment(post_id: PostId, comment_id: Annotated[int, Path(ge=1, le=2147483647)],
                         dto: CommentCreate, request: Request, db: FromDishka[AsyncSession],
                         sessions: FromDishka[RedisCache]) -> CommentResponse:
    user = await current_user(request, db, sessions)
    comment = await db.scalar(select(Comment).where(Comment.id == comment_id,
                              Comment.post_id == post_id).with_for_update())
    if comment is None:
        raise HTTPException(404, 'Комментарий не найден')
    if comment.author_id != user.id:
        raise HTTPException(403, 'Изменять комментарий может только его автор')
    if dto.parent_id is not None:
        raise HTTPException(422, 'Поле parent_id нельзя менять при редактировании')
    comment.text = dto.text
    await db.flush()
    result = await full_comment_response(db, comment, user, user.id)
    await db.commit()
    return result


@router.delete('/{post_id}/comments/{comment_id}', status_code=204)
async def delete_comment(post_id: PostId, comment_id: Annotated[int, Path(ge=1, le=2147483647)],
                         request: Request, db: FromDishka[AsyncSession],
                         sessions: FromDishka[RedisCache]) -> Response:
    user = await current_user(request, db, sessions)
    comment = await db.scalar(select(Comment).where(Comment.id == comment_id,
                              Comment.post_id == post_id).with_for_update())
    if comment is None:
        raise HTTPException(404, 'Комментарий не найден')
    if comment.author_id != user.id:
        raise HTTPException(403, 'Удалить комментарий может только его автор')
    await db.delete(comment)
    await db.commit()
    return Response(status_code=204)


@router.delete('/{post_id}/comments/{comment_id}/moderation', status_code=204, tags=['Moderation'])
async def moderate_comment(post_id: PostId, comment_id: Annotated[int, Path(ge=1, le=2147483647)],
                           request: Request, db: FromDishka[AsyncSession],
                           sessions: FromDishka[RedisCache]) -> Response:
    actor = await current_user(request, db, sessions)
    if actor.role not in {UserRole.MODERATOR, UserRole.ADMIN}:
        raise HTTPException(403, 'Нужны права модератора')
    comment = await db.scalar(select(Comment).where(Comment.id == comment_id,
                              Comment.post_id == post_id).with_for_update())
    if comment is None:
        raise HTTPException(404, 'Комментарий не найден')
    await db.delete(comment)
    await db.commit()
    return Response(status_code=204)


async def pin_context(post_id: int, comment_id: int, request: Request, db: AsyncSession,
                      sessions: RedisCache) -> tuple[Comment, UserModel, UserModel]:
    user = await current_user(request, db, sessions)
    post = await db.scalar(
        select(Post).join(UserModel, Post.author_id == UserModel.id)
        .where(Post.id == post_id, UserModel.deleted_at.is_(None))
        .with_for_update(of=Post)
    )
    if post is None:
        raise HTTPException(404, 'Публикация не найдена')
    if post.author_id != user.id:
        raise HTTPException(403, 'Закреплять комментарии может только автор публикации')
    comment = await db.scalar(
        select(Comment).where(Comment.id == comment_id, Comment.post_id == post_id).with_for_update()
    )
    if comment is None:
        raise HTTPException(404, 'Комментарий не найден')
    if comment.parent_id is not None:
        raise HTTPException(422, 'Закрепить можно только основной комментарий')
    author = await db.scalar(
        select(UserModel).where(UserModel.id == comment.author_id, UserModel.deleted_at.is_(None))
    )
    if author is None:
        raise HTTPException(404, 'Комментарий не найден')
    return comment, author, user


@router.put('/{post_id}/comments/{comment_id}/pin')
async def pin_comment(post_id: PostId, comment_id: Annotated[int, Path(ge=1, le=2147483647)],
                      request: Request, db: FromDishka[AsyncSession],
                      sessions: FromDishka[RedisCache]) -> CommentResponse:
    comment, author, actor = await pin_context(post_id, comment_id, request, db, sessions)
    await db.execute(
        update(Comment)
        .where(Comment.post_id == post_id, Comment.is_pinned.is_(True), Comment.id != comment.id)
        .values(is_pinned=False)
    )
    comment.is_pinned = True
    await db.flush()
    result = await full_comment_response(db, comment, author, actor.id)
    await db.commit()
    return result


@router.delete('/{post_id}/comments/{comment_id}/pin')
async def unpin_comment(post_id: PostId, comment_id: Annotated[int, Path(ge=1, le=2147483647)],
                        request: Request, db: FromDishka[AsyncSession],
                        sessions: FromDishka[RedisCache]) -> CommentResponse:
    comment, author, actor = await pin_context(post_id, comment_id, request, db, sessions)
    comment.is_pinned = False
    await db.flush()
    result = await full_comment_response(db, comment, author, actor.id)
    await db.commit()
    return result
