import { useCallback, useState } from 'react';
import { Platform } from 'react-native';
import * as AuthSession from 'expo-auth-session';
import * as Google from 'expo-auth-session/providers/google';
import * as WebBrowser from 'expo-web-browser';
import { GoogleSignin } from '@react-native-google-signin/google-signin';
import { useAuthStore } from '../store/authStore';

WebBrowser.maybeCompleteAuthSession();

const webClientId = process.env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID;
const iosClientId = process.env.EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID;
const androidClientId = process.env.EXPO_PUBLIC_GOOGLE_ANDROID_CLIENT_ID;

if (Platform.OS !== 'web' && webClientId) {
  GoogleSignin.configure({ webClientId, iosClientId });
}

function getPlatformClientId() {
  if (Platform.OS === 'ios') return webClientId && iosClientId;
  if (Platform.OS === 'android') return webClientId && androidClientId;
  return webClientId;
}

export function useGoogleSignIn() {
  const loginWithGoogle = useAuthStore((state) => state.loginWithGoogle);
  const [isGoogleLoading, setIsGoogleLoading] = useState(false);
  const [request, , promptAsync] = Google.useAuthRequest({
    iosClientId,
    androidClientId,
    webClientId,
    clientId: webClientId || 'google-client-not-configured',
    redirectUri: AuthSession.makeRedirectUri({ scheme: 'myapp', path: 'oauthredirect' }),
    responseType: AuthSession.ResponseType.IdToken,
    scopes: ['openid', 'profile', 'email'],
    selectAccount: true,
  });

  const signInWithGoogle = useCallback(async (): Promise<boolean | null> => {
    if (isGoogleLoading) return null;
    setIsGoogleLoading(true);
    try {
      if (!getPlatformClientId()) {
        throw new Error('Google sign-in is not configured for this platform. Add its OAuth client ID to the frontend .env file.');
      }
      if (Platform.OS !== 'web') {
        if (Platform.OS === 'android') await GoogleSignin.hasPlayServices();
        const result = await GoogleSignin.signIn();
        if (result.type === 'cancelled') return null;
        const idToken = result.data.idToken;
        if (!idToken) throw new Error('Google did not return an ID token. Check the Web OAuth client configuration.');
        return await loginWithGoogle(idToken);
      }

      if (!request) {
        throw new Error('Google sign-in is still loading. Please try again in a moment.');
      }

      const result = await promptAsync();
      if (result.type === 'cancel' || result.type === 'dismiss') return null;
      if (result.type !== 'success') {
        const errorDescription = 'params' in result ? result.params?.error_description : undefined;
        throw new Error(errorDescription || 'Google could not complete sign-in. Please try again.');
      }

      const idToken = result.params.id_token ?? result.authentication?.idToken;
      if (!idToken) throw new Error('Google did not return an ID token. Check your Web OAuth client configuration.');
      return await loginWithGoogle(idToken);
    } finally {
      setIsGoogleLoading(false);
    }
  }, [isGoogleLoading, loginWithGoogle, promptAsync, request]);

  return { request, signInWithGoogle, isGoogleConfigured: Boolean(getPlatformClientId()), isGoogleLoading };
}
