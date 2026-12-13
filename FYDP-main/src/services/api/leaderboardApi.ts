import { apiClient } from './client';
import { LeaderboardEntry, LeaderboardService } from '../../types/leaderboard';
import { User } from '../../types/auth';

export const leaderboardApi: LeaderboardService = {
  async getLeaderboard(tab) {
    const { data } = await apiClient.get('/leaderboard', { params: { tab } });
    return data.map((entry: any) => ({ ...entry, user: { ...entry.user, email: '', preferences: {}, longestStreak: entry.user.streak, friendsCount: 0 } as User })) as LeaderboardEntry[];
  },
};
