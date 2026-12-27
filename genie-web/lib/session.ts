// Browser storage can be blocked (private mode, disabled site data). Every access is guarded,
// and the app keeps working for the current page visit when storage is unavailable.

const TOKEN_KEY = "twiggy.token";
const CONVERSATION_KEY = "twiggy.conversation";
const THEME_KEY = "twiggy.theme";
const GROUP_KEY = "twiggy.group_id";

export type ThemeMode = "dark" | "light";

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
    window.localStorage.removeItem(GROUP_KEY);
  } catch {
    // ignored
  }
}

export function getGroupId(): string | null {
  try {
    return window.localStorage.getItem(GROUP_KEY);
  } catch {
    return null;
  }
}

export function setGroupId(groupId: string): void {
  try {
    window.localStorage.setItem(GROUP_KEY, groupId);
  } catch {
    // ignored
  }
}

export function clearGroupId(): void {
  try {
    window.localStorage.removeItem(GROUP_KEY);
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

export function newConversationId(): string {
  const created = `conv-${crypto.randomUUID()}`;
  try {
    window.localStorage.setItem(CONVERSATION_KEY, created);
  } catch {
    // ignored
  }
  return created;
}

export function getTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(THEME_KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    // ignored
  }
  return "dark";
}

export function setTheme(mode: ThemeMode): void {
  try {
    window.localStorage.setItem(THEME_KEY, mode);
    document.documentElement.setAttribute("data-theme", mode);
  } catch {
    try {
      document.documentElement.setAttribute("data-theme", mode);
    } catch {
      // ignored
    }
  }
}
