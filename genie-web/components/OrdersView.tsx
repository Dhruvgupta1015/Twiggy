"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Order, OrderStatus } from "@/lib/types";
import { IconCheck, IconClock, IconPackage, IconRefresh, IconShieldAlert, IconX } from "./Icons";

const STAGES: OrderStatus[] = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const STAGE_LABELS: Record<OrderStatus, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

const POLL_INTERVAL_MS = 15000;

type Props = {
  token: string;
  refreshSignal: number;
  onNotify: (msg: string, tone?: "ok" | "danger") => void;
  onAuthFailure: (err: unknown) => boolean;
};

export function OrdersView({ token, refreshSignal, onNotify, onAuthFailure }: Props) {
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);
  const [cancelling, setCancelling] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshNote, setRefreshNote] = useState<string | null>(null);

  const load = useCallback(
    async (isBackground = false) => {
      try {
        const res = await api<{ orders: Order[] }>("/api/orders", { token });
        setOrders(res.orders);
        setError(null);
        setRefreshNote(null);
      } catch (err) {
        if (onAuthFailure(err)) return;
        if (isBackground) {
          // Keep last known statuses and show a small non-blocking note.
          setRefreshNote("Could not refresh");
        } else {
          setError(err instanceof ApiError ? err.message : "Could not load orders.");
        }
      } finally {
        setLoading(false);
      }
    },
    [token, onAuthFailure],
  );

  useEffect(() => {
    void load(false);
  }, [load, refreshSignal]);

  // Poll every 15s while any order is active; stop when all are DELIVERED/CANCELLED or on unmount.
  useEffect(() => {
    const hasActive = orders.some((o) => o.status !== "DELIVERED" && o.status !== "CANCELLED");
    if (!hasActive) return;
    const timer = window.setInterval(() => void load(true), POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [orders, load]);

  async function cancelOrder(orderId: string) {
    setCancelling(orderId);
    try {
      const updated = await api<Order>(`/api/orders/${orderId}/cancel`, { method: "POST", token });
      setOrders((prev) => prev.map((o) => (o.order_id === orderId ? updated : o)));
      onNotify("Order cancelled.", "ok");
    } catch (err) {
      if (!onAuthFailure(err)) {
        onNotify(err instanceof ApiError ? err.message : "Cannot cancel order.", "danger");
      }
    } finally {
      setCancelling(null);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14, minWidth: 0 }}>
      <div className="glass" style={{ borderRadius: 18, padding: "16px 20px", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h2 className="font-display" style={{ margin: 0, fontSize: "1.45rem", fontWeight: 500 }}>Live Order Simulator</h2>
          <p style={{ margin: "3px 0 0", fontSize: "0.83rem", color: "var(--muted)" }}>
            Deterministic lifecycle driven by elapsed time — no background worker needed. Auto-refreshes every 15s.
          </p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          {refreshNote && (
            <span className="pill pill-warn" role="status">
              {refreshNote}
            </span>
          )}
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load(orders.length > 0)}>
            <IconRefresh size={14} /> Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="alert alert-danger">
          <IconShieldAlert size={15} /> {error}
        </div>
      )}

      {loading ? (
        <div className="skeleton" style={{ height: 180 }} />
      ) : orders.length === 0 ? (
        <div className="glass" style={{ borderRadius: 20, padding: "48px 24px", textAlign: "center" }}>
          <div style={{ color: "var(--muted)", marginBottom: 10 }}>
            <IconPackage size={32} />
          </div>
          <div style={{ fontWeight: 700, fontSize: "1.05rem" }}>No orders yet</div>
          <div style={{ fontSize: "0.84rem", color: "var(--muted)", marginTop: 4 }}>
            Build a cart with Genie or Explore, preview it to get a confirmation ID, and place your first order!
          </div>
        </div>
      ) : (
        orders.map((order) => {
          const isCancelled = order.status === "CANCELLED";
          const currentIndex = STAGES.indexOf(order.status);
          const canCancel = order.status === "PLACED" || order.status === "ACCEPTED";
          const placedAt = new Date(order.placed_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
          const expectedAt = new Date(order.expected_delivery_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
          const cancelledAt = order.cancelled_at
            ? new Date(order.cancelled_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
            : null;

          return (
            <div key={order.order_id} className="order-card glass">
              <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 9, flexWrap: "wrap" }}>
                    <h3 className="font-display" style={{ margin: 0, fontSize: "1.2rem", fontWeight: 500 }}>
                      {order.restaurant.name}
                    </h3>
                    <span className={`pill ${isCancelled ? "pill-danger" : order.status === "DELIVERED" ? "pill-ok" : "pill-accent"}`}>
                      {!isCancelled && order.status !== "DELIVERED" && <span className="live-dot warn" />}
                      {STAGE_LABELS[order.status]}
                    </span>
                  </div>
                  <div className="font-mono" style={{ fontSize: "0.72rem", color: "var(--muted)", marginTop: 4 }}>
                    Order {order.order_id.slice(0, 8)} · Placed {placedAt}
                    {!isCancelled && ` · Est. delivery ${expectedAt} (${order.eta_minutes}m)`}
                  </div>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <span className="font-mono" style={{ fontSize: "1.1rem", fontWeight: 700 }}>₹{order.subtotal}</span>
                  {canCancel && (
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      disabled={cancelling === order.order_id}
                      onClick={() => cancelOrder(order.order_id)}
                    >
                      {cancelling === order.order_id ? <span className="spinner" /> : <IconX size={13} />}
                      Cancel
                    </button>
                  )}
                </div>
              </div>

              {isCancelled ? (
                <div className="alert alert-danger order-cancelled-state" role="status">
                  <IconX size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>
                    <strong>Order cancelled</strong>
                    {cancelledAt ? ` at ${cancelledAt}` : ""}. It is no longer on the delivery timeline.
                  </span>
                </div>
              ) : (
                <div className="timeline-scroll">
                  <div className="timeline" role="list" aria-label="Order progress timeline">
                    {STAGES.map((stage, idx) => {
                      const done = idx < currentIndex || order.status === "DELIVERED";
                      const current = idx === currentIndex && order.status !== "DELIVERED";
                      return (
                        <div
                          key={stage}
                          role="listitem"
                          aria-current={current ? "step" : undefined}
                          className={`timeline-step ${done ? "done" : current ? "current" : ""}`}
                        >
                          <div className="timeline-node-row">
                            <span className={`timeline-dot ${done ? "done" : current ? "current" : ""}`}>
                              {done ? <IconCheck size={11} /> : null}
                            </span>
                            {idx < STAGES.length - 1 && (
                              <div className={`timeline-bar ${done ? "done" : current ? "current" : ""}`} />
                            )}
                          </div>
                          <span className="timeline-label">{STAGE_LABELS[stage]}</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div style={{ display: "flex", flexWrap: "wrap", gap: 7, paddingTop: 10, borderTop: "1px solid var(--border)" }}>
                {order.items.map((item) => (
                  <span key={item.dish_id} className="pill">
                    <span className="font-mono" style={{ color: "var(--accent)" }}>{item.quantity}×</span>
                    {item.name}
                    <span className="font-mono" style={{ color: "var(--muted)" }}>₹{item.line_total}</span>
                  </span>
                ))}
              </div>
              {!isCancelled && order.status !== "DELIVERED" && !canCancel && (
                <div style={{ fontSize: "0.73rem", color: "var(--muted)", marginTop: 9, display: "flex", alignItems: "center", gap: 5 }}>
                  <IconClock size={12} /> Preparation has started — cancellation is locked per rule R8.
                </div>
              )}
            </div>
          );
        })
      )}
    </div>
  );
}
