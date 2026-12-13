import { apiClient } from './client';
import { GeneratedLessonRecord, GenerationJobResult, GenerationPreferences } from '../../types/learningContent';

export const learningContentApi = {
  async createGeneration(preferences: GenerationPreferences): Promise<GenerationJobResult> {
    const { data } = await apiClient.post('/learning-content/generations', preferences);
    return data as GenerationJobResult;
  },
  async getGeneration(jobId: string): Promise<GenerationJobResult> {
    const { data } = await apiClient.get(`/learning-content/generations/${jobId}`);
    return data as GenerationJobResult;
  },
  async getTopicLessons(topicId: string): Promise<GeneratedLessonRecord[]> {
    const { data } = await apiClient.get(`/learning-content/topics/${topicId}/lessons`);
    return data as GeneratedLessonRecord[];
  },
};
