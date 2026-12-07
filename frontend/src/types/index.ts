/**
 * Core frontend type definitions.
 */

export * from './auth';
export * from './analytics';
export * from './documents';
export * from './tutor';
export * from './notes';
export * from './quizzes';
export * from './flashcards';
export * from './learningProfile';
export * from './recommendations';
export * from './planner';

export interface NavItem {
  id: string;
  name: string;
  iconName: string;
  badge?: string;
  description: string;
}

export interface MetricCardData {
  title: string;
  value: string;
  change?: string;
  icon: string;
}

export interface SystemHealthStatus {
  status: 'ok' | 'degraded' | 'standby';
  service?: string;
  version?: string;
  databaseConnected?: boolean;
}
