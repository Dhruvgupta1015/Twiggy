"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { clearGroupId, clearSession, getConversationId, getGroupId, getTheme, getToken, newConversationId, setGroupId, setTheme, type ThemeMode } from "@/lib/session";
import { GenieEvent, streamChat } from "@/lib/sse";
import type { Cart, HistoryEntry, Order, Profile } from "@/lib/types";
import { CartDock } from "@/components/CartDock";
import { ChatView, type ChatMessage, type TraceStep } from "@/components/ChatView";
import { ExploreView } from "@/components/ExploreView";
import { GroupsView } from "@/components/GroupsView";
import { McpHubView } from "@/components/McpHubView";
import { OrdersView } from "@/components/OrdersView";
import { ProfileDrawer } from "@/components/ProfileDrawer";
import {
  GenieMark,
  IconBag,
  IconBarChart,
  IconCheck,
  IconCompass,
  IconLogOut,
  IconMoon,
  IconPackage,
  IconShieldAlert,
  IconSliders,
  IconSparkles,
  IconSun,
  IconTerminal,
  IconUsers,
  IconX,
} from "@/components/Icons";

type Tab = "chat" | "explore" | "groups" | "orders" | "mcp";

function summarise(name: string, result: { ok: boolean; data?: unknown; error?: { code: string; message: string } }): string {
  if (!result.ok) return `${result.error?.code ?? "error"}`;
  const data = (result.data ?? {}) as Record<string, unknown>;
  switch (name) {
    case "search_restaurants":
      return `${data.count ?? 0} restaurants`;
    case "get_menu":
      return `${data.count ?? 0} safe dishes`;
    case "add_to_cart":
    case "view_cart":
      return `${(data.items as unknown[] | undefined)?.length ?? 0} item(s)`;
    case "preview_order":
      return `${String(data.status)}`;
    case "place_order":
      return `placed (${String(data.status)})`;
    case "track_order":
    case "cancel_order":
      return `${String(data.status)}`;
    default:
      return "done";
  }
}

export default function WorkspacePage() {
  const router = useRouter();
  const [token, setTokenState] = useState<string | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [tab, setTab] = useState<Tab>("chat");
  const [theme, setThemeState] = useState<ThemeMode>("dark");

  const [conversationId, setConversationId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);

  const [profileOpen, setProfileOpen] = useState(false);
  const [mobileCartOpen, setMobileCartOpen] = useState(false);
  const [ordersRefresh, setOrdersRefresh] = useState(0);
  const [activeGroupId, setActiveGroupId] = useState<string | null>(null);
  const [groupsRefresh, setGroupsRefresh] = useState(0);
  const [toast, setToast] = useState<{ msg: string; tone: "ok" | "danger" } | null>(null);

  const nextId = useRef(1);
  const toastTimer = useRef<number | null>(null);

  const notify = useCallback((msg: string, tone: "ok" | "danger" = "ok") => {
    setToast({ msg, tone });
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 3200);
  }, []);

  const signOut = useCallback(() => {
    clearSession();
    router.replace("/");
  }, [router]);

  const handleAuthFailure = useCallback(
    (err: unknown) => {
      if (err instanceof ApiError && err.status === 401) {
        clearSession();
        router.replace("/");
        return true;
      }
      return false;
    },
    [router],
  );

  const loadCart = useCallback(
    async (activeToken: string) => {
      try {
        setCart(await api<Cart>("/api/cart", { token: activeToken }));
      } catch (err) {
        handleAuthFailure(err);
      }
    },
    [handleAuthFailure],
  );

  const loadHistory = useCallback(
    async (activeToken: string, convId: string) => {
      try {
        const res = await api<{ messages: HistoryEntry[] }>(`/api/genie/history?conversation_id=${encodeURIComponent(convId)}`, {
          token: activeToken,
        });
        const rebuilt: ChatMessage[] = [];
        let currentAssistant: ChatMessage | null = null;
        for (const entry of res.messages) {
          if (entry.kind === "user_text") {
            if (currentAssistant) {
              rebuilt.push(currentAssistant);
              currentAssistant = null;
            }
            rebuilt.push({ id: nextId.current++, role: "user", text: entry.text, trace: [] });
          } else if (entry.kind === "tool_call") {
            if (!currentAssistant) {
              currentAssistant = { id: nextId.current++, role: "assistant", text: "", trace: [] };
            }
            currentAssistant.trace.push({
              id: nextId.current++,
              name: entry.name,
              args: entry.args,
              status: "running",
            });
          } else if (entry.kind === "tool_result") {
            if (!currentAssistant) {
              currentAssistant = { id: nextId.current++, role: "assistant", text: "", trace: [] };
            }
            const idx = currentAssistant.trace.findIndex((s) => s.name === entry.name && s.status === "running");
            if (idx !== -1) {
              currentAssistant.trace[idx] = {
                ...currentAssistant.trace[idx],
                status: entry.result.ok ? "ok" : "failed",
                summary: summarise(entry.name, entry.result),
                result: entry.result,
              };
            }
          } else if (entry.kind === "assistant_text") {
            if (!currentAssistant) {
              currentAssistant = { id: nextId.current++, role: "assistant", text: entry.text, trace: [] };
            } else {
              currentAssistant.text = entry.text;
            }
            rebuilt.push(currentAssistant);
            currentAssistant = null;
          }
        }
        if (currentAssistant) rebuilt.push(currentAssistant);
        setMessages(rebuilt);
      } catch (err) {
        handleAuthFailure(err);
      }
    },
    [handleAuthFailure],
  );

  useEffect(() => {
    setThemeState(getTheme());
    const stored = getToken();
    if (!stored) {
      router.replace("/");
      return;
    }
    const convId = getConversationId();
    setTokenState(stored);
    setConversationId(convId);
    setActiveGroupId(getGroupId());

    void api<Profile>("/api/me", { token: stored })
      .then((p) => {
        setProfile(p);
        // If user has no city yet (fresh email signup), open Profile Studio nicely after load.
        if (!p.city) setProfileOpen(true);
      })
      .catch((err) => {
        if (!handleAuthFailure(err)) notify("Could not load profile.", "danger");
      });
    void loadCart(stored);
    void loadHistory(stored, convId);
  }, [router, loadCart, loadHistory, handleAuthFailure, notify]);

  function toggleTheme() {
    const next: ThemeMode = theme === "dark" ? "light" : "dark";
    setThemeState(next);
    setTheme(next);
  }

  async function sendChat(override?: string) {
    const text = (override ?? input).trim();
    if (!text || busy || !token) return;

    const userId = nextId.current++;
    const assistantId = nextId.current++;
    setMessages((prev) => [
      ...prev,
      { id: userId, role: "user", text, trace: [] },
      { id: assistantId, role: "assistant", text: "", trace: [] },
    ]);
    if (!override) setInput("");
    setBusy(true);

    const update = (mutate: (m: ChatMessage) => ChatMessage) =>
      setMessages((prev) => prev.map((m) => (m.id === assistantId ? mutate(m) : m)));

    const onEvent = (ev: GenieEvent) => {
      if (ev.type === "tool_call") {
        const step: TraceStep = { id: nextId.current++, name: ev.name, args: ev.args, status: "running" };
        update((m) => ({ ...m, trace: [...m.trace, step] }));
      } else if (ev.type === "tool_result") {
        update((m) => {
          const index = m.trace.findIndex((s) => s.name === ev.name && s.status === "running");
          if (index === -1) return m;
          const trace = m.trace.slice();
          trace[index] = {
            ...trace[index],
            status: ev.ok ? "ok" : "failed",
            summary: summarise(ev.name, ev.result),
            result: ev.result,
          };
          return { ...m, trace };
        });
      } else if (ev.type === "message") {
        update((m) => ({ ...m, text: ev.text }));
      } else if (ev.type === "error") {
        update((m) => ({ ...m, error: ev.message, errorCode: ev.code }));
      }
    };

    try {
      await streamChat(token, conversationId, text, onEvent);
      await loadCart(token);
      setOrdersRefresh((n) => n + 1);
    } catch (err) {
      if (handleAuthFailure(err)) return;
      const code = err instanceof ApiError ? err.code : "network_error";
      const message = err instanceof ApiError ? err.message : "Could not reach Genie. Please try again.";
      update((m) => ({ ...m, error: message, errorCode: code }));
    } finally {
      setBusy(false);
    }
  }

  function handleNewChat() {
    setConversationId(newConversationId());
    setMessages([]);
    notify("Started a fresh conversation", "ok");
  }

  function handleOrderPlaced(_order: Order) {
    if (token) void loadCart(token);
    setOrdersRefresh((n) => n + 1);
    setMobileCartOpen(false);
    setTab("orders");
  }

  if (!token || !profile) {
    return (
      <>
        <div className="ambient-bg" />
        <div className="page-shell" style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 12 }}>
            <GenieMark size={48} className="anim-float" />
            <span style={{ fontSize: "0.86rem", color: "var(--muted)" }}>Loading your Twiggy workspace…</span>
          </div>
        </div>
      </>
    );
  }

  const cartCount = cart?.items.reduce((sum, i) => sum + i.quantity, 0) ?? 0;

  const navItems: { id: Tab; label: string; icon: typeof IconSparkles }[] = [
    { id: "chat", label: "Genie AI", icon: IconSparkles },
    { id: "explore", label: "Explore", icon: IconCompass },
    { id: "groups", label: "Groups", icon: IconUsers },
    { id: "orders", label: "Orders", icon: IconPackage },
    { id: "mcp", label: "MCP Hub", icon: IconTerminal },
  ];

  function handleSelectGroup(gid: string | null) {
    setActiveGroupId(gid);
    if (gid) setGroupId(gid);
    else clearGroupId();
  }

  return (
    <>
      <div className="ambient-bg" />
      <div className="page-shell app-shell">
        <header className="navbar">
          <div className="nav-left">
            <div className="brand-lockup" style={{ cursor: "pointer" }} onClick={() => setTab("chat")}>
              <GenieMark size={32} />
              <div style={{ display: "flex", flexDirection: "column" }}>
                <span className="brand-name" style={{ fontSize: "1.1rem" }}>Twiggy Genie</span>
                <span style={{ fontSize: "0.66rem", color: "var(--muted)", fontWeight: 600 }}>
                  {profile.city ?? "Select city"}
                </span>
              </div>
            </div>
          </div>

          <nav className="nav-tabs desktop-nav-tabs" aria-label="Workspace views">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <button key={item.id} type="button" className={`nav-tab ${tab === item.id ? "active" : ""}`} onClick={() => setTab(item.id)}>
                  <Icon size={15} />
                  {item.label}
                </button>
              );
            })}
            <Link href="/evals" className="nav-tab" style={{ textDecoration: "none" }}>
              <IconBarChart size={15} />
              Evals
            </Link>
          </nav>

          <div className="nav-right">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setProfileOpen(true)}>
              <IconSliders size={14} />
              <span style={{ textTransform: "capitalize" }}>{profile.diet}</span>
              {profile.allergens.length > 0 && (
                <span className="pill pill-danger" style={{ padding: "1px 6px", fontSize: "0.64rem" }}>
                  {profile.allergens.length}
                </span>
              )}
            </button>

            <button type="button" className="btn btn-ghost btn-sm mobile-cart-fab" onClick={() => setMobileCartOpen(true)} aria-label="Open cart">
              <IconBag size={15} />
              {cartCount > 0 && <span className="tab-count">{cartCount}</span>}
            </button>

            <button type="button" className="icon-btn" onClick={toggleTheme} aria-label="Toggle theme">
              {theme === "dark" ? <IconSun size={15} /> : <IconMoon size={15} />}
            </button>

            <button type="button" className="icon-btn" onClick={signOut} aria-label="Sign out" title="Sign out">
              <IconLogOut size={15} />
            </button>
          </div>
        </header>

        <div className="mobile-tabs-bar">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <button key={item.id} type="button" className={`nav-tab ${tab === item.id ? "active" : ""}`} onClick={() => setTab(item.id)}>
                <Icon size={14} /> {item.label}
              </button>
            );
          })}
          <Link href="/evals" className="nav-tab" style={{ textDecoration: "none" }}>
            <IconBarChart size={14} /> Evals
          </Link>
        </div>

        <main className="workspace-grid">
          <div className="main-stage">
            {tab === "chat" && (
              <ChatView
                profile={profile}
                messages={messages}
                input={input}
                busy={busy}
                onInputChange={setInput}
                onSend={sendChat}
                onNewChat={handleNewChat}
                onOpenExplore={() => setTab("explore")}
              />
            )}
            {tab === "explore" && (
              <ExploreView
                token={token}
                profile={profile}
                cart={cart}
                activeGroupId={activeGroupId}
                onCartChange={setCart}
                onGroupChanged={() => setGroupsRefresh((n) => n + 1)}
                onNotify={notify}
                onAuthFailure={handleAuthFailure}
              />
            )}
            {tab === "groups" && (
              <GroupsView
                token={token}
                profile={profile}
                activeGroupId={activeGroupId}
                refreshSignal={groupsRefresh}
                onSelectGroup={handleSelectGroup}
                onOrderPlaced={handleOrderPlaced}
                onNotify={notify}
                onAuthFailure={handleAuthFailure}
              />
            )}
            {tab === "orders" && (
              <OrdersView
                token={token}
                refreshSignal={ordersRefresh}
                onNotify={notify}
                onAuthFailure={handleAuthFailure}
              />
            )}
            {tab === "mcp" && <McpHubView token={token} onNotify={notify} />}
          </div>

          <div className="desktop-cart-col">
            <CartDock
              token={token}
              cart={cart}
              onCartChange={setCart}
              onOrderPlaced={handleOrderPlaced}
              onNotify={notify}
              onAuthFailure={handleAuthFailure}
            />
          </div>
        </main>
      </div>

      {profileOpen && (
        <ProfileDrawer
          token={token}
          profile={profile}
          onClose={() => setProfileOpen(false)}
          onSaved={(updated) => {
            setProfile(updated);
            void loadCart(token);
            notify("Guardrail profile updated", "ok");
          }}
          onAuthFailure={handleAuthFailure}
        />
      )}

      {mobileCartOpen && (
        <div className="drawer-backdrop" onClick={() => setMobileCartOpen(false)}>
          <div className="drawer-panel" onClick={(e) => e.stopPropagation()} style={{ padding: 14 }}>
            <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 8 }}>
              <button type="button" className="icon-btn" onClick={() => setMobileCartOpen(false)} aria-label="Close cart">
                <IconX size={16} />
              </button>
            </div>
            <div style={{ overflowY: "auto" }}>
              <CartDock
                token={token}
                cart={cart}
                onCartChange={setCart}
                onOrderPlaced={handleOrderPlaced}
                onNotify={notify}
                onAuthFailure={handleAuthFailure}
              />
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className={`toast ${toast.tone}`} role="status">
          {toast.tone === "ok" ? <IconCheck size={15} /> : <IconShieldAlert size={15} />}
          {toast.msg}
        </div>
      )}
    </>
  );
}
