import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { router } from 'expo-router';
import { ArrowLeft, Check, ChevronRight, Circle, Sparkles } from 'lucide-react-native';
import { AppButton } from '../src/components/common/AppButton';
import { AppCard } from '../src/components/common/AppCard';
import { AppText } from '../src/components/common/AppText';
import { radius, spacing } from '../src/constants/typography';
import { userService } from '../src/services';
import { useAuthStore } from '../src/store/authStore';
import { useThemeStore } from '../src/store/themeStore';
import type { ContentGenerationConfig } from '../src/types/auth';

const proficiencyOptions = [
  { value: 'beginner', label: 'Beginner' },
  { value: 'intermediate', label: 'Intermediate' },
  { value: 'advanced', label: 'Advanced' },
] as const;

const applicationFieldOptions = [
  { value: 'computer-science', label: 'Computer Science' },
  { value: 'civil-engineering', label: 'Civil Engineering' },
  { value: 'electrical-engineering', label: 'Electrical Engineering' },
] as const;

const difficultyOptions = [
  { value: 'easy', label: 'Easy' },
  { value: 'medium', label: 'Medium' },
  { value: 'hard', label: 'Hard' },
] as const;

export default function ContentConfigurationScreen() {
  const { theme } = useThemeStore();
  const { user, updateUser } = useAuthStore();
  const [config, setConfig] = useState<Partial<ContentGenerationConfig>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [notice, setNotice] = useState('');

  useEffect(() => {
    let cancelled = false;
    const userId = user?.id;

    if (!userId) {
      setConfig({});
      setLoading(false);
      return () => { cancelled = true; };
    }

    const loadConfiguration = async () => {
      setLoading(true);
      setNotice('');
      try {
        const latestUser = await userService.getUser('me');
        if (cancelled) return;
        updateUser({ preferences: latestUser.preferences });
        setConfig(latestUser.preferences.contentGenerationConfig ?? {});
      } catch {
        if (cancelled) return;
        setConfig({});
        setNotice('Could not load your saved preferences. Choose your answers and try saving again.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    void loadConfiguration();
    return () => { cancelled = true; };
  }, [user?.id, updateUser]);

  const choose = <Key extends keyof ContentGenerationConfig>(key: Key, value: ContentGenerationConfig[Key]) => {
    setConfig((current) => ({ ...current, [key]: value }));
    setSaved(false);
    setNotice('');
  };

  const handleSave = async () => {
    if (!user || !isConfigComplete(config)) return;
    setSaving(true);
    setNotice('');
    try {
      const contentGenerationConfig = config as ContentGenerationConfig;
      const updatedUser = await userService.updatePreferences(user.id, { contentGenerationConfig });
      updateUser({ preferences: updatedUser.preferences });
      setConfig(updatedUser.preferences.contentGenerationConfig ?? contentGenerationConfig);
      setSaved(true);
    } catch {
      setSaved(false);
      setNotice('Could not save your configuration. Check your connection and try again.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <SafeAreaView style={[styles.container, { backgroundColor: theme.colors.background }]}>
      <View style={styles.topBar}>
        <TouchableOpacity
          onPress={() => (router.canGoBack() ? router.back() : router.replace('/(tabs)'))}
          activeOpacity={0.7}
          accessibilityRole="button"
          accessibilityLabel="Go back"
        >
          <ArrowLeft size={24} color={theme.colors.text} />
        </TouchableOpacity>
        <AppText variant="headingS">Content Generation</AppText>
        <View style={{ width: 24 }} />
      </View>

      <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={styles.scrollContent}>
        <View style={styles.intro}>
          <View style={[styles.introIcon, { backgroundColor: theme.colors.primaryLight }]}>
            <Sparkles size={24} color={theme.colors.primary} />
          </View>
          <AppText variant="headingL" style={{ marginTop: spacing.md }}>Personalize your content</AppText>
          <AppText variant="bodySmall" style={{ color: theme.colors.textSecondary, marginTop: spacing.xs }}>
            Choose your English level, application field, and preferred difficulty.
          </AppText>
        </View>

        {loading ? (
          <View style={styles.loadingState}>
            <ActivityIndicator color={theme.colors.primary} />
            <AppText variant="bodySmall" style={{ color: theme.colors.textSecondary, marginTop: spacing.sm }}>
              Loading your saved configuration...
            </AppText>
          </View>
        ) : (
          <>
            <SelectionGroup
              title="English proficiency"
              options={proficiencyOptions}
              value={config.englishProficiency}
              onChange={(value) => choose('englishProficiency', value)}
            />
            <SelectionGroup
              title="Application field"
              options={applicationFieldOptions}
              value={config.applicationField}
              onChange={(value) => choose('applicationField', value)}
            />
            <SelectionGroup
              title="Difficulty"
              options={difficultyOptions}
              value={config.difficulty}
              onChange={(value) => choose('difficulty', value)}
            />

            {notice ? (
              <AppText variant="bodySmall" style={{ color: theme.colors.error, marginTop: spacing.sm }}>
                {notice}
              </AppText>
            ) : null}

            <AppButton
              title={saving ? 'Saving...' : saved ? 'Saved to your account' : 'Save configuration'}
              onPress={handleSave}
              disabled={!isConfigComplete(config) || !user}
              loading={saving}
              fullWidth
              size="lg"
              icon={saved && !saving ? <Check size={20} color="#FFFFFF" /> : undefined}
              style={{ marginTop: spacing.xl }}
            />
          </>
        )}
        <View style={{ height: spacing.xxl }} />
      </ScrollView>
    </SafeAreaView>
  );
}

type Option<Value extends string> = { value: Value; label: string };

function isConfigComplete(config: Partial<ContentGenerationConfig>): config is ContentGenerationConfig {
  return Boolean(config.englishProficiency && config.applicationField && config.difficulty);
}

function SelectionGroup<Value extends string>({
  title,
  options,
  value,
  onChange,
}: {
  title: string;
  options: readonly Option<Value>[];
  value: Value | undefined;
  onChange: (value: Value) => void;
}) {
  const { theme } = useThemeStore();

  return (
    <AppCard padding="md" style={styles.groupCard}>
      <AppText variant="headingS" style={{ marginBottom: spacing.md }}>{title}</AppText>
      <View style={styles.options}>
        {options.map((option) => {
          const selected = value === option.value;
          return (
            <TouchableOpacity
              key={option.value}
              onPress={() => onChange(option.value)}
              activeOpacity={0.7}
              accessibilityRole="radio"
              accessibilityState={{ checked: selected }}
              style={[
                styles.option,
                {
                  backgroundColor: selected
                    ? theme.isDark ? theme.colors.primaryDark : theme.colors.primaryLight
                    : theme.colors.surface,
                  borderColor: selected ? theme.colors.primary : theme.colors.border,
                },
              ]}
            >
              {selected ? (
                <View style={[styles.selectedIndicator, { backgroundColor: theme.colors.primary }]}>
                  <Check size={12} color="#FFFFFF" />
                </View>
              ) : (
                <Circle size={18} color={theme.colors.textMuted} />
              )}
              <AppText
                variant="bodySmall"
                style={{ color: selected && !theme.isDark ? theme.colors.primaryDark : theme.colors.text, flexShrink: 1 }}
              >
                {option.label}
              </AppText>
              {selected && <ChevronRight size={16} color={theme.colors.primary} />}
            </TouchableOpacity>
          );
        })}
      </View>
    </AppCard>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  topBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: spacing.xxl, paddingVertical: spacing.md },
  scrollContent: { paddingHorizontal: spacing.xxl, paddingBottom: spacing.xxl },
  intro: { marginTop: spacing.lg, marginBottom: spacing.xl },
  introIcon: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center' },
  groupCard: { marginBottom: spacing.md },
  options: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  option: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, paddingHorizontal: spacing.md, paddingVertical: spacing.sm, minHeight: 44, borderWidth: 1, borderRadius: radius.md, maxWidth: '100%' },
  selectedIndicator: { width: 18, height: 18, borderRadius: 9, alignItems: 'center', justifyContent: 'center' },
  loadingState: { alignItems: 'center', paddingVertical: spacing.xxxl },
});
