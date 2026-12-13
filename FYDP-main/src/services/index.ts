import { AuthService } from '../types/auth';
import { CourseService } from '../types/course';
import { LessonService } from '../types/lesson';
import { TestService } from '../types/test';
import { UserService } from '../types/user';
import { FriendService } from '../types/friend';
import { LeaderboardService } from '../types/leaderboard';
import { ChatbotService } from '../types/chatbot';

import { authApi } from './api/authApi';
import { courseApi } from './api/courseApi';
import { lessonApi } from './api/lessonApi';
import { testApi } from './api/testApi';
import { userApi } from './api/userApi';
import { apiClient } from './api/client';
import { friendApi } from './api/friendApi';
import { leaderboardApi } from './api/leaderboardApi';
import { learningContentApi } from './api/learningContentApi';

export const authService: AuthService = authApi;
export const courseService: CourseService = courseApi;
export const lessonService: LessonService = lessonApi;
export const testService: TestService = testApi;
export const userService: UserService = userApi;
export const friendService: FriendService = friendApi;
export const leaderboardService: LeaderboardService = leaderboardApi;
export const learningContentService = learningContentApi;
export const chatbotService: ChatbotService = {
  async sendMessage(message) {
    const { data } = await apiClient.post('/tutor/messages', { message });
    return { id: data.id, role: data.role, content: data.content, timestamp: data.timestamp };
  },
  async getConversationHistory() {
    const { data } = await apiClient.get('/tutor/conversation');
    return data.map((message: any) => ({ id: message.id, role: message.role, content: message.content, timestamp: message.timestamp }));
  },
  getSuggestedPrompts() { return ['Explain this step', 'Give me a similar example', 'Can you give me a hint?', 'Quiz me on this topic', 'Make this easier']; },
};

export { apiClient };
