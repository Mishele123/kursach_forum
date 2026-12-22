import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { commentsApi, errorMessage } from '../../services/api';
import { formatRelativeTime } from '../../utils/helpers';
import AvatarImage from '../common/AvatarImage';
import ContentActions from '../common/ContentActions';
import ModerationDialog from '../common/ModerationDialog';
import type { Comment, CommentReaction } from '../../types';

const REACTIONS: { key: CommentReaction; label: string }[] = [
  { key: 'like', label: 'Нравится' },
  { key: 'dislike', label: 'Не нравится' },
];
const EMPTY_REACTIONS: Record<CommentReaction, number> = { like: 0, dislike: 0 };

function ReactionIcon({ reaction }: { reaction: CommentReaction }) {
  const path = reaction === 'like'
    ? 'M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z'
    : 'M17 14V2M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z';
  return <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor"
    strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d={path}/></svg>;
}

function normalizeComment(comment: Comment): Comment {
  return {
    ...comment,
    parent_id: comment.parent_id ?? null,
    is_pinned: comment.is_pinned ?? false,
    reactions: { ...EMPTY_REACTIONS, ...(comment.reactions ?? {}) },
    my_reactions: comment.my_reactions ?? [],
    replies: (comment.replies ?? []).map(normalizeComment),
  };
}
function sortRoots(list: Comment[]): Comment[] {
  return [...list].sort((a, b) => b.id - a.id);
}
function insertRoot(list: Comment[], comment: Comment): Comment[] {
  return sortRoots([comment, ...list.filter(item => item.id !== comment.id)]);
}
function countComment(comment: Comment): number {
  return 1 + (comment.replies ?? []).reduce((total, reply) => total + countComment(reply), 0);
}
function countComments(items: Comment[], pinned: Comment | null): number {
  return (pinned ? countComment(pinned) : 0) + items.reduce((total, item) => total + countComment(item), 0);
}
function updateInTree(comment: Comment, id: number, update: (item: Comment) => Comment): Comment {
  if (comment.id === id) return update(comment);
  const replies = comment.replies ?? [];
  if (!replies.some(reply => reply.id === id)) return comment;
  return { ...comment, replies: replies.map(reply => reply.id === id ? update(reply) : reply) };
}

export default function Comments({ postId, postAuthorId }: { postId: number; postAuthorId?: number }) {
  const { user, isLoading: authLoading } = useAuth();
  const [items, setItems] = useState<Comment[]>([]);
  const [pinned, setPinned] = useState<Comment | null>(null);
  const [cursor, setCursor] = useState<number>();
  const [next, setNext] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [retry, setRetry] = useState(0);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState('');
  const [notice, setNotice] = useState('');
  const [selectedComment, setSelectedComment] = useState<Comment | null>(null);
  const [deletingOwn, setDeletingOwn] = useState<Comment | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editText, setEditText] = useState('');
  const [editBusy, setEditBusy] = useState(false);
  const [editError, setEditError] = useState('');
  const [replyTo, setReplyTo] = useState<{ rootId: number; commentId: number; username: string } | null>(null);
  const [replyText, setReplyText] = useState('');
  const [replyBusy, setReplyBusy] = useState(false);
  const [replyError, setReplyError] = useState('');
  const [reactionBusy, setReactionBusy] = useState<number | null>(null);
  const [pinBusy, setPinBusy] = useState<number | null>(null);
  const [actionError, setActionError] = useState('');
  const editPending = useRef(false);
  const replyPending = useRef(false);
  const canModerate = !authLoading && (user?.role === 'moderator' || user?.role === 'admin');
  const canPin = !authLoading && !!user && user.id === postAuthorId;
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    let active = true;
    setLoading(true); setLoadError('');
    void commentsApi.getComments(postId, cursor).then(page => {
      if (!active) return;
      const roots = page.items.map(normalizeComment);
      setItems(old => sortRoots([...old, ...roots.filter(c => !old.some(existing => existing.id === c.id))]));
      if (page.pinned !== undefined) setPinned(page.pinned ? normalizeComment(page.pinned) : null);
      setNext(page.next_cursor);
    }).catch(error => { if (active) setLoadError(errorMessage(error)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [postId, cursor, retry]);
  function patchComment(id: number, update: (item: Comment) => Comment) {
    setItems(old => old.map(item => updateInTree(item, id, update)));
    setPinned(old => old ? updateInTree(old, id, update) : old);
  }
  function removeTree(comment: Comment) {
    setItems(old => old
      .filter(item => item.id !== comment.id)
      .map(item => ({ ...item, replies: (item.replies ?? []).filter(reply => reply.id !== comment.id) })));
    setPinned(old => {
      if (!old) return old;
      if (old.id === comment.id) return null;
      return { ...old, replies: (old.replies ?? []).filter(reply => reply.id !== comment.id) };
    });
    if (editingId === comment.id) { setEditingId(null); setEditText(''); setEditError(''); }
    if (replyTo?.commentId === comment.id) { setReplyTo(null); setReplyText(''); setReplyError(''); }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (sending || !text.trim()) return;
    setSending(true); setSendError(''); setNotice('');
    try {
      const comment = normalizeComment(await commentsApi.createComment(postId, text.trim()));
      if (!alive.current) return;
      setItems(old => insertRoot(old, comment));
      setText(''); setNotice('Комментарий опубликован');
    } catch (error) { if (alive.current) setSendError(errorMessage(error)); }
    finally { if (alive.current) setSending(false); }
  }
  function startEdit(comment: Comment) {
    if (editPending.current) return;
    setEditingId(comment.id);
    setEditText(comment.text);
    setEditError('');
    setNotice('');
  }
  function cancelEdit() {
    if (editPending.current) return;
    setEditingId(null);
    setEditText('');
    setEditError('');
  }
  async function submitEdit(event: FormEvent<HTMLFormElement>, comment: Comment) {
    event.preventDefault();
    if (editPending.current) return;
    const nextText = editText.trim();
    if (!nextText) { setEditError('Введите текст комментария'); return; }
    editPending.current = true;
    setEditBusy(true); setEditError(''); setNotice('');
    try {
      const updated = await commentsApi.updateComment(postId, comment.id, nextText);
      if (!alive.current) return;
      patchComment(comment.id, existing => normalizeComment({ ...existing, ...updated }));
      setEditingId(null); setEditText('');
      setNotice('Комментарий обновлён');
    } catch (error) { if (alive.current) setEditError(errorMessage(error)); }
    finally { editPending.current = false; if (alive.current) setEditBusy(false); }
  }
  function startReply(comment: Comment, rootId: number) {
    if (replyPending.current) return;
    setReplyTo({ rootId, commentId: comment.id, username: comment.author.username });
    setReplyText(''); setReplyError(''); setNotice(''); setActionError('');
  }
  function cancelReply() {
    if (replyPending.current) return;
    setReplyTo(null); setReplyText(''); setReplyError('');
  }
  async function submitReply(event: FormEvent<HTMLFormElement>, rootId: number) {
    event.preventDefault();
    if (replyPending.current) return;
    const nextText = replyText.trim();
    if (!nextText) { setReplyError('Введите текст ответа'); return; }
    replyPending.current = true;
    setReplyBusy(true); setReplyError(''); setNotice(''); setActionError('');
    try {
      const reply = normalizeComment(await commentsApi.createComment(postId, nextText, rootId));
      if (!alive.current) return;
      patchComment(rootId, root => ({
        ...root,
        replies: [...(root.replies ?? []).filter(item => item.id !== reply.id), reply],
      }));
      setReplyTo(null); setReplyText('');
      setNotice('Ответ опубликован');
    } catch (error) { if (alive.current) setReplyError(errorMessage(error)); }
    finally { replyPending.current = false; if (alive.current) setReplyBusy(false); }
  }
  async function toggleReaction(comment: Comment, reaction: CommentReaction) {
    if (!user || reactionBusy !== null) return;
    const active = (comment.my_reactions ?? []).includes(reaction);
    setReactionBusy(comment.id); setActionError(''); setNotice('');
    try {
      const result = active
        ? await commentsApi.removeReaction(postId, comment.id, reaction)
        : await commentsApi.setReaction(postId, comment.id, reaction);
      if (!alive.current) return;
      patchComment(comment.id, item => ({ ...item, reactions: result.reactions, my_reactions: result.my_reactions }));
    } catch (error) { if (alive.current) setActionError(errorMessage(error)); }
    finally { if (alive.current) setReactionBusy(null); }
  }
  async function togglePin(comment: Comment) {
    if (pinBusy !== null) return;
    setPinBusy(comment.id); setActionError(''); setNotice('');
    try {
      if (comment.is_pinned) {
        const updated = normalizeComment(await commentsApi.unpinComment(postId, comment.id));
        if (!alive.current) return;
        setPinned(null);
        setItems(old => insertRoot(old, { ...updated, is_pinned: false }));
        setNotice('Комментарий откреплён');
      } else {
        const previousPinned = pinned;
        const updated = normalizeComment(await commentsApi.pinComment(postId, comment.id));
        if (!alive.current) return;
        setItems(old => {
          const rest = old.filter(item => item.id !== updated.id);
          if (previousPinned && previousPinned.id !== updated.id) {
            return insertRoot(rest, { ...previousPinned, is_pinned: false });
          }
          return rest;
        });
        setPinned({ ...updated, is_pinned: true });
        setNotice('Комментарий закреплён');
      }
    } catch (error) { if (alive.current) setActionError(errorMessage(error)); }
    finally { if (alive.current) setPinBusy(null); }
  }
  function renderComment(comment: Comment, rootId: number, isReply: boolean) {
    const isOwner = !!user && user.id === comment.author.id;
    const editing = editingId === comment.id;
    const myReactions = comment.my_reactions ?? [];
    const replies = comment.replies ?? [];
    const showActions = isOwner || canModerate || (canPin && !isReply);
    return <article className={`comment-item${isReply ? ' comment-reply' : ''}${comment.is_pinned ? ' comment-item-pinned' : ''}`} key={comment.id}>
      <Link className="avatar comment-avatar" to={`/users/${comment.author.id}`} aria-label={`Профиль ${comment.author.username}`}><AvatarImage username={comment.author.username} url={comment.author.avatar_url}/></Link>
      <div className="comment-content"><header><Link className="comment-author" to={`/users/${comment.author.id}`}><strong>{comment.author.username}</strong></Link><time dateTime={comment.created_at} title={new Date(comment.created_at).toLocaleString('ru-RU')}>{formatRelativeTime(comment.created_at)}</time>
        {comment.is_pinned && <span className="comment-pinned-badge">Закреплён</span>}
        {showActions && <div className="comment-actions">
          {isOwner && <div className="comment-owner-actions">
            <button type="button" disabled={editBusy} onClick={() => startEdit(comment)}>Редактировать</button>
            <button type="button" className="comment-delete-button" disabled={editBusy}
              onClick={() => { setSelectedComment(null); setDeletingOwn(comment); }}>Удалить</button>
          </div>}
          {canPin && !isReply && <div className="comment-owner-actions">
            <button type="button" disabled={pinBusy === comment.id} onClick={() => void togglePin(comment)}>
              {comment.is_pinned ? 'Открепить' : 'Закрепить'}
            </button>
          </div>}
          {canModerate && <ContentActions className="comment-moderation-menu" label="Действия с комментарием">{choose =>
            <button type="button" className="post-danger-text" onClick={() => choose(() => setSelectedComment(comment))}>
              Удалить как модератор
            </button>
          }</ContentActions>}
        </div>}
      </header>
      {editing ? <form className="comment-edit-form" onSubmit={event => submitEdit(event, comment)}>
        <label className="sr-only" htmlFor={`comment-edit-${comment.id}`}>Редактировать комментарий</label>
        <textarea id={`comment-edit-${comment.id}`} rows={3} maxLength={3000} required disabled={editBusy}
          value={editText} onChange={event => { setEditText(event.target.value); setEditError(''); }}/>
        {editError && <p role="alert" className="error">{editError}</p>}
        <div className="comment-edit-actions"><small>{editText.length} / 3000</small>
          <button type="button" disabled={editBusy} onClick={cancelEdit}>Отмена</button>
          <button type="submit" className="velo-button" disabled={editBusy || !editText.trim()}>
            {editBusy ? 'Сохраняем…' : 'Сохранить'}
          </button>
        </div>
      </form> : <p>{comment.text}</p>}
      <div className="comment-footer">
        <div className="comment-reactions" role="group" aria-label="Реакции на комментарий">
          {REACTIONS.map(reaction => {
            const count = comment.reactions?.[reaction.key] ?? 0;
            const active = myReactions.includes(reaction.key);
            return <button type="button" key={reaction.key}
              className={`comment-reaction${active ? ' comment-reaction-active' : ''}`}
              aria-pressed={active} aria-label={`${reaction.label}: ${count}`}
              title={user ? reaction.label : 'Войдите, чтобы поставить реакцию'}
              disabled={!user || reactionBusy === comment.id}
              onClick={() => void toggleReaction(comment, reaction.key)}>
              <ReactionIcon reaction={reaction.key}/><span className="comment-reaction-count">{count}</span>
            </button>;
          })}
          {!authLoading && user && <button type="button" className="comment-reply-button"
            disabled={replyBusy} onClick={() => startReply(comment, rootId)}>Ответить</button>}
        </div>
        {!authLoading && !user && <span className="comment-reply-guest"><Link to="/login">Войдите</Link>, чтобы отвечать</span>}
      </div>
      {replyTo?.commentId === comment.id && <form className="comment-reply-form" onSubmit={event => submitReply(event, rootId)}>
        <label className="sr-only" htmlFor={`comment-reply-${comment.id}`}>Ответ на комментарий</label>
        <textarea id={`comment-reply-${comment.id}`} rows={2} maxLength={3000} required disabled={replyBusy}
          value={replyText} onChange={event => { setReplyText(event.target.value); setReplyError(''); }}
          placeholder={`Ответ пользователю ${comment.author.username}…`}/>
        {replyError && <p role="alert" className="error">{replyError}</p>}
        <div className="comment-edit-actions"><small>{replyText.length} / 3000</small>
          <button type="button" disabled={replyBusy} onClick={cancelReply}>Отмена</button>
          <button type="submit" className="velo-button" disabled={replyBusy || !replyText.trim()}>
            {replyBusy ? 'Отправляем…' : 'Отправить ответ'}
          </button>
        </div>
      </form>}
      {!isReply && !!replies.length && <div className="comment-replies">
        {replies.map(reply => renderComment(reply, comment.id, true))}
      </div>}
      </div>
    </article>;
  }
  const totalComments = countComments(items, pinned);
  return <section className="velo-card comments-panel" aria-labelledby="comments-heading">
    <div className="comments-heading"><h2 id="comments-heading">Комментарии</h2>
      {!!totalComments && <span className="comments-count" title="Количество загруженных комментариев" aria-label={`Загружено комментариев: ${totalComments}${next !== null ? ', есть ещё' : ''}`}>{totalComments}{next !== null ? '+' : ''}</span>}
    </div>
    <p className="subtitle">Обсудите маршрут и поделитесь опытом</p>
    {authLoading ? <p role="status">Проверка входа…</p> : user ?
      <form className="velo-form comment-composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="comment-text">Ваш комментарий</label>
        <textarea id="comment-text" rows={3} maxLength={3000} required disabled={sending}
          value={text} onChange={e => { setText(e.target.value); setNotice(''); }} placeholder="Напишите комментарий…"/>
        {sendError && <p role="alert" className="error">{sendError}</p>}
        <div className="comment-composer-actions"><small>{text.length} / 3000</small><button className="velo-button" type="submit" disabled={sending || !text.trim()}>{sending ? 'Отправляем…' : 'Отправить'}</button></div>
        {notice && <p role="status">{notice}</p>}
      </form> : <p className="comments-login"><Link to="/login">Войдите</Link>, чтобы оставить комментарий.</p>}
    {loadError && <p role="alert" className="error">{loadError} <button type="button" onClick={() => setRetry(n => n + 1)}>Повторить загрузку</button></p>}
    {actionError && <p role="alert" className="error">{actionError}</p>}
    <div className="comments-list">
      {pinned && renderComment(pinned, pinned.id, false)}
      {items.map(comment => renderComment(comment, comment.id, false))}
    </div>
    {canModerate && selectedComment && <ModerationDialog title="Удалить комментарий?" confirm="Удалить" destructive
      onSubmit={() => commentsApi.moderateComment(postId, selectedComment.id)}
      onSuccess={() => {
        removeTree(selectedComment);
        setNotice('Комментарий удалён');
      }}
      onClose={() => setSelectedComment(null)}>
      <blockquote className="moderation-quote">«{selectedComment.text}»</blockquote>
    </ModerationDialog>}
    {deletingOwn && <ModerationDialog title="Удалить комментарий?" confirm="Удалить" destructive
      onSubmit={() => commentsApi.deleteComment(postId, deletingOwn.id)}
      onSuccess={() => {
        removeTree(deletingOwn);
        setNotice('Комментарий удалён');
      }}
      onClose={() => setDeletingOwn(null)}>
      <blockquote className="moderation-quote">«{deletingOwn.text}»</blockquote>
    </ModerationDialog>}
    {loading && <p role="status">Загрузка комментариев…</p>}
    {!loading && !loadError && !items.length && !pinned && <p className="subtitle">Комментариев пока нет. Начните обсуждение!</p>}
    {next !== null && !loadError && <button type="button" className="velo-button secondary" disabled={loading} onClick={() => {if(next !== null) setCursor(next);}}>Загрузить ещё комментарии</button>}
  </section>;
}
