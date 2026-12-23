"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { clearSession, getConversationId, getToken } from "@/lib/session";
import { GenieEvent, streamChat } from "@/lib/sse";

type TraceStep = {
  id: number;
  name: string;
  args: Record<string, unknown>;
  status: "running" | "ok" | "failed";
  summary?: string;
};

type ChatMessage = {
  id: number;
  role: "user" | "assistant";
  text: string;
  trace: TraceStep[];
  error?: string;
};

type CartItem = { dish_id: string; name: string; quantity: number; unit_price: number; line_total: number };

type Cart = {
  items: CartItem[];
  subtotal: number;
  default_budget: number;
  over_budget: boolean;
  restaurant: { id: string; name: string; is_open: boolean } | null;
  eta_minutes: number | null;
  blocked_items: { dish_id: string; name: string; reason: string }[];
};

function summarise(name: string, result: { ok: boolean; data?: unknown; error?: { code: string; message: string } }): string {
  if (!result.ok) return `${result.error?.code ?? "error"}: ${result.error?.message ?? "failed"}`;
  const data = (result.data ?? {}) as Record<string, unknown>;
  switch (name) {
    case "search_restaurants":
      return `${data.count ?? 0} restaurants match`;
    case "get_menu":
      return `${data.count ?? 0} dishes you can eat`;
    case "add_to_cart":
    case "view_cart":
      return `cart has ${(data.items as unknown[] | undefined)?.length ?? 0} item(s)`;
    case "preview_order":
      return `preview: ${String(data.status)}`;
    case "place_order":
      return `order placed (${String(data.status)})`;
    case "track_order":
    case "cancel_order":
      return `status: ${String(data.status)}`;
    default:
      return "done";
  }
}

export default function ChatPage() {
  const router = useRouter();
  const [token, setTokenState] = useState<string | null>(null);
  const [conversationId, setConversationId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [cart, setCart] = useState<Cart | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const nextId = useRef(1);
  const logEnd = useRef<HTMLDivElement | null>(null);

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
        if (!handleAuthFailure(err)) setNotice("Could not load your cart. It will refresh after your next message.");
      }
    },
    [handleAuthFailure],
  );

  useEffect(() => {
    const stored = getToken();
    if (!stored) {
      router.replace("/");
      return;
    }
    setTokenState(stored);
    setConversationId(getConversationId());
    void loadCart(stored);
  }, [router, loadCart]);

  useEffect(() => {
    logEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = input.trim();
    if (!text || busy || !token) return;

    const userId = nextId.current++;
    const assistantId = nextId.current++;
    setMessages((prev) => [
      ...prev,
      { id: userId, role: "user", text, trace: [] },
      { id: assistantId, role: "assistant", text: "", trace: [] },
    ]);
    setInput("");
    setBusy(true);
    setNotice(null);

    const update = (mutate: (message: ChatMessage) => ChatMessage) =>
      setMessages((prev) => prev.map((m) => (m.id === assistantId ? mutate(m) : m)));

    const onEvent = (ev: GenieEvent) => {
      if (ev.type === "tool_call") {
        const stepId = nextId.current++;
        update((m) => ({ ...m, trace: [...m.trace, { id: stepId, name: ev.name, args: ev.args, status: "running" }] }));
      } else if (ev.type === "tool_result") {
        update((m) => {
          const index = m.trace.findIndex((s) => s.name === ev.name && s.status === "running");
          if (index === -1) return m;
          const trace = m.trace.slice();
          trace[index] = { ...trace[index], status: ev.ok ? "ok" : "failed", summary: summarise(ev.name, ev.result) };
          return { ...m, trace };
        });
      } else if (ev.type === "message") {
        update((m) => ({ ...m, text: ev.text }));
      } else if (ev.type === "error") {
        update((m) => ({ ...m, error: ev.message }));
      }
    };

    try {
      await streamChat(token, conversationId, text, onEvent);
      await loadCart(token);
    } catch (err) {
      if (handleAuthFailure(err)) return;
      const message = err instanceof ApiError ? err.message : "Could not reach Genie. Please try again.";
      update((m) => ({ ...m, error: message }));
    } finally {
      setBusy(false);
    }
  }

  if (!token) return null;

  return (
    <main>
      <div className="row">
        <div>
          <h1>Genie</h1>
          <p className="muted">Tell me what you want to eat. I will confirm before anything is ordered.</p>
        </div>
        <button className="secondary" onClick={signOut} type="button">Sign out</button>
      </div>

      <div className="chat-layout">
        <section className="card" aria-label="Conversation">
          <div className="log" aria-live="polite">
            {messages.length === 0 && (
              <p className="muted">Try: “order something spicy under 300 that arrives in 30 minutes, I am vegetarian”.</p>
            )}
            {messages.map((m) => (
              <div key={m.id} className={`bubble ${m.role}`}>
                {m.text || (m.role === "assistant" && busy ? "…" : "")}
                {m.error && <p className="error" role="alert">{m.error}</p>}
                {m.trace.length > 0 && (
                  <details className="trace">
                    <summary>Tool calls ({m.trace.length})</summary>
                    <ol>
                      {m.trace.map((step) => (
                        <li key={step.id}>
                          <strong>{step.name}</strong>{" "}
                          <span className={step.status === "ok" ? "ok" : step.status === "failed" ? "error" : ""}>
                            {step.status === "running" ? "running…" : step.summary}
                          </span>
                          <br />
                          <code>{JSON.stringify(step.args)}</code>
                        </li>
                      ))}
                    </ol>
                  </details>
                )}
              </div>
            ))}
            <div ref={logEnd} />
          </div>

          <form className="composer" onSubmit={send}>
            <label htmlFor="message" className="sr-only">Message</label>
            <textarea
              id="message"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask Genie…"
              maxLength={2000}
              rows={2}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
            />
            <button type="submit" disabled={busy || !input.trim()}>Send</button>
          </form>
          {notice && <p className="muted">{notice}</p>}
        </section>

        <aside className="card" aria-label="Cart">
          <h2>Your cart</h2>
          {!cart || cart.items.length === 0 ? (
            <p className="muted">Your cart is empty.</p>
          ) : (
            <>
              <p className="muted">
                {cart.restaurant?.name}
                {cart.restaurant && !cart.restaurant.is_open ? " (closed)" : ""}
              </p>
              <ul className="cart-list">
                {cart.items.map((item) => (
                  <li key={item.dish_id}>
                    <span>{item.quantity} × {item.name}</span>
                    <span>₹{item.line_total}</span>
                  </li>
                ))}
              </ul>
              <div className="total">
                <span>Subtotal</span>
                <span>₹{cart.subtotal}</span>
              </div>
              {cart.eta_minutes !== null && <p className="muted">Estimated arrival: about {cart.eta_minutes} min</p>}
              {cart.over_budget && <p className="error">Above your default budget of ₹{cart.default_budget}.</p>}
              {cart.blocked_items.length > 0 && (
                <p className="error">These items no longer match your profile and must be removed: {cart.blocked_items.map((b) => b.name).join(", ")}</p>
              )}
            </>
          )}
        </aside>
      </div>
    </main>
  );
}
