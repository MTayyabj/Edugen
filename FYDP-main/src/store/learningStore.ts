import { create } from 'zustand';
import { Course } from '../types/course';
import { Lesson } from '../types/lesson';
import { TestResult } from '../types/test';
import { Achievement, UserStats } from '../types/user';

interface LearningState {
  courses: Course[];
  currentCourse: Course | null;
  currentLesson: Lesson | null;
  currentTestResult: TestResult | null;
  achievements: Achievement[];
  stats: UserStats | null;
  isLoadingCourses: boolean;
  isLoadingLesson: boolean;

  setCourses: (courses: Course[]) => void;
  setCurrentCourse: (course: Course | null) => void;
  setCurrentLesson: (lesson: Lesson | null) => void;
  setCurrentTestResult: (result: TestResult | null) => void;
  setAchievements: (achievements: Achievement[]) => void;
  setStats: (stats: UserStats) => void;
  addXP: (xp: number) => void;
  completeLesson: (lessonId: string, levelId?: string) => void;
  setLoadingCourses: (loading: boolean) => void;
  setLoadingLesson: (loading: boolean) => void;
}

export const useLearningStore = create<LearningState>((set) => ({
  courses: [],
  currentCourse: null,
  currentLesson: null,
  currentTestResult: null,
  achievements: [],
  stats: null,
  isLoadingCourses: false,
  isLoadingLesson: false,

  setCourses: (courses) => set({ courses }),
  setCurrentCourse: (course) => set({ currentCourse: course }),
  setCurrentLesson: (lesson) => set({ currentLesson: lesson }),
  setCurrentTestResult: (result) => set({ currentTestResult: result }),
  setAchievements: (achievements) => set({ achievements }),
  setStats: (stats) => set({ stats }),
  addXP: (xp) =>
    set((state) => ({
      stats: state.stats
        ? { ...state.stats, totalXP: state.stats.totalXP + xp }
        : null,
    })),
  completeLesson: (lessonId, completedLevelId) =>
    set((state) => {
      const lesson = state.currentLesson?.id === lessonId ? state.currentLesson : null;
      const levelId = completedLevelId || lesson?.levelId;
      const wasAlreadyComplete = state.courses.some((course) =>
        course.levels.some((level) => level.id === levelId && level.progress === 100),
      );
      const courses = levelId
        ? state.courses.map((course) => {
            if (!course.levels.some((level) => level.id === levelId)) return course;
            const levels = course.levels.map((level) => {
              if (level.id === levelId) return { ...level, progress: 100, isLocked: false };
              if (level.order === course.levels.find((item) => item.id === levelId)!.order + 1) return { ...level, isLocked: false };
              return level;
            });
            const progress = Math.round(levels.reduce((total, level) => total + level.progress, 0) / levels.length);
            const nextProgress = wasAlreadyComplete
              ? course.progress
              : Math.min(100, Math.max(progress, course.progress + Math.ceil(100 / levels.length)));
            return { ...course, levels, progress: nextProgress, currentLevelId: levels.find((level) => level.progress < 100)?.id };
          })
        : state.courses;
      return {
        courses,
        currentCourse: state.currentCourse ? courses.find((course) => course.id === state.currentCourse?.id) ?? state.currentCourse : null,
        stats: state.stats ? { ...state.stats, lessonsCompleted: state.stats.lessonsCompleted + (wasAlreadyComplete ? 0 : 1) } : null,
      };
    }),
  setLoadingCourses: (loading) => set({ isLoadingCourses: loading }),
  setLoadingLesson: (loading) => set({ isLoadingLesson: loading }),
}));
