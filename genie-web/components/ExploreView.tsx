"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import {
  ALL_CUISINES,
  type Cart,
  type DishSummary,
  type MenuResponse,
  type Profile,
  type RestaurantSummary,
  type SearchResponse,
} from "@/lib/types";
import {
  IconChevronLeft,
  IconClock,
  IconFlame,
  IconMapPin,
  IconMinus,
  IconPlus,
  IconSearch,
  IconShield,
  IconShieldAlert,
  IconStar,
  IconTrash,
  IconUsers,
} from "./Icons";

const CUISINE_GRADIENTS: Record<string, string> = {
  Biryani: "linear-gradient(90deg, #ff6b2c, #f59f00)",
  Chinese: "linear-gradient(90deg, #ff5d73, #ff922b)",
  Desserts: "linear-gradient(90deg, #e599f7, #ffa94d)",
  Healthy: "linear-gradient(90deg, #2dd4a0, #38bdf8)",
  "North Indian": "linear-gradient(90deg, #ff7a3d, #ffd166)",
  Seafood: "linear-gradient(90deg, #38bdf8, #2dd4a0)",
  "South Indian": "linear-gradient(90deg, #51cf66, #fcc419)",
  "Street Food": "linear-gradient(90deg, #ff8787, #ffa94d)",
};

type Props = {
  token: string;
  profile: Profile;
  cart: Cart | null;
  activeGroupId?: string | null;
  onCartChange: (cart: Cart) => void;
  onGroupChanged?: () => void;
  onNotify: (msg: string, tone?: "ok" | "danger") => void;
  onAuthFailure: (err: unknown) => boolean;
};

export function ExploreView({
  token,
  profile,
  cart,
  activeGroupId,
  onCartChange,
  onGroupChanged,
  onNotify,
  onAuthFailure,
}: Props) {
  const [cuisine, setCuisine] = useState<string>("");
  const [vegOnly, setVegOnly] = useState(false);
  const [maxPrice, setMaxPrice] = useState<string>("");
  const [minSpice, setMinSpice] = useState<string>("");
  const [maxEta, setMaxEta] = useState<string>("");
  const [includeClosed, setIncludeClosed] = useState(false);
  const [query, setQuery] = useState("");

  const [restaurants, setRestaurants] = useState<RestaurantSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [menu, setMenu] = useState<MenuResponse | null>(null);
  const [menuLoading, setMenuLoading] = useState(false);
  const [busyDish, setBusyDish] = useState<string | null>(null);
  const [busyGroupDish, setBusyGroupDish] = useState<string | null>(null);

  const [replacePrompt, setReplacePrompt] = useState<{ dish: DishSummary; currentRestaurantName: string } | null>(null);

  const loadRestaurants = useCallback(async () => {
    setLoading(true);
    setError(null);
    const params = new URLSearchParams();
    if (profile.city) params.set("city", profile.city);
    if (cuisine) params.set("cuisine", cuisine);
    if (vegOnly) params.set("veg_only", "true");
    if (maxPrice) params.set("max_dish_price", maxPrice);
    if (minSpice) params.set("min_spice", minSpice);
    if (maxEta) params.set("max_eta_minutes", maxEta);
    if (includeClosed) params.set("include_closed", "true");
    params.set("limit", "25");
    try {
      const res = await api<SearchResponse>(`/api/restaurants?${params.toString()}`, { token });
      setRestaurants(res.restaurants);
    } catch (err) {
      if (!onAuthFailure(err)) setError(err instanceof ApiError ? err.message : "Could not load restaurants.");
    } finally {
      setLoading(false);
    }
  }, [token, profile.city, cuisine, vegOnly, maxPrice, minSpice, maxEta, includeClosed, onAuthFailure]);

  useEffect(() => {
    void loadRestaurants();
  }, [loadRestaurants]);

  const loadMenu = useCallback(
    async (restaurantId: string) => {
      setMenuLoading(true);
      setError(null);
      const params = new URLSearchParams();
      if (maxPrice) params.set("max_price", maxPrice);
      if (minSpice) params.set("min_spice", minSpice);
      if (maxEta) params.set("max_eta_minutes", maxEta);
      const qs = params.toString();
      try {
        const res = await api<MenuResponse>(`/api/restaurants/${restaurantId}/menu${qs ? `?${qs}` : ""}`, { token });
        setMenu(res);
      } catch (err) {
        if (!onAuthFailure(err)) setError(err instanceof ApiError ? err.message : "Could not load menu.");
      } finally {
        setMenuLoading(false);
      }
    },
    [token, maxPrice, minSpice, maxEta, onAuthFailure],
  );

  // Refresh open menu if profile diet/allergens/city changes.
  useEffect(() => {
    if (selectedId) void loadMenu(selectedId);
  }, [selectedId, profile.diet, profile.allergens, profile.city, loadMenu]);

  async function setDishQty(dish: DishSummary, qty: number, replaceRestaurant = false) {
    setBusyDish(dish.id);
    try {
      const updated = await api<Cart>("/api/cart/items", {
        method: "PUT",
        token,
        body: JSON.stringify({ dish_id: dish.id, quantity: qty, replace_restaurant: replaceRestaurant }),
      });
      onCartChange(updated);
      if (replaceRestaurant) {
        setReplacePrompt(null);
        onNotify(`Started a new cart with ${dish.name}`, "ok");
      } else if (qty === 0) {
        onNotify(`Removed ${dish.name}`, "ok");
      }
    } catch (err) {
      if (onAuthFailure(err)) return;
      if (err instanceof ApiError && err.code === "cart_has_other_restaurant") {
        setReplacePrompt({
          dish,
          currentRestaurantName: cart?.restaurant?.name ?? "another restaurant",
        });
      } else {
        onNotify(err instanceof ApiError ? err.message : "Could not update cart.", "danger");
      }
    } finally {
      setBusyDish(null);
    }
  }

  async function addDishToGroup(dish: DishSummary) {
    if (!activeGroupId) return;
    setBusyGroupDish(dish.id);
    try {
      await api(`/api/groups/${encodeURIComponent(activeGroupId)}/items`, {
        method: "POST",
        token,
        body: JSON.stringify({ dish_id: dish.id, quantity: 1, replace_restaurant: false }),
      });
      onGroupChanged?.();
      onNotify(`Added ${dish.name} to group cart`, "ok");
    } catch (err) {
      if (!onAuthFailure(err)) {
        onNotify(err instanceof ApiError ? err.message : "Could not add dish to group.", "danger");
      }
    } finally {
      setBusyGroupDish(null);
    }
  }

  function qtyInCart(dishId: string): number {
    return cart?.items.find((i) => i.dish_id === dishId)?.quantity ?? 0;
  }

  const visibleRestaurants = query.trim()
    ? restaurants.filter(
        (r) =>
          r.name.toLowerCase().includes(query.trim().toLowerCase()) ||
          r.cuisine.toLowerCase().includes(query.trim().toLowerCase()),
      )
    : restaurants;

  if (selectedId) {
    return (
      <div>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          style={{ marginBottom: 12 }}
          onClick={() => {
            setSelectedId(null);
            setMenu(null);
          }}
        >
          <IconChevronLeft size={15} /> All restaurants in {profile.city ?? "city"}
        </button>

        {menuLoading || !menu ? (
          <div style={{ display: "grid", gap: 12 }}>
            <div className="skeleton" style={{ height: 112 }} />
            <div className="dish-grid">
              <div className="skeleton" style={{ height: 132 }} />
              <div className="skeleton" style={{ height: 132 }} />
              <div className="skeleton" style={{ height: 132 }} />
              <div className="skeleton" style={{ height: 132 }} />
            </div>
          </div>
        ) : (
          <>
            <div className="menu-hero glass">
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <h2 className="font-display" style={{ margin: 0, fontSize: "1.75rem", fontWeight: 500 }}>
                    {menu.restaurant.name}
                  </h2>
                  <span className={`pill ${menu.restaurant.is_open ? "pill-ok" : "pill-danger"}`}>
                    <span className={`live-dot ${menu.restaurant.is_open ? "" : "danger"}`} />
                    {menu.restaurant.is_open ? "Open now" : "Closed"}
                  </span>
                </div>
                <div className="rest-meta" style={{ marginTop: 8 }}>
                  <span className="pill">{menu.restaurant.cuisine}</span>
                  <span className="pill pill-accent">
                    <IconStar size={12} /> {menu.restaurant.rating.toFixed(1)}
                  </span>
                  <span className="pill">
                    <IconClock size={12} /> {menu.travel_minutes}m travel
                  </span>
                  <span className="pill font-mono">{menu.restaurant.price_band} · {menu.restaurant.id}</span>
                  <span style={{ color: "var(--muted)", fontSize: "0.78rem" }}>{menu.restaurant.open_hours}</span>
                </div>
              </div>

              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                <span className="pill pill-ok">
                  <IconShield size={13} /> {menu.count} safe dishes
                </span>
                {menu.hidden_by_diet > 0 && (
                  <span className="pill pill-warn">{menu.hidden_by_diet} hidden by diet</span>
                )}
                {menu.hidden_by_allergen > 0 && (
                  <span className="pill pill-danger">
                    <IconShieldAlert size={13} /> {menu.hidden_by_allergen} blocked (allergen)
                  </span>
                )}
              </div>
            </div>

            {!menu.restaurant.is_open && (
              <div className="alert alert-danger" style={{ marginBottom: 14 }}>
                <IconShieldAlert size={16} />
                <span>This restaurant is closed right now and cannot accept orders.</span>
              </div>
            )}

            <div className="dish-grid">
              {menu.dishes.map((dish) => {
                const qty = qtyInCart(dish.id);
                return (
                  <div key={dish.id} className="dish-card glass">
                    <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 10 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
                        <span className={`veg-dot ${dish.veg_type}`} title={dish.veg_type} />
                        <div style={{ fontWeight: 700, fontSize: "0.95rem" }}>{dish.name}</div>
                      </div>
                      <span className="font-mono" style={{ fontWeight: 700, fontSize: "0.96rem", flexShrink: 0 }}>
                        ₹{dish.price}
                      </span>
                    </div>

                    <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                      {dish.jain_friendly && <span className="pill pill-ok" style={{ fontSize: "0.66rem", padding: "2px 7px" }}>Jain</span>}
                      <span className="pill" style={{ fontSize: "0.69rem", padding: "2px 8px" }}>
                        <IconClock size={11} /> {dish.eta_minutes}m ETA
                      </span>
                      <span className="pill" style={{ fontSize: "0.69rem", padding: "2px 8px" }}>
                        <IconStar size={11} style={{ color: "var(--accent-2)" }} /> {dish.rating.toFixed(1)}
                      </span>
                      {dish.spice_level > 0 && (
                        <span className="spice-meter" title={`Spice level ${dish.spice_level}/5`}>
                          {Array.from({ length: dish.spice_level }).map((_, idx) => (
                            <IconFlame key={idx} size={12} style={{ color: idx >= 3 ? "var(--danger)" : "var(--accent)" }} />
                          ))}
                        </span>
                      )}
                    </div>

                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, marginTop: "auto", paddingTop: 6 }}>
                      <div style={{ fontSize: "0.71rem", color: "var(--muted)" }}>
                        {dish.allergens.length > 0 ? `Contains: ${dish.allergens.join(", ")}` : "No listed allergens"}
                      </div>

                      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
                        {activeGroupId && (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            disabled={!menu.restaurant.is_open || busyGroupDish === dish.id}
                            onClick={() => addDishToGroup(dish)}
                            title="Add this dish to your active group cart"
                          >
                            {busyGroupDish === dish.id ? <span className="spinner" /> : <IconUsers size={13} />}
                            Add to group
                          </button>
                        )}
                        {qty === 0 ? (
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={!menu.restaurant.is_open || busyDish === dish.id}
                            onClick={() => setDishQty(dish, 1)}
                          >
                            {busyDish === dish.id ? <span className="spinner" /> : <IconPlus size={14} />}
                            Add
                          </button>
                        ) : (
                          <div className="qty-stepper">
                            <button
                              type="button"
                              className="qty-btn"
                              disabled={busyDish === dish.id}
                              onClick={() => setDishQty(dish, qty - 1)}
                              aria-label="Remove one"
                            >
                              {qty === 1 ? <IconTrash size={13} /> : <IconMinus size={13} />}
                            </button>
                            <span className="qty-val">{qty}</span>
                            <button
                              type="button"
                              className="qty-btn"
                              disabled={busyDish === dish.id || qty >= 20}
                              onClick={() => setDishQty(dish, qty + 1)}
                              aria-label="Add one"
                            >
                              <IconPlus size={13} />
                            </button>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        )}

        {replacePrompt && (
          <div className="modal-backdrop" onClick={() => setReplacePrompt(null)}>
            <div className="modal-card" onClick={(e) => e.stopPropagation()}>
              <h3 className="font-display" style={{ margin: "0 0 8px", fontSize: "1.3rem" }}>Replace existing cart?</h3>
              <p style={{ margin: "0 0 18px", fontSize: "0.87rem", color: "var(--text-soft)" }}>
                Your cart currently has items from <strong>{replacePrompt.currentRestaurantName}</strong>. Only one restaurant is allowed per cart (rule R5).
                Start a fresh cart with <strong>{replacePrompt.dish.name}</strong>?
              </p>
              <div style={{ display: "flex", gap: 9, justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setReplacePrompt(null)}>Keep current</button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={busyDish === replacePrompt.dish.id}
                  onClick={() => setDishQty(replacePrompt.dish, 1, true)}
                >
                  Start new cart
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  }

  return (
    <div>
      <div className="filter-bar glass">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h2 className="font-display" style={{ margin: 0, fontSize: "1.5rem", fontWeight: 500 }}>
              Explore {profile.city ?? "Bengaluru"}
            </h2>
            <div style={{ fontSize: "0.8rem", color: "var(--muted)", marginTop: 2, display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <IconShield size={13} style={{ color: "var(--ok)" }} />
              Auto-filtered for <strong>{profile.diet}</strong>
              {profile.allergens.length > 0 ? ` · blocking ${profile.allergens.join(", ")}` : ""}
              <span>· descriptions stripped for prompt-injection safety</span>
            </div>
          </div>
          <span className="pill pill-accent font-mono">
            <IconMapPin size={12} /> {visibleRestaurants.length} shown
          </span>
        </div>

        <div className="chip-grid">
          <button type="button" className={`chip ${cuisine === "" ? "selected" : ""}`} onClick={() => setCuisine("")}>
            All cuisines
          </button>
          {ALL_CUISINES.map((c) => (
            <button key={c} type="button" className={`chip ${cuisine === c ? "selected" : ""}`} onClick={() => setCuisine(c)}>
              {c}
            </button>
          ))}
        </div>

        <div className="filter-row">
          <div className="input-wrap">
            <input
              className="input"
              placeholder="Search name…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              style={{ paddingLeft: 34, paddingTop: 9, paddingBottom: 9, fontSize: "0.84rem" }}
            />
            <IconSearch size={14} style={{ position: "absolute", left: 11, top: "50%", transform: "translateY(-50%)", color: "var(--muted)" }} />
          </div>
          <select className="select" value={maxPrice} onChange={(e) => setMaxPrice(e.target.value)} style={{ padding: "9px 11px", fontSize: "0.84rem" }}>
            <option value="">Any price</option>
            <option value="200">Under ₹200</option>
            <option value="300">Under ₹300</option>
            <option value="500">Under ₹500</option>
            <option value="800">Under ₹800</option>
          </select>
          <select className="select" value={maxEta} onChange={(e) => setMaxEta(e.target.value)} style={{ padding: "9px 11px", fontSize: "0.84rem" }}>
            <option value="">Any ETA</option>
            <option value="25">≤ 25 min</option>
            <option value="35">≤ 35 min</option>
            <option value="45">≤ 45 min</option>
          </select>
          <select className="select" value={minSpice} onChange={(e) => setMinSpice(e.target.value)} style={{ padding: "9px 11px", fontSize: "0.84rem" }}>
            <option value="">Any spice</option>
            <option value="2">Spice 2+</option>
            <option value="3">Spicy 3+</option>
            <option value="4">Fiery 4+</option>
          </select>
          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <button type="button" className={`chip ok ${vegOnly ? "selected" : ""}`} style={{ flex: 1, justifyContent: "center", height: 38 }} onClick={() => setVegOnly((v) => !v)}>
              Veg
            </button>
            <button type="button" className={`chip ${includeClosed ? "selected" : ""}`} style={{ flex: 1, justifyContent: "center", height: 38 }} onClick={() => setIncludeClosed((c) => !c)}>
              Closed
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="alert alert-danger" style={{ marginBottom: 12 }}>
          <IconShieldAlert size={16} /> {error}
        </div>
      )}

      {loading ? (
        <div className="rest-grid">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="skeleton" style={{ height: 185 }} />
          ))}
        </div>
      ) : visibleRestaurants.length === 0 ? (
        <div className="glass" style={{ borderRadius: 20, padding: "48px 24px", textAlign: "center" }}>
          <div style={{ fontWeight: 700, fontSize: "1.05rem" }}>No matching restaurants</div>
          <div style={{ fontSize: "0.84rem", color: "var(--muted)", marginTop: 4 }}>
            Try loosening your price, ETA, spice, or cuisine filters.
          </div>
        </div>
      ) : (
        <div className="rest-grid">
          {visibleRestaurants.map((r) => (
            <button key={r.id} type="button" className="rest-card glass" onClick={() => setSelectedId(r.id)}>
              <div className="rest-card-stripe" style={{ background: CUISINE_GRADIENTS[r.cuisine] ?? "linear-gradient(90deg, var(--accent), var(--accent-2))" }} />
              <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 8 }}>
                <div>
                  <h3 className="rest-title">{r.name}</h3>
                  <div style={{ fontSize: "0.78rem", color: "var(--muted)", marginTop: 2 }}>{r.cuisine} · {r.price_band}</div>
                </div>
                <span className="pill pill-accent font-mono" style={{ padding: "3px 8px" }}>
                  <IconStar size={11} /> {r.rating.toFixed(1)}
                </span>
              </div>

              <div className="rest-meta">
                <span className={`pill ${r.is_open ? "pill-ok" : "pill-danger"}`} style={{ fontSize: "0.68rem", padding: "2px 8px" }}>
                  {r.is_open ? "Open" : "Closed"}
                </span>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                  <IconClock size={12} /> {r.best_eta_minutes}m best ETA
                </span>
                <span>{r.distance_km} km</span>
              </div>

              <div className="rest-foot">
                <span style={{ color: "var(--text-soft)", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  From <strong className="font-mono">₹{r.cheapest_match.price}</strong> · {r.cheapest_match.name}
                </span>
                <span className="pill font-mono" style={{ fontSize: "0.67rem", padding: "2px 7px" }}>
                  {r.matching_dishes} safe
                </span>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
