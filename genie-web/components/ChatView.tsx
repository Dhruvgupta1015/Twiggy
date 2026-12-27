"use client";

import { FormEvent, Fragment, ReactNode, useEffect, useRef, useState } from "react";
import type { Profile } from "@/lib/types";
import { GenieMark, IconCheck, IconCompass, IconMic, IconSend, IconShieldAlert, IconSparkles, IconTrash } from "./Icons";
import { WeatherStrip } from "./WeatherStrip";

type SpeechRecognitionEventLike = {
  results: ArrayLike<{
    isFinal: boolean;
    0: { transcript: string };
  }>;
};

type SpeechRecognitionErrorEventLike = {
  error: string;
};

type SpeechRecognitionLike = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

function voiceErrorMessage(code: string): string {
  switch (code) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone permission denied.";
    case "no-speech":
      return "No speech detected. Try again.";
    case "audio-capture":
      return "No microphone found.";
    case "network":
      return "Speech service unavailable.";
    case "aborted":
      return "";
    default:
      return "Could not capture voice input.";
  }
}

export type TraceStep = {
  id: number;
  name: string;
  args: Record<string, unknown>;
  status: "running" | "ok" | "failed";
  summary?: string;
  result?: unknown;
};

export type ChatMessage = {
  id: number;
  role: "user" | "assistant";
  text: string;
  trace: TraceStep[];
  error?: string;
  errorCode?: string;
};

function renderInline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code key={idx}>{part.slice(1, -1)}</code>;
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

function RichText({ text }: { text: string }) {
  const blocks = text.split(/\n{2,}/);
  return (
    <div className="msg-text">
      {blocks.map((block, bIdx) => {
        const lines = block.split("\n");
        const isList = lines.every((l) => /^[-*•]\s+/.test(l.trim()));
        if (isList) {
          return (
            <ul key={bIdx}>
              {lines.map((l, lIdx) => (
                <li key={lIdx}>{renderInline(l.trim().replace(/^[-*•]\s+/, ""))}</li>
              ))}
            </ul>
          );
        }
        return (
          <p key={bIdx}>
            {lines.map((l, lIdx) => (
              <Fragment key={lIdx}>
                {lIdx > 0 && <br />}
                {renderInline(l)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}

const STARTERS = [
  { kicker: "Fast & Spicy", text: "Find something spicy under ₹300 that arrives in 35 minutes" },
  { kicker: "Top Rated", text: "Show me the best-rated open Biryani places in my city" },
  { kicker: "Safe Cart", text: "What is currently in my cart and does it fit my budget?" },
  { kicker: "Multi-turn", text: "Suggest a high-rated North Indian dinner under ₹500" },
];

type Props = {
  profile: Profile;
  messages: ChatMessage[];
  input: string;
  busy: boolean;
  onInputChange: (val: string) => void;
  onSend: (text?: string) => void;
  onNewChat: () => void;
  onOpenExplore: () => void;
};

export function ChatView({
  profile,
  messages,
  input,
  busy,
  onInputChange,
  onSend,
  onNewChat,
  onOpenExplore,
}: Props) {
  const logEnd = useRef<HTMLDivElement | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const inputRef = useRef(input);
  const onInputChangeRef = useRef(onInputChange);
  const [expandedJson, setExpandedJson] = useState<Record<number, boolean>>({});
  const [voiceSupported, setVoiceSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  useEffect(() => {
    inputRef.current = input;
  }, [input]);

  useEffect(() => {
    onInputChangeRef.current = onInputChange;
  }, [onInputChange]);

  useEffect(() => {
    setVoiceSupported(getSpeechRecognitionCtor() !== null);
    return () => {
      const rec = recognitionRef.current;
      recognitionRef.current = null;
      if (rec) {
        rec.onresult = null;
        rec.onerror = null;
        rec.onend = null;
        try {
          rec.abort();
        } catch {
          // ignored during unmount cleanup
        }
      }
    };
  }, []);

  function stopListening() {
    const rec = recognitionRef.current;
    recognitionRef.current = null;
    if (rec) {
      try {
        rec.stop();
      } catch {
        // ignored if already stopped
      }
    }
    setListening(false);
  }

  function toggleVoice() {
    if (listening) {
      stopListening();
      return;
    }
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) return;
    setVoiceError(null);
    try {
      const rec = new Ctor();
      rec.lang = "en-IN";
      rec.interimResults = false;
      rec.continuous = false;
      rec.onresult = (event) => {
        const last = event.results[event.results.length - 1];
        if (!last || !last.isFinal) return;
        const transcript = last[0]?.transcript?.trim();
        if (!transcript) return;
        const current = inputRef.current;
        const separator = current && !/\s$/.test(current) ? " " : "";
        onInputChangeRef.current(`${current}${separator}${transcript}`);
      };
      rec.onerror = (event) => {
        const msg = voiceErrorMessage(event.error);
        if (msg) setVoiceError(msg);
        recognitionRef.current = null;
        setListening(false);
      };
      rec.onend = () => {
        recognitionRef.current = null;
        setListening(false);
      };
      recognitionRef.current = rec;
      setListening(true);
      rec.start();
    } catch {
      recognitionRef.current = null;
      setListening(false);
      setVoiceError("Could not start voice input.");
    }
  }

  useEffect(() => {
    logEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, busy]);

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onSend();
  }

  return (
    <section className="chat-panel glass" aria-label="Genie AI chat">
      <div className="chat-header">
        <div style={{ display: "flex", alignItems: "center", gap: 11, minWidth: 0 }}>
          <GenieMark size={34} />
          <div style={{ minWidth: 0 }}>
            <div style={{ fontWeight: 700, fontSize: "0.96rem", display: "flex", alignItems: "center", gap: 7 }}>
              Genie Assistant
              <span className="pill pill-ok" style={{ fontSize: "0.62rem", padding: "2px 7px" }}>
                <span className="live-dot" /> SSE Stream
              </span>
            </div>
            <div style={{ fontSize: "0.73rem", color: "var(--muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              Enforcing {profile.diet}
              {profile.allergens.length > 0 ? ` · no ${profile.allergens.join(", ")}` : ""}
              {` · ₹${profile.default_budget} budget`}
            </div>
          </div>
        </div>

        <button type="button" className="btn btn-ghost btn-sm" onClick={onNewChat} disabled={busy || messages.length === 0}>
          <IconTrash size={13} /> New chat
        </button>
      </div>

      <div className="chat-log" aria-live="polite">
        {messages.length === 0 ? (
          <div className="chat-empty">
            <div className="anim-float" style={{ display: "inline-flex" }}>
              <GenieMark size={58} />
            </div>
            <h1 className="chat-empty-title">
              What are you craving in <span className="gradient-text">{profile.city ?? "your city"}</span>?
            </h1>
            <p style={{ margin: 0, color: "var(--text-soft)", fontSize: "0.94rem" }}>
              I use the exact same 8 MCP tools as Claude &amp; ChatGPT. Every dish is filtered in code for your diet and allergens — and I always ask before placing an order.
            </p>
            <div className="prompt-grid">
              {STARTERS.map((s) => (
                <button key={s.kicker} type="button" className="prompt-card" onClick={() => onSend(s.text)}>
                  <span className="prompt-card-kicker">{s.kicker}</span>
                  <span className="prompt-card-text">{s.text}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <div key={m.id} className={`msg-row ${m.role}`}>
              {m.role === "assistant" && (
                <div className="msg-avatar" style={{ background: "var(--accent-soft)", border: "1px solid var(--accent-border)", color: "var(--accent)" }}>
                  <IconSparkles size={15} />
                </div>
              )}

              <div className={`msg-bubble ${m.role}`}>
                {m.text ? (
                  <RichText text={m.text} />
                ) : m.role === "assistant" && busy && !m.error ? (
                  <div className="typing-dots" aria-label="Genie is thinking">
                    <span />
                    <span />
                    <span />
                  </div>
                ) : null}

                {m.trace.length > 0 && (
                  <details className="trace-box" open={busy && m.trace.some((s) => s.status === "running")}>
                    <summary className="trace-toggle">
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <IconSparkles size={13} style={{ color: "var(--accent)" }} />
                        Tool trace ({m.trace.length} call{m.trace.length === 1 ? "" : "s"})
                      </span>
                      <span className="font-mono" style={{ fontSize: "0.7rem", color: "var(--muted)" }}>
                        {m.trace.every((s) => s.status === "ok") ? "all ok" : m.trace.some((s) => s.status === "running") ? "streaming…" : "review"}
                      </span>
                    </summary>
                    <ol className="trace-list">
                      {m.trace.map((step) => {
                        const openJson = !!expandedJson[step.id];
                        return (
                          <li key={step.id} className={`trace-step ${step.status}`}>
                            <div className="trace-step-head">
                              <span className="trace-tool-name">{step.name}</span>
                              <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                                <span
                                  className={`pill ${step.status === "ok" ? "pill-ok" : step.status === "failed" ? "pill-danger" : "pill-accent"}`}
                                  style={{ fontSize: "0.65rem", padding: "2px 7px" }}
                                >
                                  {step.status === "ok" && <IconCheck size={10} />}
                                  {step.status === "running" ? "running…" : step.summary ?? step.status}
                                </span>
                                <button
                                  type="button"
                                  className="btn btn-ghost btn-sm"
                                  style={{ padding: "3px 7px", fontSize: "0.66rem", borderRadius: 7 }}
                                  onClick={() => setExpandedJson((prev) => ({ ...prev, [step.id]: !openJson }))}
                                >
                                  {openJson ? "Hide JSON" : "JSON"}
                                </button>
                              </div>
                            </div>
                            {openJson && (
                              <pre className="trace-json">
                                {`args:\n${JSON.stringify(step.args, null, 2)}${
                                  step.result !== undefined ? `\n\nresult:\n${JSON.stringify(step.result, null, 2)}` : ""
                                }`}
                              </pre>
                            )}
                          </li>
                        );
                      })}
                    </ol>
                  </details>
                )}

                {m.error && (
                  <div className={`alert ${m.errorCode === "llm_not_configured" ? "alert-warn" : "alert-danger"}`} style={{ marginTop: m.text ? 10 : 0 }} role="alert">
                    <IconShieldAlert size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                    <div>
                      <div style={{ fontWeight: 700, marginBottom: 2 }}>
                        {m.errorCode === "llm_not_configured" ? "Gemini API key not configured" : "Genie error"}
                      </div>
                      <div>{m.error}</div>
                      {m.errorCode === "llm_not_configured" && (
                        <button type="button" className="btn btn-ghost btn-sm" style={{ marginTop: 9 }} onClick={onOpenExplore}>
                          <IconCompass size={13} /> Browse &amp; Order via Explore instead
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </div>
          ))
        )}
        <div ref={logEnd} />
      </div>

      <WeatherStrip city={profile.city} onPick={onInputChange} />

      <form className="composer-wrap" onSubmit={handleSubmit}>
        <div className="composer-box">
          <label htmlFor="genie-message" className="sr-only">Message Genie</label>
          <textarea
            id="genie-message"
            className="composer-input"
            value={input}
            onChange={(e) => onInputChange(e.target.value)}
            placeholder="Ask Genie — e.g. 'make it two' or 'swap for something less spicy'…"
            maxLength={2000}
            rows={1}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                onSend();
              }
            }}
          />
          {voiceSupported && (
            <button
              type="button"
              className={`mic-btn ${listening ? "listening" : ""}`}
              aria-label="Speak your message"
              aria-pressed={listening}
              title={listening ? "Stop listening" : "Speak your message (en-IN)"}
              disabled={busy}
              onClick={toggleVoice}
            >
              <IconMic size={16} />
            </button>
          )}
          <button type="submit" className="btn btn-primary btn-sm" disabled={busy || !input.trim()} style={{ padding: "10px 15px" }}>
            {busy ? <span className="spinner" /> : <IconSend size={15} />}
            Send
          </button>
        </div>
        <div className="composer-hint">
          <span>
            {listening ? (
              <span className="mic-hint listening">Listening… click mic to stop</span>
            ) : voiceError ? (
              <span className="mic-hint error" role="alert">{voiceError}</span>
            ) : (
              "Press Enter to send · Shift+Enter for new line"
            )}
          </span>
          <span>Same-turn order placement blocked in code</span>
        </div>
      </form>
    </section>
  );
}
