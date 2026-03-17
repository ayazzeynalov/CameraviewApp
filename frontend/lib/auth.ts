const AUTH_COOKIE = "auth_token";
const PERSISTENT_AUTH_DAYS = 14;

type SetAuthOptions = {
  staySignedIn?: boolean;
};

function isBrowser(): boolean {
  return typeof window !== "undefined";
}

function getCookieValue(name: string): string | null {
  if (!isBrowser()) {
    return null;
  }

  const escaped = name.replace(/[-[\]{}()*+?.,\\^$|#\s]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

export function setAuthToken(token: string, options: SetAuthOptions = {}): void {
  if (!isBrowser()) {
    return;
  }

  const securePart = window.location.protocol === "https:" ? "; Secure" : "";
  const persistencePart = options.staySignedIn
    ? `; Max-Age=${60 * 60 * 24 * PERSISTENT_AUTH_DAYS}`
    : "";

  document.cookie = `${AUTH_COOKIE}=${encodeURIComponent(token)}; Path=/; SameSite=Lax${securePart}${persistencePart}`;
}

export function getAuthToken(): string | null {
  return getCookieValue(AUTH_COOKIE);
}

export function clearAuthToken(): void {
  if (!isBrowser()) {
    return;
  }

  const securePart = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${AUTH_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax${securePart}`;
}

export { AUTH_COOKIE };
