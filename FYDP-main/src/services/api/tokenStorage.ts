import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';

const KEY = 'edugen-auth-tokens';

export interface StoredTokens { accessToken: string; refreshToken: string }

async function read(): Promise<string | null> {
  if (Platform.OS === 'web') return typeof window === 'undefined' ? null : window.sessionStorage.getItem(KEY);
  return SecureStore.getItemAsync(KEY);
}

async function write(value: string | null): Promise<void> {
  if (Platform.OS === 'web') {
    if (typeof window !== 'undefined') value === null ? window.sessionStorage.removeItem(KEY) : window.sessionStorage.setItem(KEY, value);
    return;
  }
  if (value === null) await SecureStore.deleteItemAsync(KEY);
  else await SecureStore.setItemAsync(KEY, value);
}

export async function getTokens(): Promise<StoredTokens | null> {
  const raw = await read();
  return raw ? JSON.parse(raw) as StoredTokens : null;
}

export async function saveTokens(tokens: StoredTokens): Promise<void> {
  await write(JSON.stringify(tokens));
}

export async function clearTokens(): Promise<void> {
  await write(null);
}
