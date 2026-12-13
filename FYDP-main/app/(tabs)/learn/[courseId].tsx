import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Alert, ScrollView, StyleSheet, TouchableOpacity, View, useWindowDimensions } from 'react-native';
import Svg, { Path } from 'react-native-svg';
import { SafeAreaView } from 'react-native-safe-area-context';
import { router, useLocalSearchParams } from 'expo-router';
import { ArrowLeft, Check, Lock, Play, Settings, Sparkles } from 'lucide-react-native';
import { AppButton } from '../../../src/components/common/AppButton';
import { AppCard } from '../../../src/components/common/AppCard';
import { AppText } from '../../../src/components/common/AppText';
import { ProgressBar } from '../../../src/components/common/ProgressBar';
import { Skeleton } from '../../../src/components/common/Skeleton';
import { StateView } from '../../../src/components/common/StateView';
import { radius, shadows, spacing } from '../../../src/constants/typography';
import { courseService, learningContentService, userService } from '../../../src/services';
import { useAuthStore } from '../../../src/store/authStore';
import { useLearningStore } from '../../../src/store/learningStore';
import { useThemeStore } from '../../../src/store/themeStore';
import { GeneratedLessonRecord } from '../../../src/types/learningContent';
import { Course, CourseLevel } from '../../../src/types/course';

const levelColors = ['#14B8A6', '#3B82F6', '#F97316', '#8B5CF6', '#EC4899', '#22A06B'];
const NODE_ROW_HEIGHT = 108;

export default function CourseLevelsScreen() {
  const { theme } = useThemeStore();
  const { user, updateUser } = useAuthStore();
  const { currentCourse, setCurrentCourse } = useLearningStore();
  const { courseId } = useLocalSearchParams<{ courseId: string }>();
  const [course, setCourse] = useState<Course | null>(currentCourse?.id === courseId ? currentCourse : null);
  const [loading, setLoading] = useState(!course);
  const [generatedLessons, setGeneratedLessons] = useState<GeneratedLessonRecord[]>([]);
  const [generatedLessonsLoading, setGeneratedLessonsLoading] = useState(false);
  const [startingUnitId, setStartingUnitId] = useState<string | null>(null);
  const [activeGeneration, setActiveGeneration] = useState<{ jobId: string; unitId: string } | null>(null);
  const [generationError, setGenerationError] = useState<{ unitId: string; message: string } | null>(null);
  const { width } = useWindowDimensions();
  const mapWidth = Math.max(200, width - spacing.xxl * 2 - spacing.sm * 2);
  const mapHeight = (course?.levels.length ?? 0) * NODE_ROW_HEIGHT;

  const loadCourse = useCallback(async () => {
    if (!courseId) return;
    setLoading(true);
    try {
      const data = await courseService.getCourse(courseId);
      setCourse(data);
      setCurrentCourse(data);
    } catch {
      setCourse(null);
    }
    setLoading(false);
  }, [courseId, setCurrentCourse]);

  useEffect(() => {
    if (currentCourse?.id === courseId) setCourse(currentCourse);
  }, [currentCourse, courseId]);

  useEffect(() => {
    if (!course && courseId) loadCourse();
  }, [course, courseId, loadCourse]);

  useEffect(() => {
    if (!course?.id) return;
    let cancelled = false;
    setGeneratedLessonsLoading(true);
    learningContentService.getTopicLessons(course.id)
      .then((items) => { if (!cancelled) setGeneratedLessons(items); })
      .catch(() => { if (!cancelled) setGenerationError({ unitId: '', message: 'Saved personalized lessons could not be loaded.' }); })
      .finally(() => { if (!cancelled) setGeneratedLessonsLoading(false); });
    return () => { cancelled = true; };
  }, [course?.id]);

  useEffect(() => {
    if (!activeGeneration || !course?.id) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;

    const poll = async () => {
      if (cancelled) return;
      attempts += 1;
      try {
        const result = await learningContentService.getGeneration(activeGeneration.jobId);
        if (cancelled) return;
        if (result.status === 'completed') {
          const items = await learningContentService.getTopicLessons(course.id);
          if (cancelled) return;
          setGeneratedLessons(items);
          setGenerationError(null);
          setActiveGeneration(null);
          return;
        }
        if (result.status === 'failed') {
          setGenerationError({ unitId: activeGeneration.unitId, message: result.error?.message || 'The lesson could not be generated. Please try again.' });
          setActiveGeneration(null);
          return;
        }
      } catch {
        if (!cancelled) {
          setGenerationError({ unitId: activeGeneration.unitId, message: 'Could not check lesson progress. Please try again.' });
          setActiveGeneration(null);
        }
        return;
      }
      if (attempts >= 90) {
        setGenerationError({ unitId: activeGeneration.unitId, message: 'This lesson is taking longer than expected. Please try again shortly.' });
        setActiveGeneration(null);
        return;
      }
      timer = setTimeout(poll, 2000);
    };

    void poll();
    return () => { cancelled = true; if (timer) clearTimeout(timer); };
  }, [activeGeneration, course?.id]);

  const generateUnitLesson = async (level: CourseLevel) => {
    if (!course || startingUnitId || activeGeneration) return;
    setStartingUnitId(level.id);
    setGenerationError(null);
    try {
      const latestUser = await userService.getUser('me');
      updateUser({ preferences: latestUser.preferences });
      const preferences = latestUser.preferences.contentGenerationConfig;
      if (!preferences) {
        Alert.alert(
          'Set your lesson preferences',
          'Choose your English proficiency, application field, and difficulty before creating a personalized lesson.',
          [
            { text: 'Not now', style: 'cancel' },
            { text: 'Set preferences', onPress: () => router.push('/content-configuration') },
          ],
        );
        return;
      }
      const created = await learningContentService.createGeneration({
        topic: course.title,
        topicId: course.id,
        unitId: level.id,
        ...preferences,
      });
      setActiveGeneration({ jobId: created.jobId, unitId: level.id });
    } catch (error) {
      setGenerationError({ unitId: level.id, message: (error as { message?: string })?.message || 'Could not start lesson generation. Please try again.' });
    } finally {
      setStartingUnitId(null);
    }
  };

  const openLevel = (level: CourseLevel) => {
    if (level.isLocked) {
      Alert.alert('Keep going!', `${level.title} unlocks after you complete the level before it. You’re making great progress.`);
      return;
    }
    if (!level.lessonId) {
      Alert.alert('Coming soon', 'Learning content for this Mathematics unit has not been added yet.');
      return;
    }
    router.push({
      pathname: '/lesson/[lessonId]',
      params: { lessonId: level.lessonId, courseId: level.courseId, levelId: level.id },
    });
  };

  if (loading) {
    return (
      <SafeAreaView style={[styles.container, { backgroundColor: theme.colors.background }]}>
        <View style={styles.loadingContent}>
          <Skeleton width="100%" height={140} radius={radius.xl} />
          <Skeleton width="100%" height={360} radius={radius.xl} />
        </View>
      </SafeAreaView>
    );
  }

  if (!course) {
    return <SafeAreaView style={[styles.container, { backgroundColor: theme.colors.background }]}><StateView type="error" title="Course not found" message="This course may have been removed." /></SafeAreaView>;
  }

  const completed = course.levels.filter((level) => level.progress === 100).length;
  const points = course.levels.map((_, index) => {
    const x = index % 2 === 0 ? mapWidth * 0.27 : mapWidth * 0.73;
    const y = index * NODE_ROW_HEIGHT + NODE_ROW_HEIGHT / 2;
    return `${index === 0 ? 'M' : 'L'} ${x} ${y}`;
  }).join(' ');

  return (
    <SafeAreaView style={[styles.container, { backgroundColor: theme.colors.background }]}>
      <View style={styles.topBar}>
        <TouchableOpacity accessibilityRole="button" accessibilityLabel="Go back" onPress={() => router.back()} style={styles.backButton}>
          <ArrowLeft size={22} color={theme.colors.text} />
        </TouchableOpacity>
        <AppText variant="headingS">Course Levels</AppText>
        <View style={styles.backButton} />
      </View>
      <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={styles.scrollContent}>
        <View style={[styles.courseCard, { backgroundColor: theme.colors.card, borderColor: theme.colors.border }, shadows.small]}>
          <View style={styles.courseHeading}>
            <View style={[styles.courseMark, { backgroundColor: course.color }]}><Sparkles size={21} color="#FFFFFF" /></View>
            <View style={{ flex: 1 }}>
              <AppText variant="headingM" numberOfLines={1}>{course.title}</AppText>
              <AppText variant="caption" style={{ color: theme.colors.textSecondary }}>{completed} of {course.levels.length} units complete</AppText>
            </View>
            <AppText variant="label" style={{ color: theme.colors.primary }}>{course.progress}%</AppText>
          </View>
          <ProgressBar progress={course.progress} height={8} color={course.color} style={{ marginTop: spacing.md }} />
        </View>

        <View style={styles.mapHeading}>
          <AppText variant="headingS">{course.title} units</AppText>
          <AppText variant="caption" style={{ color: theme.colors.textSecondary, marginTop: 2 }}>Choose a Mathematics unit to start learning</AppText>
        </View>

        <View style={[styles.map, { backgroundColor: theme.colors.primary + (theme.isDark ? '14' : '0D'), borderColor: theme.colors.border, minHeight: mapHeight + spacing.lg * 2 }]}>
          <View pointerEvents="none" style={[StyleSheet.absoluteFill, { top: spacing.lg }]}>
            <Svg width="100%" height={mapHeight} viewBox={`0 0 ${mapWidth} ${mapHeight}`}>
              <Path d={points} fill="none" stroke={theme.colors.card} strokeWidth={18} strokeLinecap="round" strokeLinejoin="round" />
              <Path d={points} fill="none" stroke={theme.colors.accent} strokeWidth={8} strokeDasharray="3 5" strokeLinecap="round" strokeLinejoin="round" />
            </Svg>
          </View>
          {course.levels.map((level, index) => {
            const isCompleted = level.progress === 100;
            const isLocked = level.isLocked;
            const nodeColor = levelColors[index % levelColors.length];
            const nodeSize = Math.min(68, Math.max(58, mapWidth * 0.17));
            return (
              <View key={level.id} style={[styles.levelRow, { height: NODE_ROW_HEIGHT, justifyContent: index % 2 === 0 ? 'flex-start' : 'flex-end' }]}>
                <TouchableOpacity
                  accessibilityRole="button"
                  accessibilityLabel={`Level ${level.order}, ${level.title}, ${isCompleted ? 'completed' : isLocked ? 'locked' : 'available'}`}
                  onPress={() => openLevel(level)}
                  activeOpacity={0.82}
                  style={[styles.levelNodeWrap, { width: nodeSize, marginHorizontal: mapWidth * 0.27 - nodeSize / 2, opacity: isCompleted ? 0.58 : 1 }]}
                >
                  <View style={[styles.levelNode, { width: nodeSize, height: nodeSize, borderRadius: nodeSize / 2, backgroundColor: nodeColor, borderColor: theme.colors.card }, shadows.medium]}>
                    {isCompleted ? <Check size={26} color="#FFFFFF" strokeWidth={3} /> : isLocked ? <Lock size={21} color="#FFFFFF" /> : <Play size={23} color="#FFFFFF" fill="#FFFFFF" />}
                    <View style={styles.numberBadge}><AppText variant="caption" style={styles.numberText}>{level.order}</AppText></View>
                  </View>
                  <AppText variant="label" numberOfLines={1} style={[styles.levelTitle, { color: theme.colors.text }]}>{level.title}</AppText>
                  <AppText variant="caption" style={{ color: isLocked ? theme.colors.textSecondary : theme.colors.primaryDark }}>{isCompleted ? 'Completed' : isLocked ? 'Locked' : level.progress > 0 ? 'Continue' : 'Start'}</AppText>
                </TouchableOpacity>
              </View>
            );
          })}
        </View>
        <View style={styles.legend}>
          <LegendDot color="#22A06B" label="Completed" textColor={theme.colors.textSecondary} />
          <LegendDot color="#3B82F6" label="Available" textColor={theme.colors.textSecondary} />
          <LegendDot color="#8B5CF6" label="Locked" textColor={theme.colors.textSecondary} />
        </View>

        <View style={styles.generatedSection}>
          <View style={styles.generatedHeading}>
            <View style={{ flex: 1 }}>
              <AppText variant="headingS">Personalized lessons</AppText>
              <AppText variant="caption" style={{ color: theme.colors.textSecondary, marginTop: 3 }}>
                Create content for a unit using {course.title} and your saved preferences.
              </AppText>
            </View>
            <TouchableOpacity
              onPress={() => router.push('/content-configuration')}
              accessibilityRole="button"
              accessibilityLabel="Edit lesson preferences"
              hitSlop={8}
              style={styles.preferencesButton}
            >
              <Settings size={19} color={theme.colors.primary} />
            </TouchableOpacity>
          </View>
          {user?.preferences.contentGenerationConfig ? (
            <AppText variant="caption" style={{ color: theme.colors.textSecondary, marginBottom: spacing.md }}>
              {user.preferences.contentGenerationConfig.difficulty} · {user.preferences.contentGenerationConfig.englishProficiency} English · {user.preferences.contentGenerationConfig.applicationField.split('-').join(' ')}
            </AppText>
          ) : (
            <AppText variant="caption" style={{ color: theme.colors.textSecondary, marginBottom: spacing.md }}>
              Set your English proficiency, application field, and difficulty to get started.
            </AppText>
          )}

          {generatedLessonsLoading ? (
            <View style={styles.generatedLoading}>
              <ActivityIndicator size="small" color={theme.colors.primary} />
              <AppText variant="caption" style={{ color: theme.colors.textSecondary }}>Loading lessons for this topic...</AppText>
            </View>
          ) : null}
          {generationError?.unitId === '' ? (
            <AppText variant="caption" style={{ color: theme.colors.error, marginBottom: spacing.md }}>{generationError.message}</AppText>
          ) : null}

          {course.levels.map((level) => {
            const unitLessons = generatedLessons.filter((item) => item.unitId === level.id);
            const isStarting = startingUnitId === level.id;
            const isProcessing = activeGeneration?.unitId === level.id;
            return (
              <AppCard key={`generated-${level.id}`} padding="md" style={styles.generatedUnitCard}>
                <View style={styles.generatedUnitHeader}>
                  <View style={{ flex: 1 }}>
                    <AppText variant="headingS">{level.title}</AppText>
                    {level.description ? <AppText variant="caption" style={{ color: theme.colors.textSecondary, marginTop: 2 }}>{level.description}</AppText> : null}
                  </View>
                  <AppButton
                    title={isProcessing ? 'Creating...' : isStarting ? 'Starting...' : 'Generate'}
                    onPress={() => { void generateUnitLesson(level); }}
                    variant="outline"
                    size="sm"
                    disabled={Boolean(startingUnitId || activeGeneration)}
                    loading={isStarting || isProcessing}
                    icon={!isStarting && !isProcessing ? <Sparkles size={16} color={theme.colors.primary} /> : undefined}
                  />
                </View>
                {generationError?.unitId === level.id ? (
                  <AppText variant="caption" style={{ color: theme.colors.error, marginTop: spacing.sm }}>{generationError.message}</AppText>
                ) : null}
                {unitLessons.map((lesson) => <GeneratedLessonCard key={lesson.lessonId} lesson={lesson} />)}
              </AppCard>
            );
          })}
        </View>
        <View style={{ height: spacing.xxl }} />
      </ScrollView>
    </SafeAreaView>
  );
}

function LegendDot({ color, label, textColor }: { color: string; label: string; textColor: string }) {
  return <View style={styles.legendItem}><View style={[styles.legendDot, { backgroundColor: color }]} /><AppText variant="caption" style={{ color: textColor }}>{label}</AppText></View>;
}

function GeneratedLessonCard({ lesson }: { lesson: GeneratedLessonRecord }) {
  const { theme } = useThemeStore();
  const content = lesson.content;

  return (
    <View style={[styles.generatedLesson, { borderTopColor: theme.colors.border }]}>
      <View style={styles.generatedLessonTitle}>
        <Sparkles size={17} color={theme.colors.primary} />
        <AppText variant="headingS" style={{ flex: 1 }}>AI lesson · {lesson.difficulty}</AppText>
      </View>
      <AppText variant="bodySmall" style={styles.generatedParagraph}>{content.introduction}</AppText>

      {content.learningObjectives.length > 0 ? (
        <>
          <AppText variant="label" style={styles.generatedSubheading}>Learning objectives</AppText>
          {content.learningObjectives.map((objective, index) => <AppText key={`objective-${index}`} variant="bodySmall" style={styles.generatedParagraph}>• {objective}</AppText>)}
        </>
      ) : null}

      {content.sections.map((section, index) => (
        <View key={`section-${index}`}>
          <AppText variant="label" style={styles.generatedSubheading}>{section.heading}</AppText>
          <AppText variant="bodySmall" style={styles.generatedParagraph}>{section.explanation}</AppText>
          {section.mathematicalNotation.map((notation, notationIndex) => (
            <View key={`notation-${index}-${notationIndex}`} style={[styles.notation, { backgroundColor: theme.colors.surface }]}>
              <AppText variant="bodySmall">{notation}</AppText>
            </View>
          ))}
        </View>
      ))}

      {content.workedExamples.map((example, index) => (
        <View key={`example-${index}`} style={[styles.example, { backgroundColor: theme.colors.surface }]}>
          <AppText variant="label">{example.title}</AppText>
          <AppText variant="bodySmall" style={styles.generatedParagraph}>{example.problem}</AppText>
          {example.steps.map((step) => (
            <View key={`step-${step.stepNumber}`} style={styles.exampleStep}>
              <AppText variant="caption" style={{ color: theme.colors.textSecondary }}>Step {step.stepNumber}: {step.explanation}</AppText>
              {step.equation ? <AppText variant="bodySmall" style={{ marginTop: 3 }}>{step.equation}</AppText> : null}
              {step.result ? <AppText variant="caption" style={{ color: theme.colors.primary, marginTop: 2 }}>{step.result}</AppText> : null}
            </View>
          ))}
          <AppText variant="label" style={{ color: theme.colors.primary, marginTop: spacing.sm }}>Answer: {example.finalAnswer}</AppText>
        </View>
      ))}

      {content.keyTakeaways.length > 0 ? (
        <>
          <AppText variant="label" style={styles.generatedSubheading}>Key takeaways</AppText>
          {content.keyTakeaways.map((takeaway, index) => <AppText key={`takeaway-${index}`} variant="bodySmall" style={styles.generatedParagraph}>• {takeaway}</AppText>)}
        </>
      ) : null}
      {lesson.sources.length > 0 ? (
        <AppText variant="caption" style={{ color: theme.colors.textMuted, marginTop: spacing.md }}>
          Based on {lesson.sources.length} approved course source{lesson.sources.length === 1 ? '' : 's'}.
        </AppText>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  topBar: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingHorizontal: spacing.xxl, paddingVertical: spacing.sm },
  backButton: { width: 40, height: 40, alignItems: 'center', justifyContent: 'center' },
  scrollContent: { paddingHorizontal: spacing.xxl, paddingTop: spacing.sm },
  loadingContent: { padding: spacing.xxl, gap: spacing.lg },
  courseCard: { borderWidth: 1, borderRadius: radius.xl, padding: spacing.lg },
  courseHeading: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  courseMark: { width: 42, height: 42, borderRadius: 15, alignItems: 'center', justifyContent: 'center' },
  mapHeading: { marginTop: spacing.xl, marginBottom: spacing.md },
  map: { borderRadius: radius.xl, borderWidth: 1, overflow: 'hidden', paddingHorizontal: spacing.sm, paddingVertical: spacing.lg },
  levelRow: { alignItems: 'center', flexDirection: 'row' },
  levelNodeWrap: { alignItems: 'center', zIndex: 1 },
  levelNode: { alignItems: 'center', justifyContent: 'center', borderWidth: 4 },
  numberBadge: { position: 'absolute', right: -3, top: -3, minWidth: 24, height: 24, paddingHorizontal: 4, borderRadius: 12, backgroundColor: '#FBBF24', alignItems: 'center', justifyContent: 'center', borderWidth: 2, borderColor: '#FFFFFF' },
  numberText: { color: '#422006', fontWeight: '800', lineHeight: 15 },
  levelTitle: { marginTop: 4, textAlign: 'center', maxWidth: 112 },
  legend: { flexDirection: 'row', justifyContent: 'center', flexWrap: 'wrap', gap: spacing.lg, marginTop: spacing.lg },
  legendItem: { flexDirection: 'row', alignItems: 'center', gap: spacing.xs },
  legendDot: { width: 10, height: 10, borderRadius: 5 },
  generatedSection: { marginTop: spacing.xl },
  generatedHeading: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, marginBottom: spacing.sm },
  preferencesButton: { width: 40, height: 40, alignItems: 'center', justifyContent: 'center' },
  generatedLoading: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, marginBottom: spacing.md },
  generatedUnitCard: { marginBottom: spacing.md },
  generatedUnitHeader: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  generatedLesson: { borderTopWidth: 1, marginTop: spacing.md, paddingTop: spacing.md },
  generatedLessonTitle: { flexDirection: 'row', alignItems: 'center', gap: spacing.xs },
  generatedParagraph: { marginTop: spacing.sm, lineHeight: 22 },
  generatedSubheading: { marginTop: spacing.md },
  notation: { padding: spacing.sm, borderRadius: radius.sm, marginTop: spacing.xs },
  example: { padding: spacing.md, borderRadius: radius.md, marginTop: spacing.md },
  exampleStep: { marginTop: spacing.sm, paddingLeft: spacing.sm, borderLeftWidth: 2, borderLeftColor: '#16A34A' },
});
