/**
 * App bootstrap — wires together the API client, map, and sidebar.
 */

import { fetchRestaurants, fetchFeedStatus, refreshFeed } from "./api.js";
import { initMap, renderMarkers, flyToRestaurant } from "./map.js";

// ---- State ----
let _allRestaurants = [];
let _activeId = null;

// ---- DOM refs ----
const listEl       = document.getElementById("restaurant-list");
const statusBadge  = document.getElementById("status-badge");
const refreshBtn   = document.getElementById("refresh-btn");
const searchInput  = document.getElementById("search-input");
const toastCont    = document.getElementById("toast-container");

// ---- Init ----
document.addEventListener("DOMContentLoaded", async () => {
  initMap("map");
  await loadRestaurants();
  await updateStatusBadge();

  refreshBtn.addEventListener("click", onRefresh);
  searchInput.addEventListener("input", onSearch);
});

// ---- Data loading ----

async function loadRestaurants() {
  try {
    _allRestaurants = await fetchRestaurants();
    renderList(_allRestaurants);
    renderMarkers(_allRestaurants, onMarkerClick);
  } catch (err) {
    showToast(`Failed to load restaurants: ${err.message}`, "error");
  }
}

async function updateStatusBadge() {
  try {
    const status = await fetchFeedStatus();
    statusBadge.textContent =
      `${status.total_restaurants} spots · last polled ${
        status.last_fetched_at
          ? new Date(status.last_fetched_at).toLocaleTimeString()
          : "never"
      }`;
  } catch (_) {
    statusBadge.textContent = "";
  }
}

// ---- Sidebar list rendering ----

function renderList(restaurants) {
  listEl.innerHTML = "";

  if (!restaurants.length) {
    listEl.innerHTML = `
      <div id="empty-state">
        <div class="icon">🍽️</div>
        No restaurants yet.<br>
        Click <strong>Refresh Feed</strong> to pull the latest posts.
      </div>`;
    return;
  }

  restaurants.forEach((r) => {
    const card = buildCard(r);
    listEl.appendChild(card);
  });
}

function buildCard(r) {
  const el = document.createElement("div");
  el.className = "restaurant-card" + (r.id === _activeId ? " active" : "");
  el.dataset.id = r.id;

  const imgHtml = r.image_url
    ? `<img class="card-image" src="${r.image_url}" alt="${escHtml(r.name)}" loading="lazy" onerror="this.style.display='none'">`
    : `<div class="card-image-placeholder">🍽️</div>`;

  const cuisineTag  = r.cuisine     ? `<span class="tag">${escHtml(r.cuisine)}</span>` : "";
  const priceTag    = r.price_range ? `<span class="tag price">${escHtml(r.price_range)}</span>` : "";
  const noCoords    = (!r.latitude) ? `<span class="tag no-coords">no map pin</span>` : "";

  el.innerHTML = `
    ${imgHtml}
    <div class="card-body">
      <div class="card-name">${escHtml(r.name)}</div>
      <div class="card-meta">${cuisineTag}${priceTag}${noCoords}</div>
      ${r.address ? `<div class="card-address">📍 ${escHtml(r.address)}</div>` : ""}
    </div>`;

  el.addEventListener("click", () => onCardClick(r.id));
  return el;
}

// ---- Event handlers ----

function onCardClick(id) {
  _activeId = id;
  // Update active styling
  document.querySelectorAll(".restaurant-card").forEach((el) => {
    el.classList.toggle("active", Number(el.dataset.id) === id);
  });
  flyToRestaurant(id);
}

function onMarkerClick(id) {
  _activeId = id;
  document.querySelectorAll(".restaurant-card").forEach((el) => {
    el.classList.toggle("active", Number(el.dataset.id) === id);
  });
  // Scroll card into view
  const card = listEl.querySelector(`[data-id="${id}"]`);
  if (card) card.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function onSearch(e) {
  const query = e.target.value.toLowerCase().trim();
  if (!query) {
    renderList(_allRestaurants);
    renderMarkers(_allRestaurants, onMarkerClick);
    return;
  }
  const filtered = _allRestaurants.filter((r) =>
    r.name.toLowerCase().includes(query) ||
    (r.cuisine || "").toLowerCase().includes(query) ||
    (r.address || "").toLowerCase().includes(query) ||
    (r.description || "").toLowerCase().includes(query)
  );
  renderList(filtered);
  renderMarkers(filtered, onMarkerClick);
}

async function onRefresh() {
  refreshBtn.disabled = true;
  refreshBtn.textContent = "Refreshing…";
  try {
    const result = await refreshFeed();
    const msg = result.new_items_found === 0
      ? "Feed is up to date — no new posts."
      : `Found ${result.new_items_found} new post(s), added ${result.restaurants_created} restaurant(s).`;
    showToast(msg, result.errors.length ? "error" : "success");
    await loadRestaurants();
    await updateStatusBadge();
  } catch (err) {
    showToast(`Refresh failed: ${err.message}`, "error");
  } finally {
    refreshBtn.disabled = false;
    refreshBtn.textContent = "Refresh Feed";
  }
}

// ---- Utilities ----

function showToast(message, type = "info") {
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  toastCont.appendChild(toast);
  setTimeout(() => toast.remove(), 5000);
}

function escHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
