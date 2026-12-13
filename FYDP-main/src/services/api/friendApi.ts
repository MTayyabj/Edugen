import { apiClient } from './client';
import { FriendService, Friend, FriendRequest } from '../../types/friend';
import { User } from '../../types/auth';

function publicUser(data: any): User {
  return { ...data, email: '', preferences: { learningTopics: ['mathematics'], currentLevel: 'beginner', dailyGoalMinutes: 10, contentDifficulty: 'medium', notificationsEnabled: false, soundEnabled: false, animationsEnabled: false, profileVisibility: 'public', friendRequestsEnabled: true, showOnlineStatus: false }, longestStreak: data.streak ?? 0, friendsCount: data.friendsCount ?? 0, createdAt: data.createdAt } as User;
}

export const friendApi: FriendService = {
  async getFriends() { const { data } = await apiClient.get('/friends'); return data.map((row: any) => ({ ...row, user: publicUser(row.user) })) as Friend[]; },
  async getFriendRequests() { const { data } = await apiClient.get('/friends/requests'); return data.map((row: any) => ({ ...row, fromUser: publicUser(row.fromUser) })) as FriendRequest[]; },
  async sendFriendRequest(userId) { await apiClient.post('/friends/requests', { userId }); },
  async acceptFriendRequest(requestId) { await apiClient.post(`/friends/requests/${requestId}/accept`); },
  async rejectFriendRequest(requestId) { await apiClient.post(`/friends/requests/${requestId}/reject`); },
  async removeFriend(friendId) { await apiClient.delete(`/friends/${friendId}`); },
  async searchUsers(query) { const { data } = await apiClient.get('/friends/search', { params: { q: query } }); return data.map(publicUser); },
  async getSocialFriends() { return []; },
};
