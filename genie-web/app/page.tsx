"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { clearSession, getToken, setToken } from "@/lib/session";

type Mode = "login" | "signup";

export default function AuthPage() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (getToken()) router.replace("/chat");
  }, [router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const path = mode === "login" ? "/api/auth/login" : "/api/auth/signup";
      const body = mode === "login" ? { email, password } : { email, password, name: name || null };
      const result = await api<{ token: string }>(path, { method: "POST", body: JSON.stringify(body) });
      clearSession();
      setToken(result.token);
      router.push("/chat");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <div className="auth card">
        <h1>{mode === "login" ? "Sign in to Twiggy" : "Create your Twiggy account"}</h1>
        <p className="muted">Order food by chatting with Genie.</p>
        <form onSubmit={submit}>
          {mode === "signup" && (
            <>
              <label htmlFor="name">Name</label>
              <input id="name" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} autoComplete="name" />
            </>
          )}
          <label htmlFor="email">Email</label>
          <input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            required
            minLength={mode === "signup" ? 8 : 1}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
          />
          {error && <p className="error" role="alert">{error}</p>}
          <div className="row" style={{ marginTop: 16 }}>
            <button type="submit" disabled={busy}>{mode === "login" ? "Sign in" : "Create account"}</button>
            <button
              type="button"
              className="secondary"
              onClick={() => {
                setMode(mode === "login" ? "signup" : "login");
                setError(null);
              }}
            >
              {mode === "login" ? "New here? Sign up" : "Have an account? Sign in"}
            </button>
          </div>
        </form>
      </div>
    </main>
  );
}
