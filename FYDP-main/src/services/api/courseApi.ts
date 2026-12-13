import { apiClient } from './client';
import { Course, CourseLevel, CourseService } from '../../types/course';

function courseFromTopic(data: any): Course {
  return { id: data.id, title: data.title, description: data.description, icon: data.icon, color: data.color, progress: data.progress, currentLevelId: data.currentLevelId, levels: data.levels as CourseLevel[] };
}

export const courseApi: CourseService = {
  async getCourses() { const { data } = await apiClient.get('/topics'); return data.map(courseFromTopic); },
  async getCourse(topicId) { const { data } = await apiClient.get(`/topics/${topicId}`); return courseFromTopic(data); },
  async getLevels(topicId) { const { data } = await apiClient.get(`/topics/${topicId}`); return data.levels as CourseLevel[]; },
};
