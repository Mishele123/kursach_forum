import { useId, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import BikeImage from './common/BikeImage';
import PhotoPicker from './common/PhotoPicker';
import ModerationDialog from './common/ModerationDialog';
import { bikesApi, errorMessage } from '../services/api';
import type { Bike } from '../types';

export default function GarageBikeCard({ bike, onUpdated, onDeleted }: {
  bike: Bike;
  onUpdated: (bike: Bike) => void;
  onDeleted: (id: number) => void;
}) {
  const [photoEditing, setPhotoEditing] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [photoBusy, setPhotoBusy] = useState(false);
  const [photoError, setPhotoError] = useState('');
  const [editing, setEditing] = useState(false);
  const [brand, setBrand] = useState(bike.brand);
  const [model, setModel] = useState(bike.model);
  const [year, setYear] = useState(String(bike.year));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmDeletePhoto, setConfirmDeletePhoto] = useState(false);
  const photoPending = useRef(false);
  const detailsPending = useRef(false);
  const brandId = useId();
  const modelId = useId();
  const yearId = useId();
  const maxYear = Math.min(2200, new Date().getFullYear() + 1);

  function cancelPhoto() {
    if (!photoPending.current) {
      setPhotoEditing(false);
      setFiles([]);
      setPhotoError('');
    }
  }
  async function savePhoto() {
    if (photoPending.current || !files.length) return;
    photoPending.current = true;
    setPhotoBusy(true);
    setPhotoError('');
    setNotice('');
    try {
      const updated = await bikesApi.uploadPhoto(bike.id, files[0]);
      setFiles([]);
      setPhotoEditing(false);
      setNotice('Фото обновлено');
      onUpdated(updated);
    } catch (err) {
      setPhotoError(errorMessage(err));
    } finally {
      photoPending.current = false;
      setPhotoBusy(false);
    }
  }
  function startEdit() {
    if (detailsPending.current) return;
    setBrand(bike.brand);
    setModel(bike.model);
    setYear(String(bike.year));
    setError('');
    setNotice('');
    setPhotoEditing(false);
    setFiles([]);
    setPhotoError('');
    setEditing(true);
  }
  function cancelEdit() {
    if (!detailsPending.current) {
      setEditing(false);
      setError('');
    }
  }
  async function saveDetails(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (detailsPending.current) return;
    const nextBrand = brand.trim();
    const nextModel = model.trim();
    const nextYear = Number(year);
    if (!nextBrand || !nextModel) {
      setError('Введите бренд и модель велосипеда');
      return;
    }
    if (!Number.isInteger(nextYear) || nextYear < 1800 || nextYear > maxYear) {
      setError(`Укажите год выпуска от 1800 до ${maxYear}`);
      return;
    }
    detailsPending.current = true;
    setSaving(true);
    setError('');
    setNotice('');
    try {
      const updated = await bikesApi.updateBike(bike.id, { brand: nextBrand, model: nextModel, year: nextYear });
      setEditing(false);
      setNotice('Велосипед обновлён');
      onUpdated(updated);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      detailsPending.current = false;
      setSaving(false);
    }
  }

  return <article className="velo-card garage-bike-card">
    <div className="garage-bike-image"><BikeImage bike={bike} /></div>
    <div className="garage-bike-body">
      {editing ? <form className="garage-bike-edit" onSubmit={saveDetails}>
        <fieldset className="garage-bike-edit-fields" disabled={saving}>
          <label htmlFor={brandId}>Бренд<input id={brandId} name="brand" value={brand} maxLength={100} required autoFocus
            onChange={event => { setBrand(event.target.value); setError(''); }}/></label>
          <label htmlFor={modelId}>Модель<input id={modelId} name="model" value={model} maxLength={100} required
            onChange={event => { setModel(event.target.value); setError(''); }}/></label>
          <label htmlFor={yearId}>Год выпуска<input id={yearId} name="year" type="number" min={1800} max={maxYear} required
            value={year} onChange={event => { setYear(event.target.value); setError(''); }}/></label>
        </fieldset>
        {error && <p role="alert" className="error">{error}</p>}
        <div className="garage-edit-actions">
          <button type="submit" className="velo-button" disabled={saving}>{saving ? 'Сохраняем…' : 'Сохранить'}</button>
          <button type="button" className="garage-upload-cancel" disabled={saving} onClick={cancelEdit}>Отмена</button>
        </div>
      </form> : <>
        <div className="garage-bike-title"><h2>{bike.brand} {bike.model}</h2><span>{bike.year}<span className="sr-only"> · Год выпуска</span></span></div>
        <div className="garage-bike-actions">
          <button type="button" className="garage-bike-action" disabled={photoBusy} onClick={startEdit}>Редактировать</button>
          <button type="button" className="garage-bike-action garage-bike-delete" disabled={photoBusy}
            onClick={() => { setNotice(''); setConfirmDelete(true); }}>Удалить</button>
        </div>
        {notice && <p className="garage-bike-notice" role="status">{notice}</p>}
        <button type="button" className={`garage-photo-toggle ${!bike.photo_url ? 'garage-photo-add' : ''}`} aria-expanded={photoEditing} disabled={photoBusy} onClick={() => { if (photoEditing) cancelPhoto(); else { setPhotoEditing(true); setPhotoError(''); setNotice(''); } }}>
          <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8" cy="8" r="1.5"/><path d="m3 17 6-6 4 4 3-3 5 5"/></svg>{bike.photo_url ? 'Изменить фото' : '+ Добавить фото'}
        </button>
        {bike.photo_url && !photoEditing && <button type="button" className="garage-photo-remove" disabled={photoBusy}
          onClick={() => { setNotice(''); setConfirmDeletePhoto(true); }}>Удалить фото</button>}
        {photoEditing && <div className="garage-photo-editor"><PhotoPicker files={files} onChange={next => { setFiles(next); setPhotoError(''); }} disabled={photoBusy} maximum={1} />
          {photoError && <p role="alert" className="error">{photoError}</p>}
          <div className="garage-upload-actions"><button type="button" className="velo-button" disabled={photoBusy || !files.length} onClick={savePhoto}>{photoBusy ? 'Сохраняем…' : 'Сохранить фото'}</button><button type="button" className="garage-upload-cancel" disabled={photoBusy} onClick={cancelPhoto}>Отмена</button></div>
        </div>}
      </>}
    </div>
    {confirmDelete && <ModerationDialog title="Удалить велосипед?" confirm="Удалить" destructive
      onSubmit={() => bikesApi.deleteBike(bike.id)}
      onSuccess={() => onDeleted(bike.id)}
      onClose={() => setConfirmDelete(false)}>
      <p>Велосипед «{bike.brand} {bike.model}» и его фотография будут удалены из гаража.</p>
    </ModerationDialog>}
    {confirmDeletePhoto && <ModerationDialog title="Удалить фотографию велосипеда?" confirm="Удалить фото" destructive
      onSubmit={() => bikesApi.deletePhoto(bike.id)}
      onSuccess={() => {
        onUpdated({ ...bike, photo_url: null });
        setPhotoEditing(false);
        setFiles([]);
        setNotice('Фото удалено');
      }}
      onClose={() => setConfirmDeletePhoto(false)}>
      <p>Фотография велосипеда «{bike.brand} {bike.model}» будет удалена.</p>
    </ModerationDialog>}
  </article>;
}
