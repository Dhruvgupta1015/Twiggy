"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { clearSession, getTheme, getToken, setTheme, setToken, type ThemeMode } from "@/lib/session";
import { ALL_ALLERGENS, ALL_CITIES, ALL_CUISINES, DIET_OPTIONS, type Diet } from "@/lib/types";
import {
  GenieMark,
  IconBarChart,
  IconEye,
  IconEyeOff,
  IconLock,
  IconMoon,
  IconShield,
  IconShieldAlert,
  IconSparkles,
  IconSun,
  IconZap,
} from "@/components/Icons";

type Mode = "login" | "signup" | "sandbox";

const PIPELINE = [
  {
    num: "01",
    title: "Profile Rules",
    detail: "Diet (veg / jain / egg / nonveg) and allergen matching run deterministically in SQL & Python before results leave the API.",
  },
  {
    num: "02",
    title: "Injection Shield",
    detail: "Restaurant descriptions (6 contain prompt injections in the dataset) are stripped at the data layer — never sent to the LLM.",
  },
  {
    num: "03",
    title: "Confirmation Lock",
    detail: "preview_order issues a single-use, cart-fingerprinted confirmation_id. Over-budget & >₹2,000 orders require explicit flags.",
  },
  {
    num: "04",
    title: "Atomic Placement",
    detail: "place_order consumes the confirmation inside BEGIN IMMEDIATE, snapshots prices, clears the cart, and rejects same-turn reuse.",
  },
];

export default function AuthPage() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("login");
  const [theme, setThemeState] = useState<ThemeMode>("dark");
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [activePipe, setActivePipe] = useState(0);

  // Auth form fields
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [name, setName] = useState("");

  // Quick sandbox (POST /api/eval/token) fields
  const [city, setCity] = useState<string>("Bengaluru");
  const [diet, setDiet] = useState<Diet>("veg");
  const [allergens, setAllergens] = useState<string[]>(["peanut"]);
  const [budget, setBudget] = useState<number>(500);

  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setThemeState(getTheme());
    if (getToken()) {
      router.replace("/chat");
      return;
    }
    api<{ status: string }>("/health")
      .then((res) => setApiOnline(res.status === "ok"))
      .catch(() => setApiOnline(false));
  }, [router]);

  function toggleTheme() {
    const next: ThemeMode = theme === "dark" ? "light" : "dark";
    setThemeState(next);
    setTheme(next);
  }

  function toggleAllergen(item: string) {
    setAllergens((prev) => (prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      let token: string;
      if (mode === "sandbox") {
        const res = await api<{ token: string }>("/api/eval/token", {
          method: "POST",
          body: JSON.stringify({ diet, allergens, city, budget: Math.max(0, Number(budget) || 0) }),
        });
        token = res.token;
      } else {
        const path = mode === "login" ? "/api/auth/login" : "/api/auth/signup";
        const body = mode === "login" ? { email, password } : { email, password, name: name.trim() || null };
        const res = await api<{ token: string }>(path, { method: "POST", body: JSON.stringify(body) });
        token = res.token;
      }
      clearSession();
      setToken(token);
      router.push("/chat");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the Twiggy API. Please check it is running.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="ambient-bg" />
      <div className="page-shell landing-wrap">
        <header className="landing-topbar">
          <div className="brand-lockup">
            <GenieMark size={38} />
            <div>
              <div className="brand-name">Twiggy Genie</div>
              <div className="brand-sub">MCP · Commerce · AI Agent</div>
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
            <Link href="/evals" className="btn btn-ghost btn-sm" style={{ textDecoration: "none" }}>
              <IconBarChart size={14} />
              Evals
            </Link>
            <span className={`pill ${apiOnline === true ? "pill-ok" : apiOnline === false ? "pill-danger" : ""}`}>
              <span className={`live-dot ${apiOnline === false ? "danger" : apiOnline === null ? "warn" : ""}`} />
              {apiOnline === true ? "API Online" : apiOnline === false ? "API Offline" : "Checking API…"}
            </span>
            <button type="button" className="icon-btn" onClick={toggleTheme} aria-label="Toggle color theme">
              {theme === "dark" ? <IconSun size={16} /> : <IconMoon size={16} />}
            </button>
          </div>
        </header>

        <main className="landing-grid">
          <section className="anim-fade-up">
            <span className="pill pill-accent">
              <IconSparkles size={13} /> India AI Open · Round 2 Build
            </span>

            <h1 className="hero-title">
              Crave it. Say it.
              <br />
              <span className="gradient-text">Ordered safely</span> in seconds.
            </h1>

            <p className="hero-lead">
              Order food from <strong>120 restaurants</strong> and <strong>3,000 dishes</strong> across 6 Indian cities through Genie’s streaming chat or any MCP assistant. Every diet, allergen, budget, and confirmation rule is enforced in code — never just the prompt.
            </p>

            <div className="stat-strip">
              <div className="stat-tile glass">
                <div className="stat-value gradient-text">120</div>
                <div className="stat-label">Dataset restaurants</div>
              </div>
              <div className="stat-tile glass">
                <div className="stat-value gradient-text">3,000</div>
                <div className="stat-label">Verified dishes</div>
              </div>
              <div className="stat-tile glass">
                <div className="stat-value gradient-text">11</div>
                <div className="stat-label">Typed MCP tools</div>
              </div>
              <div className="stat-tile glass">
                <div className="stat-value" style={{ color: "var(--ok)" }}>₹2,000</div>
                <div className="stat-label">High-value lock</div>
              </div>
            </div>

            <div className="pipeline-card glass">
              <div className="pipeline-header">
                <span style={{ fontSize: "0.78rem", fontWeight: 700, letterSpacing: "0.04em", textTransform: "uppercase", color: "var(--text-soft)", display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <IconShield size={14} style={{ color: "var(--ok)" }} /> Code-Enforced Guardrail Flow
                </span>
                <span className="pill font-mono" style={{ fontSize: "0.66rem" }}>POST /mcp</span>
              </div>
              <div className="pipeline-steps">
                {PIPELINE.map((step, idx) => (
                  <button
                    key={step.num}
                    type="button"
                    className={`pipeline-step ${activePipe === idx ? "active" : ""}`}
                    onClick={() => setActivePipe(idx)}
                  >
                    <div className="pipeline-step-num">{step.num}</div>
                    <div className="pipeline-step-title">{step.title}</div>
                  </button>
                ))}
              </div>
              <div className="pipeline-detail">
                <IconLock size={15} style={{ color: "var(--ok)", flexShrink: 0 }} />
                <span>{PIPELINE[activePipe].detail}</span>
              </div>
            </div>

            <div className="cuisine-marquee">
              {ALL_CUISINES.map((c) => (
                <span key={c} className="pill">{c}</span>
              ))}
            </div>
          </section>

          <section className="auth-panel glass-strong anim-fade-up" style={{ animationDelay: "0.08s" }}>
            <div style={{ marginBottom: 18 }}>
              <h2 className="font-display" style={{ margin: 0, fontSize: "1.65rem", fontWeight: 500, letterSpacing: "-0.02em" }}>
                {mode === "login" ? "Welcome back" : mode === "signup" ? "Create account" : "Instant Sandbox"}
              </h2>
              <p style={{ margin: "4px 0 0", fontSize: "0.84rem", color: "var(--muted)" }}>
                {mode === "login"
                  ? "Sign in to chat with Genie and manage your cart."
                  : mode === "signup"
                    ? "Your carts, orders, and chat history stay strictly isolated."
                    : "Calls POST /api/eval/token to launch a fresh isolated user right away."}
              </p>
            </div>

            <div className="seg-tabs" role="tablist">
              <button type="button" role="tab" aria-selected={mode === "login"} className={`seg-tab ${mode === "login" ? "active" : ""}`} onClick={() => { setMode("login"); setError(null); }}>
                Sign in
              </button>
              <button type="button" role="tab" aria-selected={mode === "signup"} className={`seg-tab ${mode === "signup" ? "active" : ""}`} onClick={() => { setMode("signup"); setError(null); }}>
                Sign up
              </button>
              <button type="button" role="tab" aria-selected={mode === "sandbox"} className={`seg-tab ${mode === "sandbox" ? "active" : ""}`} onClick={() => { setMode("sandbox"); setError(null); }}>
                Quick demo
              </button>
            </div>

            <form className="form-stack" onSubmit={submit}>
              {mode === "sandbox" ? (
                <>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                    <div>
                      <label className="field-label" htmlFor="sb-city">City</label>
                      <select id="sb-city" className="select" value={city} onChange={(e) => setCity(e.target.value)}>
                        {ALL_CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                      </select>
                    </div>
                    <div>
                      <label className="field-label" htmlFor="sb-budget">Budget (₹)</label>
                      <input id="sb-budget" type="number" min={0} max={100000} className="input font-mono" value={budget} onChange={(e) => setBudget(Number(e.target.value))} />
                    </div>
                  </div>
                  <div>
                    <div className="field-label">Diet Rule</div>
                    <div className="chip-grid">
                      {DIET_OPTIONS.map((opt) => (
                        <button key={opt.value} type="button" className={`chip ok ${diet === opt.value ? "selected" : ""}`} onClick={() => setDiet(opt.value)}>
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div>
                    <div className="field-label">Block Allergens</div>
                    <div className="chip-grid">
                      {ALL_ALLERGENS.map((a) => (
                        <button key={a} type="button" className={`chip allergen ${allergens.includes(a) ? "selected" : ""}`} onClick={() => toggleAllergen(a)}>
                          {a.replace("_", " ")}
                        </button>
                      ))}
                    </div>
                  </div>
                </>
              ) : (
                <>
                  {mode === "signup" && (
                    <div>
                      <label className="field-label" htmlFor="name">Full name</label>
                      <input id="name" className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} autoComplete="name" placeholder="Dhruv Gupta" />
                    </div>
                  )}
                  <div>
                    <label className="field-label" htmlFor="email">Email address</label>
                    <input id="email" type="email" className="input" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" placeholder="you@example.com" />
                  </div>
                  <div>
                    <label className="field-label" htmlFor="password">Password</label>
                    <div className="input-wrap">
                      <input
                        id="password"
                        type={showPw ? "text" : "password"}
                        className="input"
                        required
                        minLength={mode === "signup" ? 8 : 1}
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        autoComplete={mode === "login" ? "current-password" : "new-password"}
                        placeholder={mode === "signup" ? "At least 8 characters" : "Enter your password"}
                        style={{ paddingRight: 42 }}
                      />
                      <button type="button" className="input-eye" onClick={() => setShowPw((s) => !s)} aria-label={showPw ? "Hide password" : "Show password"}>
                        {showPw ? <IconEyeOff size={16} /> : <IconEye size={16} />}
                      </button>
                    </div>
                  </div>
                </>
              )}

              {error && (
                <div className="alert alert-danger" role="alert">
                  <IconShieldAlert size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{error}</span>
                </div>
              )}

              <button type="submit" className="btn btn-primary" style={{ width: "100%", marginTop: 4 }} disabled={busy}>
                {busy ? <span className="spinner" /> : mode === "sandbox" ? <IconZap size={16} /> : <IconSparkles size={16} />}
                {mode === "login" ? "Sign in to Genie" : mode === "signup" ? "Create account" : "Launch Fresh Sandbox User"}
              </button>

              <div style={{ fontSize: "0.73rem", color: "var(--muted)", textAlign: "center", lineHeight: 1.45 }}>
                Passwords hashed with <code className="font-mono">scrypt</code> · Tokens stored as <code className="font-mono">SHA-256</code>
              </div>
            </form>
          </section>
        </main>
      </div>
    </>
  );
}
