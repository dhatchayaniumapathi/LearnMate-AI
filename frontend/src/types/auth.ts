/**
 * Authentication TypeScript contracts matching backend/app/schemas/auth.py.
 */

export interface UserResponse {
  id: string;
  name: string;
  email: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserResponse;
}

export interface UserLoginRequest {
  email: string;
  password: string;
}

export interface UserRegisterRequest {
  name: string;
  email: string;
  password: string;
}

export interface MessageResponse {
  message: string;
}

export interface HealthApiResponse {
  status: 'ok' | 'degraded' | 'standby';
  service?: string;
  version?: string;
  environment?: string;
  timestamp?: string;
  database_connected?: boolean;
}
