"use client";

import { FormEvent, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { ALL_ALLERGENS, ALL_CITIES, DIET_OPTIONS, type Diet, type Profile } from "@/lib/types";
import { IconCheck, IconShield, IconShieldAlert, IconX } from "./Icons";

type Props = {
  token: string;
  profile: Profile;
  onClose: () => void;
  onSaved: (profile: Profile) => void;
  onAuthFailure: (err: unknown) => boolean;
};

export function ProfileDrawer({ token, profile, onClose, onSaved, onAuthFailure }: Props) {
  const [city, setCity] = useState(profile.city ?? "Bengaluru");
  const [address, setAddress] = useState(profile.address ?? "");
  const [diet, setDiet] = useState<Diet>(profile.diet);
  const [allergens, setAllergens] = useState<string[]>(profile.allergens);
  const [budget, setBudget] = useState<number>(profile.default_budget);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toggleAllergen(item: string) {
    setAllergens((prev) => (prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const updated = await api<Profile>("/api/profile", {
        method: "PUT",
        token,
        body: JSON.stringify({
          city,
          address: address.trim() || null,
          lat: profile.lat,
          lng: profile.lng,
          diet,
          allergens,
          default_budget: Math.max(0, Number(budget) || 0),
        }),
      });
      onSaved(updated);
      onClose();
    } catch (err) {
      if (!onAuthFailure(err)) {
        setError(err instanceof ApiError ? err.message : "Could not save profile.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="drawer-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="Profile and guardrails">
      <form className="drawer-panel" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <div className="drawer-head">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span
              style={{
                width: 34,
                height: 34,
                borderRadius: 10,
                background: "var(--ok-soft)",
                border: "1px solid var(--ok-border)",
                color: "var(--ok)",
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <IconShield size={17} />
            </span>
            <div>
              <div style={{ fontWeight: 700, fontSize: "1rem" }}>Guardrail Profile</div>
              <div style={{ fontSize: "0.75rem", color: "var(--muted)" }}>{profile.email}</div>
            </div>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <IconX size={16} />
          </button>
        </div>

        <div className="drawer-body">
          <div>
            <label className="field-label" htmlFor="prof-city">Delivery City</label>
            <select id="prof-city" className="select" value={city} onChange={(e) => setCity(e.target.value)}>
              {ALL_CITIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="field-label" htmlFor="prof-address">Delivery Address (optional)</label>
            <input
              id="prof-address"
              className="input"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              maxLength={300}
              placeholder="e.g. Indiranagar 100 Feet Road"
            />
          </div>

          <div>
            <div className="field-label">Diet Rule (enforced in code)</div>
            <div className="diet-grid">
              {DIET_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  className={`diet-card ${diet === opt.value ? "selected" : ""}`}
                  onClick={() => setDiet(opt.value)}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span style={{ fontWeight: 700, fontSize: "0.86rem" }}>{opt.label}</span>
                    <span className={`pill ${diet === opt.value ? "pill-ok" : ""}`} style={{ fontSize: "0.62rem", padding: "2px 6px" }}>
                      {opt.badge}
                    </span>
                  </div>
                  <div style={{ fontSize: "0.72rem", color: "var(--muted)", marginTop: 4 }}>{opt.rule}</div>
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="field-label">Allergens to Block (case-insensitive)</div>
            <div className="chip-grid">
              {ALL_ALLERGENS.map((a) => {
                const active = allergens.includes(a);
                return (
                  <button
                    key={a}
                    type="button"
                    className={`chip allergen ${active ? "selected" : ""}`}
                    onClick={() => toggleAllergen(a)}
                  >
                    {active ? <IconShieldAlert size={12} /> : null}
                    {a.replace("_", " ")}
                  </button>
                );
              })}
            </div>
            <div style={{ fontSize: "0.72rem", color: "var(--muted)", marginTop: 6 }}>
              Dishes containing any selected allergen are hidden from search/menus and refused by <code className="font-mono">add_to_cart</code>.
            </div>
          </div>

          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <label className="field-label" htmlFor="prof-budget" style={{ marginBottom: 0 }}>Default Budget (₹)</label>
              <span className="font-mono" style={{ fontWeight: 700, fontSize: "0.95rem", color: "var(--accent)" }}>₹{budget}</span>
            </div>
            <input
              type="range"
              min={100}
              max={3000}
              step={50}
              value={Math.min(3000, budget)}
              onChange={(e) => setBudget(Number(e.target.value))}
              style={{ width: "100%", marginTop: 10, accentColor: "var(--accent)" }}
            />
            <input
              id="prof-budget"
              type="number"
              className="input font-mono"
              min={0}
              max={1000000}
              value={budget}
              onChange={(e) => setBudget(Number(e.target.value))}
              style={{ marginTop: 8 }}
            />
          </div>

          {error && (
            <div className="alert alert-danger" role="alert">
              <IconShieldAlert size={15} />
              <span>{error}</span>
            </div>
          )}
        </div>

        <div className="drawer-foot">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? <span className="spinner" /> : <IconCheck size={16} />}
            Save Guardrails
          </button>
        </div>
      </form>
    </div>
  );
}
