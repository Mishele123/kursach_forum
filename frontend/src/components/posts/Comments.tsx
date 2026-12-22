import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { commentsApi, errorMessage } from '../../services/api';
import { formatRelativeTime } from '../../utils/helpers';
import AvatarImage from '../common/AvatarImage';
import ContentActions from '../common/ContentActions';
import ModerationDialog from '../common/ModerationDialog';
import type { Comment } from '../../types';

export default function Comments({ postId }: { postId: number }) {
  const { user, isLoading: authLoading } = useAuth();
  const [items, setItems] = useState<Comment[]>([]);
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
  const editPending = useRef(false);
  const canModerate = !authLoading && (user?.role === 'moderator' || user?.role === 'admin');
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    let active = true;
    setLoading(true); setLoadError('');
    void commentsApi.getComments(postId, cursor).then(page => {
      if (!active) return;
      setItems(old => [...old, ...page.items.filter(c => !old.some(existing => existing.id === c.id))].sort((a, b) => b.id - a.id));
      setNext(page.next_cursor);
    }).catch(error => { if (active) setLoadError(errorMessage(error)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [postId, cursor, retry]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (sending || !text.trim()) return;
    setSending(true); setSendError(''); setNotice('');
    try {
      const comment = await commentsApi.createComment(postId, text.trim());
      if (!alive.current) return;
      setItems(old => [comment, ...old.filter(c => c.id !== comment.id)]);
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
      setItems(old => old.map(item => item.id === updated.id ? updated : item));
      setEditingId(null); setEditText('');
      setNotice('Комментарий обновлён');
    } catch (error) { if (alive.current) setEditError(errorMessage(error)); }
    finally { editPending.current = false; if (alive.current) setEditBusy(false); }
  }
  return <section className="velo-card comments-panel" aria-labelledby="comments-heading">
    <div className="comments-heading"><h2 id="comments-heading">Комментарии</h2>
      {!!items.length && <span className="comments-count" title="Количество загруженных комментариев" aria-label={`Загружено комментариев: ${items.length}${next !== null ? ', есть ещё' : ''}`}>{items.length}{next !== null ? '+' : ''}</span>}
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
    <div className="comments-list">{items.map(comment => {
      const isOwner = !!user && user.id === comment.author.id;
      const editing = editingId === comment.id;
      return <article className="comment-item" key={comment.id}>
        <Link className="avatar comment-avatar" to={`/users/${comment.author.id}`} aria-label={`Профиль ${comment.author.username}`}><AvatarImage username={comment.author.username} url={comment.author.avatar_url}/></Link>
        <div className="comment-content"><header><Link className="comment-author" to={`/users/${comment.author.id}`}><strong>{comment.author.username}</strong></Link><time dateTime={comment.created_at} title={new Date(comment.created_at).toLocaleString('ru-RU')}>{formatRelativeTime(comment.created_at)}</time>
          {(isOwner || canModerate) && <div className="comment-actions">
            {isOwner && <div className="comment-owner-actions">
              <button type="button" disabled={editBusy} onClick={() => startEdit(comment)}>Редактировать</button>
              <button type="button" className="comment-delete-button" disabled={editBusy}
                onClick={() => { setSelectedComment(null); setDeletingOwn(comment); }}>Удалить</button>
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
        </div>
      </article>;
    })}</div>
    {canModerate && selectedComment && <ModerationDialog title="Удалить комментарий?" confirm="Удалить" destructive
      onSubmit={() => commentsApi.moderateComment(postId, selectedComment.id)}
      onSuccess={() => {
        setItems(old => old.filter(item => item.id !== selectedComment.id));
        if (editingId === selectedComment.id) { setEditingId(null); setEditText(''); setEditError(''); }
        setNotice('Комментарий удалён');
      }}
      onClose={() => setSelectedComment(null)}>
      <blockquote className="moderation-quote">«{selectedComment.text}»</blockquote>
    </ModerationDialog>}
    {deletingOwn && <ModerationDialog title="Удалить комментарий?" confirm="Удалить" destructive
      onSubmit={() => commentsApi.deleteComment(postId, deletingOwn.id)}
      onSuccess={() => {
        setItems(old => old.filter(item => item.id !== deletingOwn.id));
        if (editingId === deletingOwn.id) { setEditingId(null); setEditText(''); setEditError(''); }
        setNotice('Комментарий удалён');
      }}
      onClose={() => setDeletingOwn(null)}>
      <blockquote className="moderation-quote">«{deletingOwn.text}»</blockquote>
    </ModerationDialog>}
    {loading && <p role="status">Загрузка комментариев…</p>}
    {!loading && !loadError && !items.length && <p className="subtitle">Комментариев пока нет. Начните обсуждение!</p>}
    {next !== null && !loadError && <button type="button" className="velo-button secondary" disabled={loading} onClick={() => {if(next !== null) setCursor(next);}}>Загрузить ещё комментарии</button>}
  </section>;
}
