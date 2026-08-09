/**
 * Thin fetch wrapper for the backend API.
 * All functions return parsed JSON or throw on non-2xx responses.
 */

const API = {
  async _get(path) {
    const res = await fetch(path);
    if (!res.ok) throw new Error(`GET ${path} failed: ${res.status}`);
    return res.json();
  },

  async _post(path) {
    const res = await fetch(path, { method: "POST" });
    if (!res.ok) throw new Error(`POST ${path} failed: ${res.status}`);
    return res.json();
  },

  /** All restaurants, newest first (backend caps at 500). */
  getRestaurants() {
    return this._get("/api/restaurants?limit=500");
  },

  /** Feed health: counts + last fetch time. */
  getStatus() {
    return this._get("/api/feed/status");
  },

  /** Manually trigger the RSS pipeline. */
  refreshFeed() {
    return this._post("/api/feed/refresh");
  },
};
