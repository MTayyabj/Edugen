import { apiClient } from './client';
import { Test, TestResult, TestService } from '../../types/test';

export const testApi: TestService = {
  async getTest(unitId): Promise<Test> {
    const { data } = await apiClient.get(`/units/${unitId}/assessment`);
    return { id: data.id, levelId: data.unitId, title: data.title, description: 'Check your understanding of this Mathematics unit.', questionCount: data.questionCount, passThreshold: data.passThreshold, timeLimitMinutes: data.timeLimitMinutes, questions: data.questions.map((q: any) => ({ id: q.id, type: q.type, question: q.question, options: q.options, points: q.points })) } as Test;
  },
  async submitTest(testId, answers, timeTakenSeconds = 0): Promise<TestResult> {
    const idempotencyKey = `attempt-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    const { data } = await apiClient.post(`/assessments/${testId}/attempts`, { answers, timeTakenSeconds }, { headers: { 'Idempotency-Key': idempotencyKey } });
    return { testId, ...data } as TestResult;
  },
};
