import { useState } from 'react';
import { useAuth } from '../context/AuthContext';
import type { Post } from '../types';
import { useParams, Link, useNavigate } from 'react-router-dom';
import { usePost } from '../hooks/usePost';
import PostCard from '../components/posts/PostCard';
import Comments from '../components/posts/Comments';
import { Loading } from '../components/common';

type PostChanges = Partial<Pick<Post, 'title' | 'text' | 'category' | 'place' | 'photo_url' | 'photos'>>;

export default function PostDetailPage() {
  const { id } = useParams();
  const { user } = useAuth();
  return <PostDetail key={`${id}:${user?.id ?? 'guest'}`} postId={Number(id)} />;
}

function PostDetail({ postId }: { postId: number }) {
  const navigate = useNavigate();
  const { post, isLoading, error } = usePost(postId);
  const [changes, setChanges] = useState<PostChanges>({});
  const shown = post ? { ...post, ...changes } : null;

  function updatePost({ title, text, category, place, photo_url, photos }: Post) {
    setChanges({ title, text, category, place, photo_url, photos });
  }

  return <section className="velo-page">
    <Link to="/feed">← Вернуться в ленту</Link>
    {isLoading ? <Loading /> : error || !shown ? <p role="alert">Публикация не найдена или недоступна.</p> : <>
      <PostCard post={shown} onUpdate={updatePost} onDelete={() => navigate('/feed', { replace: true })} />
      <Comments postId={shown.id} />
    </>}
  </section>;
}
