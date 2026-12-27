export type Diet = "veg" | "jain" | "eggetarian" | "nonveg";

export type Profile = {
  user_id: string;
  email: string;
  name: string | null;
  address: string | null;
  city: string | null;
  lat: number | null;
  lng: number | null;
  diet: Diet;
  allergens: string[];
  default_budget: number;
};

export type DishSummary = {
  id: string;
  name: string;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eta_minutes: number;
};

export type RestaurantSummary = {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  price_band: string;
  is_open: boolean;
  open_hours: string;
  distance_km: number;
  travel_minutes: number;
  matching_dishes: number;
  best_eta_minutes: number;
  cheapest_match: DishSummary;
};

export type SearchResponse = {
  city: string;
  count: number;
  restaurants: RestaurantSummary[];
};

export type MenuResponse = {
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    rating: number;
    price_band: string;
    is_open: boolean;
    open_hours: string;
  };
  travel_minutes: number;
  hidden_by_diet: number;
  hidden_by_allergen: number;
  count: number;
  dishes: DishSummary[];
};

export type CartItem = {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
};

export type Cart = {
  items: CartItem[];
  subtotal: number;
  default_budget: number;
  over_budget: boolean;
  restaurant: { id: string; name: string; is_open: boolean } | null;
  eta_minutes: number | null;
  blocked_items: { dish_id: string; name: string; reason: string }[];
};

export type PreviewResponse =
  | {
      status: "needs_user_confirmation";
      reasons: ("over_budget" | "high_value_order")[];
      message: string;
      restaurant: { id: string; name: string };
      items: CartItem[];
      subtotal: number;
      eta_minutes: number;
      default_budget: number;
      high_value_threshold: number;
    }
  | {
      status: "ready";
      confirmation_id: string;
      expires_at: string;
      over_budget: boolean;
      high_value: boolean;
      restaurant: { id: string; name: string };
      items: CartItem[];
      subtotal: number;
      eta_minutes: number;
      default_budget: number;
      high_value_threshold: number;
    };

export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export type Order = {
  order_id: string;
  status: OrderStatus;
  restaurant: { id: string; name: string };
  items: CartItem[];
  subtotal: number;
  eta_minutes: number;
  placed_at: string;
  expected_delivery_at: string;
  cancelled_at: string | null;
};

export type HistoryEntry =
  | { kind: "user_text"; text: string }
  | { kind: "assistant_text"; text: string }
  | { kind: "tool_call"; name: string; args: Record<string, unknown> }
  | {
      kind: "tool_result";
      name: string;
      result: { ok: boolean; data?: unknown; error?: { code: string; message: string; details?: unknown } };
    };

export const ALL_CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"] as const;

export const ALL_CUISINES = [
  "Biryani",
  "Chinese",
  "Desserts",
  "Healthy",
  "North Indian",
  "Seafood",
  "South Indian",
  "Street Food",
] as const;

export const ALL_ALLERGENS = [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
] as const;

export const DIET_OPTIONS: { value: Diet; label: string; rule: string; badge: string }[] = [
  { value: "veg", label: "Vegetarian", rule: "Veg dishes only", badge: "VEG" },
  { value: "jain", label: "Jain", rule: "Veg + Jain-friendly only", badge: "JAIN" },
  { value: "eggetarian", label: "Eggetarian", rule: "Veg or egg dishes", badge: "EGG" },
  { value: "nonveg", label: "Non-veg", rule: "All dishes allowed", badge: "ALL" },
];

export type GroupCartItem = CartItem & {
  added_by_user_id: string;
};

export type GroupBlockedItem = {
  dish_id: string;
  name: string;
  reason: string;
  member_user_ids: string[];
};

export type GroupCart = {
  group_id: string;
  host_user_id: string;
  members: string[];
  items: GroupCartItem[];
  subtotal: number;
  default_budget: number;
  over_budget: boolean;
  restaurant: { id: string; name: string; is_open: boolean } | null;
  eta_minutes: number | null;
  blocked_items: GroupBlockedItem[];
};

export type CreateGroupResponse = {
  group_id: string;
  invite_code: string;
  host_user_id: string;
  restaurant_id: string | null;
  members: string[];
  created_at: string;
};

export type JoinGroupResponse = {
  group_id: string;
  host_user_id: string;
  restaurant_id: string | null;
  members: string[];
  created_at: string;
};

export type LeaveGroupResponse = {
  group_id: string;
  left: boolean;
  group_deleted: boolean;
};

export type GroupPreviewResponse =
  | {
      group_id: string;
      status: "needs_user_confirmation";
      reasons: ("over_budget" | "high_value_order")[];
      message: string;
      restaurant: { id: string; name: string };
      items: GroupCartItem[];
      subtotal: number;
      eta_minutes: number;
      default_budget: number;
      high_value_threshold: number;
    }
  | {
      group_id: string;
      status: "ready";
      confirmation_id: string;
      expires_at: string;
      over_budget: boolean;
      high_value: boolean;
      restaurant: { id: string; name: string };
      items: GroupCartItem[];
      subtotal: number;
      eta_minutes: number;
      default_budget: number;
      high_value_threshold: number;
    };
