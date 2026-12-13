import { User } from '../../types/auth';

export function mapUser(data: any): User {
  const prefs = data.preferences ?? {};
  return {
    ...data,
    email: data.email ?? '',
    preferences: {
      ...prefs,
      profileVisibility: data.profileVisibility ?? prefs.profileVisibility ?? 'public',
      friendRequestsEnabled: data.friendRequestsEnabled ?? prefs.friendRequestsEnabled ?? true,
      showOnlineStatus: data.showOnlineStatus ?? prefs.showOnlineStatus ?? true,
    },
    level: Math.max(1, Math.floor((data.xp ?? 0) / 200) + 1),
    friendsCount: data.friendsCount ?? 0,
    isOnline: false,
  } as User;
}
