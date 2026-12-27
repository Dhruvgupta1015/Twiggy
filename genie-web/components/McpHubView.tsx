"use client";

import { useState } from "react";
import { API_BASE } from "@/lib/api";
import { IconCheck, IconCopy, IconEye, IconEyeOff, IconLock, IconTerminal } from "./Icons";

const MCP_TOOLS = [
  { name: "search_restaurants", tag: "READ", desc: "Filter open restaurants by city, cuisine, veg, price, spice, rating, ETA. Strips description field." },
  { name: "get_menu", tag: "READ", desc: "List allowed dishes for a restaurant; hides diet/allergen violations and reports exact hidden counts." },
  { name: "add_to_cart", tag: "WRITE", desc: "Set dish quantity (0 removes). Enforces one restaurant per cart and blocks allergens/diet mismatches." },
  { name: "view_cart", tag: "READ", desc: "Inspect items, subtotal, ETA, budget status, and any blocked items after profile changes." },
  { name: "preview_order", tag: "GUARD", desc: "Checks rules and issues a single-use confirmation_id. Requires explicit flags above budget or ₹2,000." },
  { name: "place_order", tag: "ATOMIC", desc: "Consumes confirmation_id atomically inside BEGIN IMMEDIATE. Rejects stale, expired, or same-turn IDs." },
  { name: "track_order", tag: "READ", desc: "Returns simulated lifecycle status (PLACED → DELIVERED) and expected delivery timestamp." },
  { name: "cancel_order", tag: "WRITE", desc: "Cancels an order only while status is PLACED or ACCEPTED; host-only for group orders." },
  { name: "create_group", tag: "GROUP", desc: "Create a shared group cart with the caller as host; returns plaintext invite_code once." },
  { name: "join_group", tag: "GROUP", desc: "Join a group cart using its invite_code (only SHA-256 hash is stored)." },
  { name: "leave_group", tag: "GROUP", desc: "Leave a group cart; host cannot leave while other members remain." },
];

export function McpHubView({ token, onNotify }: { token: string; onNotify: (msg: string, tone?: "ok" | "danger") => void }) {
  const [reveal, setReveal] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);

  const mcpUrl = `${API_BASE}/mcp`;
  const shownToken = reveal ? token : `${token.slice(0, 8)}••••••••••••`;

  const clientJson = JSON.stringify(
    {
      mcpServers: {
        twiggy: {
          url: mcpUrl,
          headers: { Authorization: `Bearer ${shownToken}` },
        },
      },
    },
    null,
    2,
  );

  const evalCurl = `curl -X POST ${API_BASE}/api/eval/token \\
  -H "Content-Type: application/json" \\
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'`;

  async function copy(label: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(label);
      onNotify(`Copied ${label} to clipboard`, "ok");
      window.setTimeout(() => setCopied(null), 1800);
    } catch {
      onNotify("Copy blocked by browser", "danger");
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 15 }}>
      <div className="glass" style={{ borderRadius: 20, padding: "20px 22px" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <IconTerminal size={18} style={{ color: "var(--accent)" }} />
              <h2 className="font-display" style={{ margin: 0, fontSize: "1.45rem", fontWeight: 500 }}>Remote MCP Endpoint</h2>
            </div>
            <p style={{ margin: "4px 0 0", fontSize: "0.84rem", color: "var(--muted)" }}>
              Connect Claude Desktop, Cursor, ChatGPT, Gemini, or MCP Inspector directly to Twiggy using your per-user bearer token.
            </p>
          </div>
          <span className="pill pill-ok">
            <span className="live-dot" /> Streamable HTTP
          </span>
        </div>

        <div
          style={{
            marginTop: 16,
            padding: "12px 14px",
            borderRadius: 13,
            background: "var(--code-bg)",
            border: "1px solid var(--border-strong)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            flexWrap: "wrap",
          }}
        >
          <span className="font-mono" style={{ fontSize: "0.85rem", fontWeight: 600, color: "var(--accent)" }}>{mcpUrl}</span>
          <div style={{ display: "flex", gap: 7 }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setReveal((r) => !r)}>
              {reveal ? <IconEyeOff size={13} /> : <IconEye size={13} />}
              {reveal ? "Mask token" : "Reveal token"}
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => copy("MCP URL", mcpUrl)}>
              {copied === "MCP URL" ? <IconCheck size={13} /> : <IconCopy size={13} />}
              Copy URL
            </button>
          </div>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(290px, 1fr))", gap: 14 }}>
        <div className="glass" style={{ borderRadius: 18, padding: 18 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
            <span style={{ fontWeight: 700, fontSize: "0.88rem" }}>MCP Client Config</span>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() =>
                copy(
                  "MCP config",
                  JSON.stringify({ mcpServers: { twiggy: { url: mcpUrl, headers: { Authorization: `Bearer ${token}` } } } }, null, 2),
                )
              }
            >
              {copied === "MCP config" ? <IconCheck size={13} /> : <IconCopy size={13} />}
              Copy JSON
            </button>
          </div>
          <div className="code-block">{clientJson}</div>
        </div>

        <div className="glass" style={{ borderRadius: 18, padding: 18 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
            <span style={{ fontWeight: 700, fontSize: "0.88rem" }}>Fresh Test Account Token</span>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => copy("eval curl", evalCurl)}>
              {copied === "eval curl" ? <IconCheck size={13} /> : <IconCopy size={13} />}
              Copy cURL
            </button>
          </div>
          <div className="code-block">{evalCurl}</div>
        </div>
      </div>

      <div className="glass" style={{ borderRadius: 20, padding: "18px 20px" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
          <div style={{ fontWeight: 700, fontSize: "0.95rem" }}>11 Typed MCP Tools (8 shared with Genie)</div>
          <span className="pill">
            <IconLock size={11} /> No user_id parameter
          </span>
        </div>
        <div className="mcp-grid">
          {MCP_TOOLS.map((t) => (
            <div key={t.name} className="tool-card" style={{ background: "var(--bg-elev)", border: "1px solid var(--border)" }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                <span className="font-mono" style={{ fontSize: "0.82rem", fontWeight: 700, color: "var(--accent)" }}>{t.name}</span>
                <span className={`pill ${t.tag === "GUARD" || t.tag === "ATOMIC" ? "pill-ok" : t.tag === "WRITE" ? "pill-warn" : ""}`} style={{ fontSize: "0.62rem", padding: "2px 7px" }}>
                  {t.tag}
                </span>
              </div>
              <div style={{ fontSize: "0.79rem", color: "var(--text-soft)", lineHeight: 1.45 }}>{t.desc}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
