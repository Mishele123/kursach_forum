export interface PublicUser { id: number; username: string; avatar_url: string | null; city: string | null; discipline: string | null; interests: string[]; }
export type ModerationRole = 'user' | 'moderator';
export type UserRole = ModerationRole | 'admin';
export interface User extends PublicUser { email: string | null; bio: string | null; created_at: string; role?: UserRole; }
export interface PublicProfile extends PublicUser { bikes: Bike[]; }
export interface PeoplePage { items: PublicUser[]; next_cursor: number | null; }
export interface PeopleFilters { city?: string; discipline?: string; brand?: string; model?: string; }
export interface CreateUserDto { email: string; username: string; password: string; }
export interface LoginDto { email: string; password: string; remember_me?: boolean; }
export interface UpdateUserDto { city?: string | null; discipline?: string | null; interests?: string[]; bio?: string | null; }
export type PostCategory = 'maintenance' | 'upgrade' | 'route' | 'tricks';
export interface Author { id: number; username: string; avatar_url: string | null; }
export interface PostPlace { latitude: number; longitude: number; name?: string | null; }
export interface Post { id: number; title: string; text: string; category: PostCategory; photo_url: string | null; photos: {id: number; url: string}[]; like_count: number; liked_by_me: boolean; author: Author; created_at: string; place?: PostPlace | null; }
export interface FeedResponse { items: Post[]; next_cursor: string | null; }
export interface CreatePostDto { title: string; text: string; category: PostCategory; place?: PostPlace | null; }
export interface Bike { id: number; brand: string; model: string; year: number; photo_url: string | null; }
export interface CreateBikeDto { brand: string; model: string; year: number; }
export interface AuthResponse { username: string; }

export type CommentReaction = 'like' | 'heart' | 'fire' | 'laugh';
export interface Comment {
  id: number; post_id: number; parent_id?: number | null; author: Author; text: string; created_at: string;
  is_pinned?: boolean; reactions?: Record<CommentReaction, number>; my_reactions?: CommentReaction[];
  replies?: Comment[];
}
export interface CommentReactionResponse { comment_id: number; reactions: Record<CommentReaction, number>; my_reactions: CommentReaction[]; }
export interface CommentsPage { items: Comment[]; pinned?: Comment | null; next_cursor: number | null; }
