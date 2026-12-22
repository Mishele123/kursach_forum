import axios from 'axios';
import type { ModerationRole, PeoplePage, PeopleFilters, PublicProfile } from '../types';
import type { Comment, CommentReactionResponse, CommentsPage, User, CreateUserDto, LoginDto, UpdateUserDto, AuthResponse, Post, CreatePostDto, Bike, CreateBikeDto, FeedResponse } from '../types';
const baseURL = import.meta.env.VITE_API_URL || '/api';
const api = axios.create({ baseURL, withCredentials: true });
export const authApi = {
 register: async (data: CreateUserDto) => (await api.post<{username:string}>('/auth/register',data)).data,
 login: async (data: LoginDto) => (await api.post<AuthResponse>('/auth/login',data)).data,
 getCurrentUser: async () => (await api.get<User>('/auth/me')).data,
 updateProfile: async (data: UpdateUserDto) => (await api.patch<User>('/users/me',data)).data,
 updateUsername: async (username: string) => (await api.patch<User>('/users/me/username', {username})).data,
 changePassword: async (current_password: string, new_password: string) => { await api.put('/auth/password', {current_password, new_password}); },
 uploadAvatar: async (file: File) => { const form = new FormData(); form.append('file', file); return (await api.put<User>('/users/me/avatar', form)).data; },
 deleteAvatar: async () => { await api.delete('/users/me/avatar'); },
};
export const postsApi = {
 getPosts: async (limit=10, cursor?: string, filters: {q?: string; category?: string} = {}) => (await api.get<FeedResponse>('/posts',{params:{limit,cursor,...filters}})).data,
 setLike: async (id: number, enabled: boolean) => (await api.request<{like_count: number; liked_by_me: boolean}>({url: `/posts/${id}/like`, method: enabled ? 'PUT' : 'DELETE'})).data,
 createWithPhotos: async ({ title, text, category, place }: CreatePostDto, files: File[]) => {
   const form = new FormData();
   form.append('title', title);
   form.append('text', text);
   form.append('category', category);
   if (place) {
     form.append('place_latitude', String(place.latitude));
     form.append('place_longitude', String(place.longitude));
     if (place.name) form.append('place_name', place.name);
   }
   files.forEach(file => form.append('files', file));
   return (await api.post<Post>('/posts/with-photos', form)).data;
 },
 addPhotos: async (id: number, files: File[]) => { const form = new FormData(); files.forEach(file => form.append('files',file)); return (await api.post<Post>(`/posts/${id}/photos`,form)).data; },
 deletePhoto: async (postId: number, photoId: number) => (await api.delete<Post>(`/posts/${postId}/photos/${photoId}`)).data,
 getPost: async (id:number) => (await api.get<Post>(`/posts/${id}`)).data,
 createPost: async (data:CreatePostDto) => (await api.post<Post>('/posts',data)).data,
 updatePost: async (id: number, data: CreatePostDto) => (await api.put<Post>(`/posts/${id}`, data)).data,
 deletePost: async (id: number) => { await api.delete(`/posts/${id}`); },
 moderatePost: async (id: number) => { await api.delete(`/posts/${id}/moderation`); },
};
export const adminApi = {
 setRole: async (id: number, role: ModerationRole) =>
   (await api.put<{ id: number; username: string; role: ModerationRole }>(`/admin/users/${id}/role`, { role })).data,
};
export const bikesApi = {
 getMyBikes: async () => (await api.get<Bike[]>('/users/me/bikes')).data,
 createBike: async (data:CreateBikeDto) => (await api.post<Bike>('/users/me/bikes',data)).data,
 uploadPhoto: async (id: number, file: File) => { const form = new FormData(); form.append('file',file); return (await api.put<Bike>(`/users/me/bikes/${id}/photo`,form)).data; },
 deletePhoto: async (id: number) => { await api.delete(`/users/me/bikes/${id}/photo`); },
 updateBike: async (id: number, data: CreateBikeDto) => (await api.put<Bike>(`/users/me/bikes/${id}`, data)).data,
 deleteBike: async (id: number) => { await api.delete(`/users/me/bikes/${id}`); },
};
export const peopleApi = {
 search: async (filters: PeopleFilters, cursor?: number) => (await api.get<PeoplePage>('/users', {params: {...filters, cursor, limit: 12}})).data,
 profile: async (id: number) => (await api.get<PublicProfile>(`/users/${id}`)).data,
 posts: async (id: number, cursor?: string) => (await api.get<FeedResponse>(`/users/${id}/posts`, {params: {cursor, limit: 10}})).data,
};
export function mediaUrl(path:string):string {
 if (/^https?:\/\//i.test(baseURL)) return new URL(path,baseURL).href;
 return path;
}
export function errorMessage(error:unknown):string {
 if(axios.isAxiosError(error)) { const detail=error.response?.data?.detail;
 if(typeof detail==='string') return detail;
 if(Array.isArray(detail)) return detail.map(item=>item.msg).join('; ');
 }
 return 'Не удалось выполнить запрос. Проверьте подключение и попробуйте снова.';
}
export default api;

export const commentsApi = {
 getComments: async (postId: number, cursor?: number) => (await api.get<CommentsPage>(`/posts/${postId}/comments`, {params: {limit: 10, cursor}})).data,
 createComment: async (postId: number, text: string, parentId?: number) => (await api.post<Comment>(`/posts/${postId}/comments`, parentId ? {text, parent_id: parentId} : {text})).data,
 updateComment: async (postId: number, commentId: number, text: string) => (await api.put<Comment>(`/posts/${postId}/comments/${commentId}`, {text})).data,
 deleteComment: async (postId: number, commentId: number) => { await api.delete(`/posts/${postId}/comments/${commentId}`); },
 moderateComment: async (postId: number, id: number) => {
   await api.delete(`/posts/${postId}/comments/${id}/moderation`);
 },
 setReaction: async (postId: number, commentId: number, reaction: string) =>
   (await api.put<CommentReactionResponse>(`/posts/${postId}/comments/${commentId}/reactions/${reaction}`)).data,
 removeReaction: async (postId: number, commentId: number, reaction: string) =>
   (await api.delete<CommentReactionResponse>(`/posts/${postId}/comments/${commentId}/reactions/${reaction}`)).data,
 pinComment: async (postId: number, commentId: number) =>
   (await api.put<Comment>(`/posts/${postId}/comments/${commentId}/pin`)).data,
 unpinComment: async (postId: number, commentId: number) =>
   (await api.delete<Comment>(`/posts/${postId}/comments/${commentId}/pin`)).data,
};
