import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { User, SignupData } from '../types/auth';
import { authService } from '../services';
import { clearTokens, saveTokens } from '../services/api/tokenStorage';

interface AuthState {
  user: User | null;
  accessToken: string | null;
  refreshToken: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  isOnboardingComplete: boolean;
  error: string | null;

  login: (email: string, password: string) => Promise<void>;
  signup: (data: SignupData) => Promise<void>;
  loginWithGoogle: (idToken: string) => Promise<boolean>;
  logout: () => Promise<void>;
  setOnboardingComplete: (complete: boolean) => void;
  updateUser: (updates: Partial<User>) => void;
  clearError: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      user: null,
      accessToken: null,
      refreshToken: null,
      isAuthenticated: false,
      isLoading: false,
      isOnboardingComplete: false,
      error: null,

      login: async (email, password) => {
        set({ isLoading: true, error: null });
        try {
          const session = await authService.login(email, password);
          await saveTokens({ accessToken: session.accessToken, refreshToken: session.refreshToken });
          set({
            user: session.user,
            accessToken: session.accessToken,
            refreshToken: session.refreshToken,
            isAuthenticated: true,
            isOnboardingComplete: true,
            isLoading: false,
          });
        } catch (err: unknown) {
          const message = (err as { message?: string })?.message || 'Login failed.';
          set({ isLoading: false, error: message });
          throw err;
        }
      },

      signup: async (data) => {
        set({ isLoading: true, error: null });
        try {
          const session = await authService.signup(data);
          await saveTokens({ accessToken: session.accessToken, refreshToken: session.refreshToken });
          set({
            user: session.user,
            accessToken: session.accessToken,
            refreshToken: session.refreshToken,
            isAuthenticated: true,
            isOnboardingComplete: false,
            isLoading: false,
          });
        } catch (err: unknown) {
          const message = (err as { message?: string })?.message || 'Signup failed.';
          set({ isLoading: false, error: message });
          throw err;
        }
      },

      loginWithGoogle: async (idToken) => {
        set({ isLoading: true, error: null });
        try {
          const session = await authService.loginWithGoogle(idToken);
          await saveTokens({ accessToken: session.accessToken, refreshToken: session.refreshToken });
          set({
            user: session.user,
            accessToken: session.accessToken,
            refreshToken: session.refreshToken,
            isAuthenticated: true,
            isOnboardingComplete: !session.isNewUser,
            isLoading: false,
          });
          return Boolean(session.isNewUser);
        } catch (err: unknown) {
          const message = (err as { message?: string })?.message || 'Google login failed.';
          set({ isLoading: false, error: message });
          throw err;
        }
      },

      logout: async () => {
        set({ isLoading: true });
        await authService.logout();
        await clearTokens();
        set({
          user: null,
          accessToken: null,
          refreshToken: null,
          isAuthenticated: false,
          isOnboardingComplete: false,
          isLoading: false,
        });
      },

      setOnboardingComplete: (complete) => set({ isOnboardingComplete: complete }),
      updateUser: (updates) =>
        set((state) => (state.user ? { user: { ...state.user, ...updates } } : {})),
      clearError: () => set({ error: null }),
    }),
    {
      name: 'auth-storage',
      version: 1,
      // Old mock sessions are deliberately discarded when moving to real API credentials.
      migrate: () => ({ user: null, accessToken: null, refreshToken: null, isAuthenticated: false, isOnboardingComplete: false }),
      storage: createJSONStorage(() => AsyncStorage),
      partialize: (state) => ({
        user: state.user,
        isAuthenticated: state.isAuthenticated,
        isOnboardingComplete: state.isOnboardingComplete,
      }),
    }
  )
);
