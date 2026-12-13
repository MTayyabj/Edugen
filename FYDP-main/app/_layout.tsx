import { useEffect, useState } from 'react';
import { Stack, useSegments } from 'expo-router';
import { ActivityIndicator, StyleSheet, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { useFrameworkReady } from '@/hooks/useFrameworkReady';
import { ThemeProvider } from '@/src/components/common/ThemeProvider';
import { useThemeStore } from '@/src/store/themeStore';
import { useAuthStore } from '@/src/store/authStore';

export default function RootLayout() {
  useFrameworkReady();
  const { theme } = useThemeStore();
  const segments = useSegments();
  const { isAuthenticated, isOnboardingComplete } = useAuthStore();
  const [authHydrated, setAuthHydrated] = useState(useAuthStore.persist.hasHydrated());
  const currentGroup = segments[0];
  const inAuthGroup = currentGroup === '(auth)';
  const inOnboardingGroup = currentGroup === '(onboarding)';
  const canAccessAuth = !authHydrated || !isAuthenticated;
  const canAccessOnboarding = !authHydrated || (isAuthenticated && !isOnboardingComplete);
  const canAccessMainApp = !authHydrated || (isAuthenticated && isOnboardingComplete);
  const currentRouteIsAllowed = authHydrated && Boolean(currentGroup) && (
    !isAuthenticated
      ? inAuthGroup
      : isOnboardingComplete
        ? !inAuthGroup && !inOnboardingGroup
        : inOnboardingGroup
  );

  useEffect(() => {
    const unsubscribe = useAuthStore.persist.onFinishHydration(() => setAuthHydrated(true));
    if (useAuthStore.persist.hasHydrated()) setAuthHydrated(true);
    return unsubscribe;
  }, []);

  return (
    <ThemeProvider>
      <StatusBar style={theme.isDark ? 'light' : 'dark'} />
      <Stack screenOptions={{ headerShown: false }}>
        <Stack.Protected guard={canAccessAuth}>
          <Stack.Screen name="(auth)" />
        </Stack.Protected>
        <Stack.Protected guard={canAccessOnboarding}>
          <Stack.Screen name="(onboarding)" />
        </Stack.Protected>
        <Stack.Protected guard={canAccessMainApp}>
          <Stack.Screen name="(tabs)" />
          <Stack.Screen name="lesson/[lessonId]" />
          <Stack.Screen name="test/[levelId]" />
          <Stack.Screen name="test-result" />
          <Stack.Screen name="friend/[userId]" />
          <Stack.Screen name="chatbot" />
          <Stack.Screen name="content-configuration" />
          <Stack.Screen name="settings" />
          <Stack.Screen name="edit-profile" />
          <Stack.Screen name="character-customize" />
        </Stack.Protected>
        <Stack.Screen name="+not-found" />
      </Stack>
      {!currentRouteIsAllowed && (
        <View style={[StyleSheet.absoluteFillObject, styles.hydrationCover, { backgroundColor: theme.colors.background }]}>
          <ActivityIndicator color={theme.colors.primary} />
        </View>
      )}
    </ThemeProvider>
  );
}

const styles = StyleSheet.create({
  hydrationCover: { alignItems: 'center', justifyContent: 'center', zIndex: 1 },
});
