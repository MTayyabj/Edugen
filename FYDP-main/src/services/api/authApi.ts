import { apiClient } from './client';
import { clearTokens, getTokens, saveTokens } from './tokenStorage';
import { AuthService, AuthSession, SignupData, User } from '../../types/auth';
import { mapUser } from './mappers';

export const authApi: AuthService = {
  async login(email, password): Promise<AuthSession> {
    const { data } = await apiClient.post('/auth/login', { email, password });
    await saveTokens({ accessToken: data.accessToken, refreshToken: data.refreshToken });
    return { ...data, user: mapUser(data.user) };
  },
  async signup(input: SignupData): Promise<AuthSession> {
    const { data } = await apiClient.post('/auth/register', { email: input.email, username: input.username, fullName: input.fullName, password: input.password });
    await saveTokens({ accessToken: data.accessToken, refreshToken: data.refreshToken });
    return { ...data, user: mapUser(data.user) };
  },
  async verifyEmail(_token) { throw new Error('Email verification provider is not configured.'); },
  async resendVerificationEmail(_email) { throw new Error('Email delivery is not configured.'); },
  async forgotPassword(_email) { throw new Error('Password reset email delivery is not configured.'); },
  async resetPassword(_token, _password) { throw new Error('Password reset callback is not configured.'); },
  async loginWithGoogle(idToken: string): Promise<AuthSession> {
    const { data } = await apiClient.post('/auth/google', { idToken });
    await saveTokens({ accessToken: data.accessToken, refreshToken: data.refreshToken });
    return { ...data, user: mapUser(data.user) };
  },
  async logout() {
    const tokens = await getTokens();
    try {
      if (tokens?.refreshToken) await apiClient.post('/auth/logout', { refreshToken: tokens.refreshToken });
    } catch {
      // Local logout still completes if the network is unavailable or the access token expired.
    } finally { await clearTokens(); }
  },
  async getCurrentUser() {
    try {
      const { data } = await apiClient.get('/users/me');
      return mapUser(data);
    } catch { return null; }
  },
};
