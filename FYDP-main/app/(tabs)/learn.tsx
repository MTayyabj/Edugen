import { useEffect, useState, useCallback } from 'react';
import { View, StyleSheet, ScrollView, TouchableOpacity, RefreshControl } from 'react-native';
import { router } from 'expo-router';
import { useThemeStore } from '../../src/store/themeStore';
import { useLearningStore } from '../../src/store/learningStore';
import { useAuthStore } from '../../src/store/authStore';
import { AppText } from '../../src/components/common/AppText';
import { AppCard } from '../../src/components/common/AppCard';
import { ProgressBar } from '../../src/components/common/ProgressBar';
import { StateView } from '../../src/components/common/StateView';
import { Skeleton } from '../../src/components/common/Skeleton';
import { AppInput } from '../../src/components/common/AppInput';
import { spacing, radius, shadows } from '../../src/constants/typography';
import { courseService } from '../../src/services';
import { Course } from '../../src/types/course';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Calculator, ChevronRight, Search, Shapes, Triangle, TrendingUp, ChartNoAxesCombined, X } from 'lucide-react-native';

const iconMap: Record<string, typeof Calculator> = {
  Calculator, Shapes, Triangle, TrendingUp, ChartNoAxesCombined,
};

export default function LearnScreen() {
  const { theme } = useThemeStore();
  const { courses, setCourses, setCurrentCourse, isLoadingCourses, setLoadingCourses } = useLearningStore();
  const { user } = useAuthStore();
  const [refreshing, setRefreshing] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');

  const loadCourses = useCallback(async () => {
    setLoadingCourses(true);
    try {
      const data = await courseService.getCourses();
      setCourses(data);
    } catch {
      // show error state
    }
    setLoadingCourses(false);
  }, [setCourses, setLoadingCourses]);

  useEffect(() => {
    if (courses.length === 0) loadCourses();
  }, [courses.length, loadCourses]);

  const onRefresh = async () => {
    setRefreshing(true);
    await loadCourses();
    setRefreshing(false);
  };

  const handleCoursePress = (course: Course) => {
    setCurrentCourse(course);
    router.push({ pathname: '/(tabs)/learn/[courseId]', params: { courseId: course.id } });
  };

  const normalizedQuery = searchQuery.trim().toLocaleLowerCase();
  const filteredCourses = normalizedQuery
    ? courses.filter((course) => {
        const searchableText = [
          course.title,
          course.description,
          ...course.levels.flatMap((level) => [level.title, level.description]),
        ].join(' ').toLocaleLowerCase();
        return searchableText.includes(normalizedQuery);
      })
    : courses;

  if (isLoadingCourses && courses.length === 0) {
    return (
      <SafeAreaView style={[styles.container, { backgroundColor: theme.colors.background }]}>
        <View style={styles.header}>
          <AppText variant="headingL">Mathematics</AppText>
        </View>
        <View style={{ paddingHorizontal: spacing.xxl, gap: spacing.lg }}>
          {[1, 2, 3].map((i) => (
            <View key={i}>
              <Skeleton width="100%" height={120} radius={radius.lg} />
            </View>
          ))}
        </View>
      </SafeAreaView>
    );
  }

  if (courses.length === 0) {
    return (
      <SafeAreaView style={[styles.container, { backgroundColor: theme.colors.background }]}>
        <StateView
          type="empty"
          character={user?.character}
          title="No courses yet"
          message="Start your learning journey by exploring available courses."
        />
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={[styles.container, { backgroundColor: theme.colors.background }]}>
      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={styles.scrollContent}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={theme.colors.primary} />}
      >
        <View style={styles.header}>
          <AppText variant="headingL">Mathematics Topics</AppText>
          <AppText variant="bodySmall" style={{ color: theme.colors.textSecondary, marginTop: spacing.xs }}>
            {normalizedQuery ? `${filteredCourses.length} results` : `${courses.length} Mathematics topics`}
          </AppText>
        </View>

        <AppInput
          containerStyle={styles.searchInput}
          placeholder="Search topics and lessons"
          value={searchQuery}
          onChangeText={setSearchQuery}
          autoCapitalize="none"
          autoCorrect={false}
          accessibilityLabel="Search Mathematics topics and lessons"
          returnKeyType="search"
          leftIcon={<Search size={20} color={theme.colors.textMuted} />}
          rightIcon={searchQuery.length > 0 ? (
            <TouchableOpacity
              onPress={() => setSearchQuery('')}
              accessibilityRole="button"
              accessibilityLabel="Clear search"
              hitSlop={8}
            >
              <X size={18} color={theme.colors.textMuted} />
            </TouchableOpacity>
          ) : undefined}
        />

        {filteredCourses.length === 0 ? (
          <View style={styles.noResults}>
            <Search size={28} color={theme.colors.textMuted} />
            <AppText variant="headingS" style={{ marginTop: spacing.md }}>No results found</AppText>
            <AppText variant="bodySmall" style={{ color: theme.colors.textSecondary, marginTop: spacing.xs, textAlign: 'center' }}>
              Try another topic or lesson name.
            </AppText>
          </View>
        ) : filteredCourses.map((course) => {
          const Icon = iconMap[course.icon] || Calculator;
          const completedLevels = course.levels.filter(l => l.progress === 100).length;
          return (
            <TouchableOpacity
              key={course.id}
              onPress={() => handleCoursePress(course)}
              activeOpacity={0.8}
            >
              <AppCard padding="none" style={[styles.courseCard, shadows.small]}>
                <View style={[styles.courseCardTop, { backgroundColor: course.color }]}>
                  <View style={styles.courseHeader}>
                    <View style={[styles.courseIcon, { backgroundColor: 'rgba(255,255,255,0.2)' }]}>
                      <Icon size={24} color="#FFFFFF" />
                    </View>
                    <View style={styles.courseInfo}>
                      <AppText variant="headingS" style={{ color: '#FFFFFF' }}>{course.title}</AppText>
                      <AppText variant="caption" style={{ color: 'rgba(255,255,255,0.8)' }}>
                        {completedLevels} / {course.levels.length} units completed
                      </AppText>
                    </View>
                    <ChevronRight size={22} color="rgba(255,255,255,0.6)" />
                  </View>
                </View>
                <View style={styles.courseBody}>
                  <View style={styles.courseProgress}>
                    <View style={styles.progressRow}>
                      <AppText variant="caption" style={{ color: theme.colors.textSecondary }}>{course.progress}% complete</AppText>
                      <AppText variant="caption" style={{ color: theme.colors.textMuted, fontWeight: '600' }}>{course.progress} / 100</AppText>
                    </View>
                    <ProgressBar progress={course.progress} height={8} color={course.color} style={{ marginTop: spacing.xs }} />
                  </View>
                </View>
              </AppCard>
            </TouchableOpacity>
          );
        })}

        <View style={{ height: spacing.xxl }} />
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  header: { paddingHorizontal: spacing.xxl, paddingTop: spacing.lg, paddingBottom: spacing.lg },
  scrollContent: { paddingHorizontal: spacing.xxl },
  searchInput: { marginBottom: spacing.lg },
  noResults: { alignItems: 'center', paddingVertical: spacing.xxxl },
  courseCard: { marginBottom: spacing.lg, overflow: 'hidden' },
  courseCardTop: { padding: spacing.lg },
  courseHeader: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  courseIcon: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center' },
  courseInfo: { flex: 1 },
  courseBody: { padding: spacing.lg },
  courseProgress: {},
  progressRow: { flexDirection: 'row', justifyContent: 'space-between' },
});
