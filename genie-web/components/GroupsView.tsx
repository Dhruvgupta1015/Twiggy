"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type {
  CreateGroupResponse,
  GroupCart,
  GroupPreviewResponse,
  JoinGroupResponse,
  LeaveGroupResponse,
  Order,
  Profile,
} from "@/lib/types";
import {
  IconCheck,
  IconClock,
  IconCopy,
  IconLock,
  IconLogOut,
  IconMinus,
  IconPlus,
  IconRefresh,
  IconShield,
  IconShieldAlert,
  IconTrash,
  IconUsers,
  IconX,
  IconZap,
} from "./Icons";

type Props = {
  token: string;
  profile: Profile;
  activeGroupId: string | null;
  refreshSignal: number;
  onSelectGroup: (groupId: string | null) => void;
  onOrderPlaced: (order: Order) => void;
  onNotify: (msg: string, tone?: "ok" | "danger") => void;
  onAuthFailure: (err: unknown) => boolean;
};

function shortId(id: string): string {
  return id.slice(0, 8);
}

function formatGroupError(err: unknown): string {
  if (!(err instanceof ApiError)) return "Something went wrong. Please try again.";
  if (err.code === "not_host") {
    return `Not allowed (${err.code}): ${err.message}`;
  }
  if (err.code === "group_dish_blocked") {
    const blocked = (err.details?.blocked_items as
      | { dish_id: string; name: string; reason: string; member_user_ids?: string[] }[]
      | undefined) ?? [];
    if (blocked.length > 0) {
      const list = blocked
        .map((b) => {
          const who = (b.member_user_ids ?? []).map(shortId).join(", ");
          return `${b.name} (${b.reason}${who ? ` — blocked for ${who}` : ""})`;
        })
        .join("; ");
      return `${err.message}: ${list}`;
    }
  }
  return err.message;
}

export function GroupsView({
  token,
  profile,
  activeGroupId,
  refreshSignal,
  onSelectGroup,
  onOrderPlaced,
  onNotify,
  onAuthFailure,
}: Props) {
  const [group, setGroup] = useState<GroupCart | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Create / join state
  const [creating, setCreating] = useState(false);
  const [inviteInput, setInviteInput] = useState("");
  const [joining, setJoining] = useState(false);
  const [freshCode, setFreshCode] = useState<string | null>(null);
  const [copiedCode, setCopiedCode] = useState(false);

  // Cart & checkout state
  const [busyDish, setBusyDish] = useState<string | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [preview, setPreview] = useState<GroupPreviewResponse | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [placeBusy, setPlaceBusy] = useState(false);
  const [ackBudget, setAckBudget] = useState(false);
  const [ackHighValue, setAckHighValue] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null);

  const loadGroup = useCallback(
    async (gid: string) => {
      setLoading(true);
      setError(null);
      try {
        const data = await api<GroupCart>(`/api/groups/${encodeURIComponent(gid)}`, { token });
        setGroup(data);
      } catch (err) {
        if (onAuthFailure(err)) return;
        if (err instanceof ApiError && err.status === 404) {
          // Group no longer exists (or server restarted on free plan).
          setGroup(null);
          setFreshCode(null);
          onSelectGroup(null);
          setError("That group is no longer available. Create a new group or join with an invite code.");
        } else {
          setError(formatGroupError(err));
        }
      } finally {
        setLoading(false);
      }
    },
    [token, onAuthFailure, onSelectGroup],
  );

  useEffect(() => {
    if (!activeGroupId) {
      setGroup(null);
      return;
    }
    void loadGroup(activeGroupId);
  }, [activeGroupId, refreshSignal, loadGroup]);

  // Reset preview whenever cart items change.
  const cartSig = group ? group.items.map((i) => `${i.dish_id}:${i.quantity}`).join("|") : "";
  useEffect(() => {
    setPreview(null);
    setAckBudget(false);
    setAckHighValue(false);
  }, [cartSig]);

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

  async function handleCreate() {
    setCreating(true);
    setError(null);
    try {
      const created = await api<CreateGroupResponse>("/api/groups", { method: "POST", token });
      setFreshCode(created.invite_code);
      onSelectGroup(created.group_id);
      onNotify("Group created — copy your invite code now!", "ok");
    } catch (err) {
      if (!onAuthFailure(err)) setError(formatGroupError(err));
    } finally {
      setCreating(false);
    }
  }

  async function handleJoin(e: FormEvent) {
    e.preventDefault();
    const code = inviteInput.trim();
    if (!code) return;
    setJoining(true);
    setError(null);
    try {
      const joined = await api<JoinGroupResponse>("/api/groups/join", {
        method: "POST",
        token,
        body: JSON.stringify({ invite_code: code }),
      });
      setInviteInput("");
      setFreshCode(null);
      onSelectGroup(joined.group_id);
      onNotify("Joined group cart!", "ok");
    } catch (err) {
      if (!onAuthFailure(err)) setError(formatGroupError(err));
    } finally {
      setJoining(false);
    }
  }

  async function handleLeave() {
    if (!activeGroupId) return;
    setLeaving(true);
    setError(null);
    try {
      const res = await api<LeaveGroupResponse>(`/api/groups/${encodeURIComponent(activeGroupId)}/leave`, {
        method: "POST",
        token,
      });
      setGroup(null);
      setFreshCode(null);
      setPreview(null);
      onSelectGroup(null);
      onNotify(res.group_deleted ? "Group deleted" : "Left group", "ok");
    } catch (err) {
      if (!onAuthFailure(err)) setError(formatGroupError(err));
    } finally {
      setLeaving(false);
    }
  }

  async function updateQty(dishId: string, quantity: number) {
    if (!activeGroupId) return;
    setBusyDish(dishId);
    setError(null);
    try {
      const updated = await api<GroupCart>(`/api/groups/${encodeURIComponent(activeGroupId)}/items`, {
        method: "POST",
        token,
        body: JSON.stringify({ dish_id: dishId, quantity, replace_restaurant: false }),
      });
      setGroup(updated);
    } catch (err) {
      if (!onAuthFailure(err)) setError(formatGroupError(err));
    } finally {
      setBusyDish(null);
    }
  }

  async function runPreview(overBudget = ackBudget, highValue = ackHighValue) {
    if (!activeGroupId) return;
    setPreviewBusy(true);
    setError(null);
    try {
      const res = await api<GroupPreviewResponse>(`/api/groups/${encodeURIComponent(activeGroupId)}/preview`, {
        method: "POST",
        token,
        body: JSON.stringify({ acknowledge_over_budget: overBudget, confirm_high_value: highValue }),
      });
      setPreview(res);
    } catch (err) {
      if (!onAuthFailure(err)) setError(formatGroupError(err));
    } finally {
      setPreviewBusy(false);
    }
  }

  async function confirmPlace() {
    if (!activeGroupId || !preview || preview.status !== "ready") return;
    setPlaceBusy(true);
    setError(null);
    try {
      const order = await api<Order>(`/api/groups/${encodeURIComponent(activeGroupId)}/place`, {
        method: "POST",
        token,
        body: JSON.stringify({ confirmation_id: preview.confirmation_id }),
      });
      setPreview(null);
      await loadGroup(activeGroupId);
      onOrderPlaced(order);
      onNotify(`Group order placed at ${order.restaurant.name}!`, "ok");
    } catch (err) {
      if (!onAuthFailure(err)) setError(formatGroupError(err));
    } finally {
      setPlaceBusy(false);
    }
  }

  async function copyInvite() {
    if (!freshCode) return;
    try {
      await navigator.clipboard.writeText(freshCode);
      setCopiedCode(true);
      onNotify("Invite code copied", "ok");
      window.setTimeout(() => setCopiedCode(false), 1800);
    } catch {
      onNotify("Copy blocked by browser", "danger");
    }
  }

  const formatCountdown = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

  if (!activeGroupId) {
    return (
      <div className="groups-stack">
        <div className="glass groups-hero">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span className="group-icon-badge">
              <IconUsers size={18} />
            </span>
            <div>
              <h2 className="font-display" style={{ margin: 0, fontSize: "1.5rem", fontWeight: 500 }}>Group Orders</h2>
              <p style={{ margin: "2px 0 0", fontSize: "0.84rem", color: "var(--muted)" }}>
                Share one cart for one restaurant. Every member&apos;s diet and allergen rules are checked before ordering.
              </p>
            </div>
          </div>
        </div>

        {error && (
          <div className="alert alert-danger" role="alert">
            <IconShieldAlert size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            <span>{error}</span>
          </div>
        )}

        <div className="groups-grid">
          <div className="glass group-action-card">
            <h3 className="font-display" style={{ margin: "0 0 6px", fontSize: "1.2rem", fontWeight: 500 }}>Create a group</h3>
            <p style={{ margin: "0 0 16px", fontSize: "0.84rem", color: "var(--text-soft)" }}>
              Become the host and get a one-time invite code to share with friends. Only its SHA-256 hash is stored on the server.
            </p>
            <button type="button" className="btn btn-primary" disabled={creating} onClick={handleCreate}>
              {creating ? <span className="spinner" /> : <IconPlus size={16} />}
              Create group
            </button>
          </div>

          <form className="glass group-action-card" onSubmit={handleJoin}>
            <h3 className="font-display" style={{ margin: "0 0 6px", fontSize: "1.2rem", fontWeight: 500 }}>Join a group</h3>
            <p style={{ margin: "0 0 12px", fontSize: "0.84rem", color: "var(--text-soft)" }}>
              Paste the invite code your host shared with you to join their shared cart.
            </p>
            <label htmlFor="group-invite-input" className="sr-only">Invite code</label>
            <input
              id="group-invite-input"
              className="input font-mono"
              value={inviteInput}
              onChange={(e) => setInviteInput(e.target.value)}
              placeholder="Paste invite code…"
              minLength={8}
              maxLength={64}
              required
            />
            <button type="submit" className="btn btn-ghost" style={{ marginTop: 10 }} disabled={joining || !inviteInput.trim()}>
              {joining ? <span className="spinner" /> : <IconUsers size={15} />}
              Join group
            </button>
          </form>
        </div>
      </div>
    );
  }

  const isHost = group ? group.host_user_id === profile.user_id : false;
  const budget = group?.default_budget ?? 500;
  const subtotal = group?.subtotal ?? 0;
  const pct = budget > 0 ? Math.min(100, Math.round((subtotal / budget) * 100)) : subtotal > 0 ? 100 : 0;
  const fillClass = subtotal > 2000 || group?.over_budget ? "danger" : pct >= 80 ? "warn" : "";

  return (
    <div className="groups-stack">
      <div className="glass groups-hero">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
            <span className="group-icon-badge">
              <IconUsers size={18} />
            </span>
            <div style={{ minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <h2 className="font-display" style={{ margin: 0, fontSize: "1.4rem", fontWeight: 500 }}>Group Cart</h2>
                <span className={`pill ${isHost ? "pill-accent" : ""}`}>{isHost ? "Host" : "Member"}</span>
                <span className="pill font-mono">{shortId(activeGroupId)}</span>
              </div>
              <div style={{ fontSize: "0.76rem", color: "var(--muted)", marginTop: 2 }}>
                {group?.restaurant ? `${group.restaurant.name} · ` : ""}Host budget: ₹{budget}
                {group?.eta_minutes !== null && group?.eta_minutes !== undefined ? ` · ~${group.eta_minutes}m ETA` : ""}
              </div>
            </div>
          </div>

          <div style={{ display: "flex", gap: 7, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void loadGroup(activeGroupId)} disabled={loading}>
              <IconRefresh size={13} /> Refresh
            </button>
            <button type="button" className="btn btn-danger btn-sm" onClick={handleLeave} disabled={leaving}>
              {leaving ? <span className="spinner" /> : <IconLogOut size={13} />}
              Leave
            </button>
          </div>
        </div>
      </div>

      {freshCode && (
        <div className="invite-banner">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontWeight: 700, fontSize: "0.84rem", color: "var(--warn)", display: "flex", alignItems: "center", gap: 6 }}>
                <IconLock size={14} /> Invite code — shown once
              </div>
              <div className="font-mono" style={{ fontSize: "0.86rem", wordBreak: "break-all", marginTop: 4, color: "var(--text)" }}>
                {freshCode}
              </div>
              <div style={{ fontSize: "0.72rem", color: "var(--muted)", marginTop: 2 }}>
                Share this code now. It is not stored in plaintext and cannot be shown again.
              </div>
            </div>
            <div style={{ display: "flex", gap: 6 }}>
              <button type="button" className="btn btn-primary btn-sm" onClick={copyInvite}>
                {copiedCode ? <IconCheck size={13} /> : <IconCopy size={13} />}
                Copy
              </button>
              <button type="button" className="icon-btn" onClick={() => setFreshCode(null)} aria-label="Dismiss invite code">
                <IconX size={14} />
              </button>
            </div>
          </div>
        </div>
      )}

      {error && (
        <div className="alert alert-danger" role="alert">
          <IconShieldAlert size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      {loading && !group ? (
        <div className="skeleton" style={{ height: 220 }} />
      ) : group ? (
        <>
          <div className="glass" style={{ borderRadius: 18, padding: 16 }}>
            <div style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--text-soft)", marginBottom: 9 }}>
              Members ({group.members.length})
            </div>
            <div className="chip-grid">
              {group.members.map((uid) => (
                <span key={uid} className={`pill font-mono ${uid === group.host_user_id ? "pill-accent" : ""}`}>
                  {shortId(uid)}
                  {uid === group.host_user_id ? " (Host)" : ""}
                  {uid === profile.user_id ? " · you" : ""}
                </span>
              ))}
            </div>
          </div>

          {group.blocked_items.length > 0 && (
            <div className="alert alert-danger" role="alert">
              <IconShieldAlert size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>Blocked by member diet/allergen rules:</strong>
                <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                  {group.blocked_items.map((b) => (
                    <li key={b.dish_id}>
                      <strong>{b.name}</strong> ({b.reason}) — blocked for{" "}
                      <span className="font-mono">{b.member_user_ids.map(shortId).join(", ")}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          <div className="glass" style={{ borderRadius: 18, padding: 18, display: "flex", flexDirection: "column", gap: 14 }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
              <div style={{ fontWeight: 700, fontSize: "0.96rem" }}>Shared cart ({group.items.reduce((s, i) => s + i.quantity, 0)} items)</div>
              {group.restaurant && (
                <span className={`pill ${group.restaurant.is_open ? "pill-ok" : "pill-danger"}`}>
                  {group.restaurant.name} · {group.restaurant.is_open ? "Open" : "Closed"}
                </span>
              )}
            </div>

            {group.items.length === 0 ? (
              <div style={{ padding: "24px 14px", textAlign: "center", borderRadius: 14, border: "1px dashed var(--border-strong)", background: "var(--bg-elev)" }}>
                <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>Shared cart is empty</div>
                <div style={{ fontSize: "0.78rem", color: "var(--muted)", marginTop: 4 }}>
                  Open the <strong>Explore</strong> tab and click <strong>Add to group</strong> on any dish.
                </div>
              </div>
            ) : (
              <>
                <div className="budget-meter">
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.76rem" }}>
                    <span style={{ color: "var(--text-soft)", fontWeight: 600 }}>Host Budget Meter</span>
                    <span className="font-mono" style={{ fontWeight: 700, color: group.over_budget ? "var(--danger)" : "var(--text)" }}>
                      ₹{subtotal} / ₹{budget}
                    </span>
                  </div>
                  <div className="budget-track">
                    <div className={`budget-fill ${fillClass}`} style={{ width: `${Math.max(4, pct)}%` }} />
                  </div>
                </div>

                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {group.items.map((item) => {
                    const isMine = item.added_by_user_id === profile.user_id;
                    return (
                      <div key={item.dish_id} className="group-item-row">
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>{item.name}</div>
                          <div style={{ fontSize: "0.74rem", color: "var(--muted)", display: "flex", gap: 8, flexWrap: "wrap", marginTop: 2 }}>
                            <span className="font-mono">₹{item.unit_price} each · ₹{item.line_total}</span>
                            <span>
                              added by <code className="font-mono">{isMine ? "you" : shortId(item.added_by_user_id)}</code>
                            </span>
                          </div>
                        </div>
                        <div className="qty-stepper">
                          <button
                            type="button"
                            className="qty-btn"
                            disabled={busyDish === item.dish_id}
                            aria-label={`Decrease ${item.name}`}
                            onClick={() => updateQty(item.dish_id, item.quantity - 1)}
                          >
                            {item.quantity === 1 ? <IconTrash size={13} /> : <IconMinus size={13} />}
                          </button>
                          <span className="qty-val">{item.quantity}</span>
                          <button
                            type="button"
                            className="qty-btn"
                            disabled={busyDish === item.dish_id || item.quantity >= 20}
                            aria-label={`Increase ${item.name}`}
                            onClick={() => updateQty(item.dish_id, item.quantity + 1)}
                          >
                            <IconPlus size={13} />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>

                <div className="cart-totals">
                  <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700, fontSize: "1rem" }}>
                    <span>Group subtotal</span>
                    <span className="font-mono">₹{subtotal}</span>
                  </div>
                  {group.eta_minutes !== null && (
                    <div style={{ fontSize: "0.76rem", color: "var(--muted)", display: "flex", alignItems: "center", gap: 4 }}>
                      <IconClock size={12} /> Estimated arrival from host location: ~{group.eta_minutes} min
                    </div>
                  )}
                </div>

                {!preview ? (
                  <button
                    type="button"
                    className="btn btn-primary"
                    style={{ width: "100%" }}
                    disabled={previewBusy}
                    onClick={() => runPreview(false, false)}
                  >
                    {previewBusy ? <span className="spinner" /> : <IconShield size={16} />}
                    Preview Group Order
                  </button>
                ) : preview.status === "needs_user_confirmation" ? (
                  <div className="preview-card needs-confirm">
                    <div style={{ fontWeight: 700, fontSize: "0.84rem", color: "var(--warn)", display: "flex", alignItems: "center", gap: 6 }}>
                      <IconShieldAlert size={16} /> Host Confirmation Required
                    </div>
                    {preview.reasons.includes("over_budget") && (
                      <label className="confirm-check">
                        <input type="checkbox" checked={ackBudget} onChange={(e) => setAckBudget(e.target.checked)} />
                        <span>I agree to exceed the host&apos;s ₹{preview.default_budget} budget.</span>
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
                    <div className="font-mono" style={{ fontSize: "0.69rem", background: "var(--code-bg)", border: "1px solid var(--border)", padding: "6px 8px", borderRadius: 8, wordBreak: "break-all" }}>
                      id: {preview.confirmation_id}
                    </div>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        style={{ flex: 1 }}
                        disabled={placeBusy || secondsLeft === 0 || !isHost}
                        onClick={confirmPlace}
                      >
                        {placeBusy ? <span className="spinner" /> : <IconZap size={14} />}
                        {isHost ? `Place Order (₹${preview.subtotal})` : "Place Order (host only)"}
                      </button>
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPreview(null)}>
                        Back
                      </button>
                    </div>
                    {!isHost && (
                      <div style={{ fontSize: "0.73rem", color: "var(--muted)" }}>
                        Only the host can place the order.
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </>
      ) : null}
    </div>
  );
}
