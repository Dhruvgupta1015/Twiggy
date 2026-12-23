"use client";

import { useEffect, useState } from "react";
import type { Cart, Order, PreviewResponse } from "@/lib/types";
import { api, ApiError } from "@/lib/api";
import {
  IconBag,
  IconCheck,
  IconClock,
  IconLock,
  IconMinus,
  IconPlus,
  IconShield,
  IconShieldAlert,
  IconTrash,
  IconZap,
} from "./Icons";

type Props = {
  token: string;
  cart: Cart | null;
  onCartChange: (cart: Cart) => void;
  onOrderPlaced: (order: Order) => void;
  onNotify: (msg: string, tone?: "ok" | "danger") => void;
  onAuthFailure: (err: unknown) => boolean;
};

export function CartDock({ token, cart, onCartChange, onOrderPlaced, onNotify, onAuthFailure }: Props) {
  const [busyDish, setBusyDish] = useState<string | null>(null);
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [placeBusy, setPlaceBusy] = useState(false);
  const [ackBudget, setAckBudget] = useState(false);
  const [ackHighValue, setAckHighValue] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);

  // Reset preview whenever cart contents change so stale confirmations never mislead.
  const cartSig = cart ? cart.items.map((i) => `${i.dish_id}:${i.quantity}`).join("|") : "";
  useEffect(() => {
    setPreview(null);
    setAckBudget(false);
    setAckHighValue(false);
    setLocalError(null);
  }, [cartSig]);

  // Countdown timer for confirmation_id expiry.
  useEffect(() => {
    if (!preview || preview.status !== "ready") {
      setSecondsLeft(null);
      return;
    }
    const tick = () => {
      const diff = Math.max(0, Math.floor((new Date(preview.expires_at).getTime() - Date.now()) / 1000));
      setSecondsLeft(diff);
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [preview]);

  async function updateQty(dishId: string, quantity: number) {
    setBusyDish(dishId);
    setLocalError(null);
    try {
      const updated = await api<Cart>("/api/cart/items", {
        method: "PUT",
        token,
        body: JSON.stringify({ dish_id: dishId, quantity, replace_restaurant: false }),
      });
      onCartChange(updated);
    } catch (err) {
      if (!onAuthFailure(err)) {
        setLocalError(err instanceof ApiError ? err.message : "Could not update cart item.");
      }
    } finally {
      setBusyDish(null);
    }
  }

  async function runPreview(overBudget = ackBudget, highValue = ackHighValue) {
    setPreviewBusy(true);
    setLocalError(null);
    try {
      const res = await api<PreviewResponse>("/api/orders/preview", {
        method: "POST",
        token,
        body: JSON.stringify({
          acknowledge_over_budget: overBudget,
          confirm_high_value: highValue,
        }),
      });
      setPreview(res);
    } catch (err) {
      if (!onAuthFailure(err)) {
        setLocalError(err instanceof ApiError ? err.message : "Could not preview order.");
      }
    } finally {
      setPreviewBusy(false);
    }
  }

  async function confirmPlace() {
    if (!preview || preview.status !== "ready") return;
    setPlaceBusy(true);
    setLocalError(null);
    try {
      const order = await api<Order>("/api/orders/place", {
        method: "POST",
        token,
        body: JSON.stringify({ confirmation_id: preview.confirmation_id }),
      });
      setPreview(null);
      onOrderPlaced(order);
      onNotify(`Order placed at ${order.restaurant.name}!`, "ok");
    } catch (err) {
      if (!onAuthFailure(err)) {
        setLocalError(err instanceof ApiError ? err.message : "Could not place order.");
        setPreview(null);
      }
    } finally {
      setPlaceBusy(false);
    }
  }

  const itemCount = cart?.items.reduce((sum, i) => sum + i.quantity, 0) ?? 0;
  const budget = cart?.default_budget ?? 500;
  const subtotal = cart?.subtotal ?? 0;
  const pct = budget > 0 ? Math.min(100, Math.round((subtotal / budget) * 100)) : subtotal > 0 ? 100 : 0;
  const fillClass = subtotal > 2000 || cart?.over_budget ? "danger" : pct >= 80 ? "warn" : "";

  const formatCountdown = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

  return (
    <aside className="cart-dock glass" aria-label="Live cart">
      <div className="cart-head">
        <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
          <span
            style={{
              width: 32,
              height: 32,
              borderRadius: 10,
              background: "var(--accent-soft)",
              border: "1px solid var(--accent-border)",
              color: "var(--accent)",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <IconBag size={16} />
          </span>
          <div>
            <div style={{ fontWeight: 700, fontSize: "0.95rem", lineHeight: 1.15 }}>Live Cart</div>
            <div style={{ fontSize: "0.73rem", color: "var(--muted)" }}>
              {itemCount === 0 ? "Empty" : `${itemCount} item${itemCount === 1 ? "" : "s"}`}
            </div>
          </div>
        </div>
        {cart?.restaurant && (
          <span className={`pill ${cart.restaurant.is_open ? "pill-ok" : "pill-danger"}`}>
            <span className={`live-dot ${cart.restaurant.is_open ? "" : "danger"}`} />
            {cart.restaurant.is_open ? "Open" : "Closed"}
          </span>
        )}
      </div>

      {!cart || cart.items.length === 0 ? (
        <div
          style={{
            padding: "28px 14px",
            textAlign: "center",
            borderRadius: 15,
            border: "1px dashed var(--border-strong)",
            background: "var(--bg-elev)",
          }}
        >
          <div style={{ color: "var(--muted)", marginBottom: 8 }}>
            <IconBag size={26} />
          </div>
          <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>Your cart is waiting</div>
          <div style={{ fontSize: "0.78rem", color: "var(--muted)", marginTop: 4 }}>
            Ask Genie to build an order or add dishes from Explore.
          </div>
        </div>
      ) : (
        <>
          <div
            style={{
              padding: "9px 11px",
              borderRadius: 12,
              background: "var(--bg-elev)",
              border: "1px solid var(--border)",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 8,
            }}
          >
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: "0.83rem", fontWeight: 700, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {cart.restaurant?.name}
              </div>
              {cart.eta_minutes !== null && (
                <div style={{ fontSize: "0.73rem", color: "var(--muted)", display: "flex", alignItems: "center", gap: 4, marginTop: 2 }}>
                  <IconClock size={12} /> ~{cart.eta_minutes} min ETA
                </div>
              )}
            </div>
            <span className="pill font-mono">{cart.restaurant?.id}</span>
          </div>

          <div className="budget-meter">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.75rem" }}>
              <span style={{ color: "var(--text-soft)", fontWeight: 600 }}>Budget Meter</span>
              <span className="font-mono" style={{ fontWeight: 700, color: cart.over_budget ? "var(--danger)" : "var(--text)" }}>
                ₹{subtotal} / ₹{budget}
              </span>
            </div>
            <div className="budget-track">
              <div className={`budget-fill ${fillClass}`} style={{ width: `${Math.max(4, pct)}%` }} />
            </div>
            {subtotal > 2000 && (
              <div style={{ fontSize: "0.71rem", color: "var(--warn)", marginTop: 6, display: "flex", alignItems: "center", gap: 4 }}>
                <IconLock size={11} /> Above ₹2,000 — high-value confirmation required
              </div>
            )}
          </div>

          {cart.blocked_items.length > 0 && (
            <div className="alert alert-danger">
              <IconShieldAlert size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>Blocked by your profile:</strong>{" "}
                {cart.blocked_items.map((b) => `${b.name} (${b.reason})`).join(", ")}. Remove before checkout.
              </div>
            </div>
          )}

          {cart.over_budget && (
            <div className="alert alert-warn">
              <IconShield size={15} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                ₹{subtotal - budget} above your default budget of ₹{budget}. Explicit confirmation will be asked at preview.
              </div>
            </div>
          )}

          <div className="cart-items">
            {cart.items.map((item) => (
              <div key={item.dish_id} className="cart-item-row">
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div style={{ fontSize: "0.83rem", fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {item.name}
                  </div>
                  <div className="font-mono" style={{ fontSize: "0.73rem", color: "var(--muted)" }}>
                    ₹{item.unit_price} each · ₹{item.line_total}
                  </div>
                </div>
                <div className="qty-stepper">
                  <button
                    type="button"
                    className="qty-btn"
                    disabled={busyDish === item.dish_id}
                    aria-label={`Decrease quantity of ${item.name}`}
                    onClick={() => updateQty(item.dish_id, item.quantity - 1)}
                  >
                    {item.quantity === 1 ? <IconTrash size={13} /> : <IconMinus size={13} />}
                  </button>
                  <span className="qty-val">{item.quantity}</span>
                  <button
                    type="button"
                    className="qty-btn"
                    disabled={busyDish === item.dish_id || item.quantity >= 20}
                    aria-label={`Increase quantity of ${item.name}`}
                    onClick={() => updateQty(item.dish_id, item.quantity + 1)}
                  >
                    <IconPlus size={13} />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="cart-totals">
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.8rem", color: "var(--muted)" }}>
              <span>Items subtotal</span>
              <span className="font-mono">₹{subtotal}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.98rem", fontWeight: 700 }}>
              <span>Total</span>
              <span className="font-mono">₹{subtotal}</span>
            </div>
            <div style={{ fontSize: "0.69rem", color: "var(--muted)" }}>
              Dataset has no delivery fee or tax — subtotal only.
            </div>
          </div>

          {localError && (
            <div className="alert alert-danger" role="alert">
              <IconShieldAlert size={15} style={{ flexShrink: 0, marginTop: 2 }} />
              <span>{localError}</span>
            </div>
          )}

          {!preview ? (
            <button
              type="button"
              className="btn btn-primary"
              style={{ width: "100%" }}
              disabled={previewBusy || cart.blocked_items.length > 0 || !cart.restaurant?.is_open}
              onClick={() => runPreview(false, false)}
            >
              {previewBusy ? <span className="spinner" /> : <IconShield size={16} />}
              Preview Order &amp; Lock Price
            </button>
          ) : preview.status === "needs_user_confirmation" ? (
            <div className="preview-card needs-confirm">
              <div style={{ fontWeight: 700, fontSize: "0.84rem", color: "var(--warn)", display: "flex", alignItems: "center", gap: 6 }}>
                <IconShieldAlert size={16} /> Explicit Confirmation Required
              </div>
              {preview.reasons.includes("over_budget") && (
                <label className="confirm-check">
                  <input type="checkbox" checked={ackBudget} onChange={(e) => setAckBudget(e.target.checked)} />
                  <span>I agree to place an order above my ₹{preview.default_budget} budget.</span>
                </label>
              )}
              {preview.reasons.includes("high_value_order") && (
                <label className="confirm-check">
                  <input type="checkbox" checked={ackHighValue} onChange={(e) => setAckHighValue(e.target.checked)} />
                  <span>I confirm this high-value order above ₹{preview.high_value_threshold}.</span>
                </label>
              )}
              <div style={{ display: "flex", gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  style={{ flex: 1 }}
                  disabled={
                    previewBusy ||
                    (preview.reasons.includes("over_budget") && !ackBudget) ||
                    (preview.reasons.includes("high_value_order") && !ackHighValue)
                  }
                  onClick={() => runPreview(ackBudget, ackHighValue)}
                >
                  {previewBusy ? <span className="spinner" /> : <IconCheck size={14} />}
                  Issue Confirmation ID
                </button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPreview(null)}>
                  Cancel
                </button>
              </div>
            </div>
          ) : (
            <div className="preview-card">
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                <span style={{ fontWeight: 700, fontSize: "0.82rem", color: "var(--ok)", display: "flex", alignItems: "center", gap: 5 }}>
                  <IconLock size={14} /> Ready to Place
                </span>
                {secondsLeft !== null && (
                  <span className="pill pill-ok font-mono" style={{ fontSize: "0.68rem" }}>
                    {secondsLeft > 0 ? `exp ${formatCountdown(secondsLeft)}` : "expired"}
                  </span>
                )}
              </div>
              <div
                className="font-mono"
                style={{
                  fontSize: "0.69rem",
                  background: "var(--code-bg)",
                  border: "1px solid var(--border)",
                  padding: "6px 8px",
                  borderRadius: 8,
                  color: "var(--text-soft)",
                  wordBreak: "break-all",
                }}
              >
                id: {preview.confirmation_id}
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  style={{ flex: 1 }}
                  disabled={placeBusy || secondsLeft === 0}
                  onClick={confirmPlace}
                >
                  {placeBusy ? <span className="spinner" /> : <IconZap size={14} />}
                  Place Order (₹{preview.subtotal})
                </button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPreview(null)}>
                  Back
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </aside>
  );
}
