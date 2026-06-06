/**
 * API client — thin wrapper around fetch() for the backend REST API.
 * All functions return parsed JSON or throw an Error with a human-readable message.
 */

const API_BASE = "";   // same-origin; no CORS config needed

async function _request(path, options = {}) {
  const response = await fetch(API_BASE + path, options);
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      message = body.detail || body.message || message;
    } catch (_) {}
    throw new Error(message);
  }
  return response.json();
}

/**
 * Fetch all restaurants. Optionally filter by cuisine or presence of coordinates.
 * @param {{ cuisine?: string, hasCoordinates?: boolean }} [filters]
 */
export async function fetchRestaurants(filters = {}) {
  const params = new URLSearchParams({ limit: "500" });
  if (filters.cuisine)        params.set("cuisine", filters.cuisine);
  if (filters.hasCoordinates !== undefined)
    params.set("has_coordinates", String(filters.hasCoordinates));
  return _request(`/api/restaurants?${params}`);
}

/**
 * Trigger a manual RSS refresh.
 * @returns {{ status, new_items_found, restaurants_created, errors }}
 */
export async function refreshFeed() {
  return _request("/api/feed/refresh", { method: "POST" });
}

/**
 * Get feed health stats.
 */
export async function fetchFeedStatus() {
  return _request("/api/feed/status");
}
