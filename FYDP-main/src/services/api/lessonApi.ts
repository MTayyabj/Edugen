import { apiClient } from './client';
import { Lesson, LessonService } from '../../types/lesson';

function lessonFromApi(data: any): Lesson {
  return { id: data.id, levelId: data.unitId, title: data.title, content: data.content, xpReward: data.xpReward, questions: data.questions.map((q: any) => ({ id: q.id, type: q.type, question: q.question, options: q.options, pairs: q.pairs, items: q.items, points: q.points })) } as Lesson;
}

export const lessonApi: LessonService = {
  async getLesson(lessonId) { const { data } = await apiClient.get(`/lessons/${lessonId}`); return lessonFromApi(data); },
  async getLessonsByLevel(unitId) { const { data } = await apiClient.get(`/units/${unitId}/lessons`); return data.map(lessonFromApi); },
  async submitLesson(lessonId, answers) {
    const { data } = await apiClient.post(`/lessons/${lessonId}/submit`, { answers, timeTakenSeconds: 0 });
    return { xpEarned: data.xpEarned, ...data };
  },
};
