// Browser storage can be blocked (private mode, disabled site data). Every access is guarded,
// and the app keeps working for the current page visit when storage is unavailable.

const TOKEN_KEY = "twiggy.token";
const CONVERSATION_KEY = "twiggy.conversation";

export function getToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string): void {
  try {
    window.localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // ignored: the user will need to sign in again on the next visit
  }
}

export function clearSession(): void {
  try {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(CONVERSATION_KEY);
  } catch {
    // ignored
  }
}

export function getConversationId(): string {
  try {
    const existing = window.localStorage.getItem(CONVERSATION_KEY);
    if (existing) return existing;
    const created = `conv-${crypto.randomUUID()}`;
    window.localStorage.setItem(CONVERSATION_KEY, created);
    return created;
  } catch {
    return `conv-${crypto.randomUUID()}`;
  }
}
