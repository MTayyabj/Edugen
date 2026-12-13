export const config = {
  appName: 'Luminara',
  appTagline: 'Learn. Play. Grow.',
  apiBaseUrl: process.env.EXPO_PUBLIC_API_URL || 'http://localhost:8000/api/v1',
  mockEnabled: false,
  demoEmail: '',
  demoPassword: '',
  dailyGoalOptions: [5, 10, 15, 30],
  passThreshold: 70,
  streakMilestones: [7, 14, 30, 50, 100],
};

export const learningTopics = [
  { id: 'algebra', label: 'Algebra', icon: 'Calculator' },
  { id: 'geometry', label: 'Geometry', icon: 'Shapes' },
  { id: 'trigonometry', label: 'Trigonometry', icon: 'Triangle' },
  { id: 'calculus', label: 'Calculus', icon: 'TrendingUp' },
  { id: 'probability', label: 'Probability', icon: 'ChartNoAxesCombined' },
];

export const levelLabels: Record<string, string> = {
  beginner: 'Beginner',
  intermediate: 'Intermediate',
  advanced: 'Advanced',
};

export const contentDifficultyLabels: Record<string, string> = {
  easy: 'Easy',
  medium: 'Medium',
  advanced: 'Advanced',
};
