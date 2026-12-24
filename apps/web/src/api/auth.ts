import { API_BASE_URL, apiRequest } from "./client";
import { createResponseParser } from "./parse";

export interface AuthSessionUser {
  id: string;
  subject: string;
  email: string;
  display_name: string;
}

export interface AuthSession {
  user: AuthSessionUser;
  csrf_token: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
}

export interface LogoutResult {
  status: "logged_out";
  redirect_url: string;
}

export const authSessionQueryKey = ["auth", "session"] as const;

const parser = createResponseParser("The API returned an unexpected authentication response.");

export function authLoginUrl(): string {
  return `${API_BASE_URL}/auth/login`;
}

export async function startInvitationLogin(token: string): Promise<string> {
  const raw = parser.record(
    await apiRequest<unknown>("/auth/invitation-login", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),
  );
  return parser.string(raw, "authorization_url");
}

export async function fetchAuthSession(): Promise<AuthSession> {
  const raw = parser.record(await apiRequest<unknown>("/auth/session"));
  const user = parser.record(raw.user);
  return {
    user: {
      id: parser.string(user, "id"),
      subject: parser.string(user, "subject"),
      email: parser.string(user, "email"),
      display_name: parser.string(user, "display_name"),
    },
    csrf_token: parser.string(raw, "csrf_token"),
    created_at: parser.string(raw, "created_at"),
    last_seen_at: parser.string(raw, "last_seen_at"),
    expires_at: parser.string(raw, "expires_at"),
  };
}

export async function logoutSession(csrfToken: string | null): Promise<LogoutResult> {
  const raw = parser.record(
    await apiRequest<unknown>("/auth/logout", {
      method: "POST",
      csrfToken,
    }),
  );
  if (raw.status !== "logged_out") {
    throw parser.fail();
  }
  return { status: "logged_out", redirect_url: parser.string(raw, "redirect_url") };
}
