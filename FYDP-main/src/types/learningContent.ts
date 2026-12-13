import { ContentGenerationConfig } from './auth';

export interface GenerationPreferences extends ContentGenerationConfig {
  topic: string;
  topicId?: string;
  unitId?: string;
}

export interface GeneratedLesson {
  topic: string;
  difficulty: 'easy' | 'medium' | 'hard';
  learningObjectives: string[];
  prerequisites: string[];
  introduction: string;
  sections: Array<{ heading: string; explanation: string; mathematicalNotation: string[] }>;
  workedExamples: Array<{
    title: string;
    problem: string;
    applicationField: string;
    steps: Array<{ stepNumber: number; explanation: string; equation: string; result: string }>;
    finalAnswer: string;
  }>;
  applications: string[];
  relatedConcepts: Array<{ concept: string; relationship: string; explanation: string }>;
  keyTakeaways: string[];
}

export interface GenerationSource {
  chunkId: string;
  documentId?: string;
  sourceReference?: string | null;
  title: string;
  pageNumber?: number | null;
  similarity?: number;
}

export interface GenerationJobResult {
  jobId: string;
  status: 'queued' | 'processing' | 'completed' | 'failed';
  lessonId?: string | null;
  content?: GeneratedLesson;
  sources?: GenerationSource[];
  retrievalTrace?: Record<string, unknown>;
  error?: { code?: string; message?: string };
}

export interface GeneratedLessonRecord {
  lessonId: string;
  topicId: string;
  unitId?: string | null;
  unitTitle?: string | null;
  topic: string;
  difficulty: GeneratedLesson['difficulty'];
  content: GeneratedLesson;
  sources: GenerationSource[];
  createdAt: string;
}
