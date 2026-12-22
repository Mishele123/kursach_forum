import { useEffect, useRef, useState } from 'react';
import { errorMessage, mediaUrl, postsApi } from '../../services/api';
import type { Post } from '../../types';

interface GalleryPhoto {
  id: number | null;
  url: string;
}

export default function Gallery({ post, compact = false, canDelete = false, onUpdate }: {
  post: Post;
  compact?: boolean;
  canDelete?: boolean;
  onUpdate?: (post: Post) => void;
}) {
  const photos: GalleryPhoto[] = post.photos?.length
    ? post.photos.map(photo => ({ id: photo.id, url: photo.url }))
    : post.photo_url ? [{ id: null, url: post.photo_url }] : [];
  const [index, setIndex] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  const pending = useRef(false);

  useEffect(() => {
    setIndex(current => Math.min(current, Math.max(photos.length - 1, 0)));
  }, [photos.length]);

  if (!photos.length) return null;
  const currentIndex = Math.min(index, photos.length - 1);
  const current = photos[currentIndex];
  const visible = compact ? photos.slice(0, 2) : photos;

  function open(photoIndex: number) {
    setIndex(photoIndex);
    setConfirming(false);
    setError('');
    dialog.current?.showModal();
  }
  function close() {
    if (!pending.current) dialog.current?.close();
  }
  async function removeCurrent() {
    if (current.id === null || pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      const updated = await postsApi.deletePhoto(post.id, current.id);
      setConfirming(false);
      if (!updated.photos?.length && !updated.photo_url) dialog.current?.close();
      onUpdate?.(updated);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  return <>
    <div className={`post-gallery ${compact ? 'compact-post-gallery' : ''}`}>
      {visible.map((photo, photoIndex) => <button type="button" key={photo.id ?? `${photo.url}-${photoIndex}`}
        aria-label={`Открыть фото ${photoIndex + 1} из ${photos.length}`} onClick={() => open(photoIndex)}>
        <img src={mediaUrl(photo.url)} alt={`${post.title} — фото ${photoIndex + 1}`} loading="lazy"/>
        {compact && photoIndex === 1 && photos.length > 2 && <span className="gallery-more">+{photos.length - 2}</span>}
      </button>)}
    </div>
    <dialog ref={dialog} className="photo-dialog" aria-label="Просмотр фотографий"
      onClick={event => { if (event.target === event.currentTarget && !pending.current) close(); }}
      onCancel={event => { if (pending.current) event.preventDefault(); }}
      onClose={() => { setConfirming(false); setError(''); }}>
      <button type="button" className="velo-button" disabled={busy} onClick={close}>Закрыть</button>
      <img src={mediaUrl(current.url)} alt={`${post.title} — фото ${currentIndex + 1}`}/>
      <div className="form-actions">
        <button type="button" disabled={busy || currentIndex === 0}
          onClick={() => { setConfirming(false); setError(''); setIndex(currentIndex - 1); }}>← Назад</button>
        <span>{currentIndex + 1} / {photos.length}</span>
        <button type="button" disabled={busy || currentIndex === photos.length - 1}
          onClick={() => { setConfirming(false); setError(''); setIndex(currentIndex + 1); }}>Далее →</button>
      </div>
      {canDelete && current.id !== null && onUpdate && <div className="gallery-photo-owner">
        {confirming ? <div className="gallery-delete-confirm" role="group" aria-label="Подтверждение удаления фото">
          <span>Удалить эту фотографию из публикации?</span>
          <div className="gallery-delete-actions">
            <button type="button" disabled={busy} onClick={() => setConfirming(false)}>Отмена</button>
            <button type="button" className="post-danger-button" disabled={busy} onClick={removeCurrent}>
              {busy ? 'Удаляем…' : 'Удалить фото'}
            </button>
          </div>
        </div> : <button type="button" className="gallery-delete-button" disabled={busy}
          onClick={() => { setError(''); setConfirming(true); }}>Удалить фото</button>}
      </div>}
      {error && <p className="error" role="alert">{error}</p>}
    </dialog>
  </>;
}
