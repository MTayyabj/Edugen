import { apiClient } from './client';
import { UserPreferences } from '../../types/auth';
import { Achievement, UserService, UserStats } from '../../types/user';
import { mapUser } from './mappers';

export const userApi: UserService = {
  async getUser(userId) { const { data } = await apiClient.get(userId === 'me' ? '/users/me' : `/users/${userId}`); return mapUser(data); },
  async updateUser(_id, updates) { const { data } = await apiClient.patch('/users/me', updates); return mapUser(data); },
  async updatePreferences(_id, preferences: Partial<UserPreferences>) { const { data } = await apiClient.patch('/users/me', { preferences }); return mapUser(data); },
  async getAchievements() { const { data } = await apiClient.get('/users/me/achievements'); return data as Achievement[]; },
  async getStats(userId) { const { data } = await apiClient.get(userId === 'me' ? '/users/me/stats' : `/users/${userId}/stats`); return data as UserStats; },
};
