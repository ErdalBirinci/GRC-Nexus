const STORAGE_KEY = "grc-nexus-dev-identity";

export const devIdentityOptions = [
  "dev-acme-admin",
  "dev-acme-member",
  "dev-acme-auditor",
  "dev-globex-admin",
  "dev-globex-member",
] as const;

let fallbackIdentity: string | null = null;
let storageUnavailable = false;

export function getDevIdentity(): string | null {
  if (typeof window === "undefined" || storageUnavailable) {
    return fallbackIdentity;
  }
  try {
    return window.sessionStorage.getItem(STORAGE_KEY);
  } catch {
    storageUnavailable = true;
    return fallbackIdentity;
  }
}

export function setDevIdentity(subject: string | null): void {
  fallbackIdentity = subject;
  if (typeof window === "undefined" || storageUnavailable) {
    return;
  }
  try {
    if (subject) {
      window.sessionStorage.setItem(STORAGE_KEY, subject);
    } else {
      window.sessionStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    storageUnavailable = true;
  }
}
