import axios from 'axios';
import { config } from '../../constants/config';
import { clearTokens, getTokens, saveTokens } from './tokenStorage';

export const apiClient = axios.create({
  baseURL: config.apiBaseUrl,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.request.use(
  async (reqConfig) => {
    const tokens = await getTokens();
    if (tokens?.accessToken && !reqConfig.url?.startsWith('/auth/')) {
      reqConfig.headers.Authorization = `Bearer ${tokens.accessToken}`;
    }
    return reqConfig;
  },
  (error) => Promise.reject(error)
);

let refreshRequest: Promise<string | null> | null = null;

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config;
    if (error.response?.status === 401 && original && !original._retried && !original.url?.startsWith('/auth/')) {
      original._retried = true;
      if (!refreshRequest) {
        refreshRequest = (async () => {
          const tokens = await getTokens();
          if (!tokens?.refreshToken) return null;
          try {
            const response = await axios.post(`${config.apiBaseUrl}/auth/refresh`, { refreshToken: tokens.refreshToken }, { timeout: 10000 });
            await saveTokens({ accessToken: response.data.accessToken, refreshToken: response.data.refreshToken });
            return response.data.accessToken as string;
          } catch {
            await clearTokens();
            return null;
          }
        })();
      }
      const accessToken = await refreshRequest;
      refreshRequest = null;
      if (accessToken) {
        original.headers.Authorization = `Bearer ${accessToken}`;
        return apiClient(original);
      }
    }
    const normalizedError = {
      success: false,
      message: error.response?.data?.message || error.response?.data?.detail || 'Something went wrong. Please try again.',
      code: error.response?.data?.code || 'UNKNOWN_ERROR',
      status: error.response?.status || 0,
    };
    return Promise.reject(normalizedError);
  }
);
