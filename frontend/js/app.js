/**
 * App bootstrap: state, filtering, rendering, and event wiring.
 *
 * State flows one way:
 *   allRestaurants --(query/cuisine/price filters)--> visible --> DOM + map
 */

(() => {
  // ------------------------------ State ------------------------------------
  let allRestaurants = [];
  let visible = [];
  let activeCuisine = null;   // null = all
  let activePrice = null;     // null = all
  let query = "";
  let selectedId = null;

  // ------------------------------ Elements ---------------------------------
  const listEl = document.getElementById("restaurant-list");
  const emptyEl = document.getElementById("empty-state");
  const searchEl = document.getElementById("search-input");
  const cuisineChipsEl = document.getElementById("cuisine-chips");
  const priceChipsEl = document.getElementById("price-chips");
  const spotCountEl = document.getElementById("spot-count");
  const lastUpdatedEl = document.getElementById("last-updated");
  const clearBtn = document.getElementById("clear-filters");
  const viewToggle = document.getElementById("view-toggle");

  // ------------------------------ Helpers ----------------------------------

  /** "Mediterranean, Turkish" / "Matcha / Beverages" -> ["Mediterranean", "Turkish"] */
  function cuisineTags(r) {
    if (!r.cuisine) return [];
    return r.cuisine
      .split(/[,/]/)
      .map((t) => t.trim())
      .filter(Boolean);
  }

  function photoSrc(r) {
    if (r.image_path) return `/images/${r.image_path}`;
    return r.image_url || null;
  }

  function fmtDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  }

  function relTime(iso) {
    if (!iso) return "";
    const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins} min ago`;
    const hrs = Math.round(mins / 60);
    if (hrs < 24) return `${hrs} hr${hrs > 1 ? "s" : ""} ago`;
    return fmtDate(iso);
  }

  function escapeHtml(s) {
    const div = document.createElement("div");
    div.textContent = s ?? "";
    return div.innerHTML;
  }

  function toast(msg) {
    const container = document.getElementById("toast-container");
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = msg;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3500);
  }

  // ------------------------------ Filtering --------------------------------

  function applyFilters() {
    const q = query.toLowerCase();

    visible = allRestaurants.filter((r) => {
      if (activeCuisine && !cuisineTags(r).includes(activeCuisine)) return false;
      if (activePrice && r.price_range !== activePrice) return false;

      if (q) {
        const haystack = [r.name, r.cuisine, r.neighborhood, r.address, r.description]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });

    renderList();
    FoodMap.setRestaurants(visible, onMarkerClick);
    updateCount();
  }

  function clearFilters() {
    activeCuisine = null;
    activePrice = null;
    query = "";
    searchEl.value = "";
    renderChips();
    applyFilters();
  }

  // ------------------------------ Rendering --------------------------------

  function renderChips() {
    // Cuisine chips, most common first, capped to keep the row tidy
    const counts = new Map();
    allRestaurants.forEach((r) =>
      cuisineTags(r).forEach((t) => counts.set(t, (counts.get(t) || 0) + 1))
    );
    const cuisines = [...counts.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 12)
      .map(([t]) => t);

    cuisineChipsEl.innerHTML = "";
    const allChip = chip("All", activeCuisine === null, () => {
      activeCuisine = null;
      renderChips();
      applyFilters();
    });
    cuisineChipsEl.appendChild(allChip);

    cuisines.forEach((c) => {
      cuisineChipsEl.appendChild(
        chip(c, activeCuisine === c, () => {
          activeCuisine = activeCuisine === c ? null : c;
          renderChips();
          applyFilters();
        })
      );
    });

    // Price chips — only show tiers that actually exist in the data
    const tiers = ["$", "$$", "$$$", "$$$$"].filter((t) =>
      allRestaurants.some((r) => r.price_range === t)
    );
    priceChipsEl.innerHTML = "";
    if (tiers.length > 0) {
      tiers.forEach((t) => {
        priceChipsEl.appendChild(
          chip(t, activePrice === t, () => {
            activePrice = activePrice === t ? null : t;
            renderChips();
            applyFilters();
          })
        );
      });
    }
  }

  function chip(label, active, onClick) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip" + (active ? " active" : "");
    b.textContent = label;
    b.addEventListener("click", onClick);
    return b;
  }

  function renderList() {
    listEl.innerHTML = "";
    emptyEl.hidden = visible.length > 0;

    visible.forEach((r) => {
      const card = document.createElement("article");
      card.className = "card" + (r.id === selectedId ? " selected" : "");
      card.dataset.id = r.id;

      const photo = photoSrc(r);
      const tags = cuisineTags(r)
        .map((t) => `<span class="tag">${escapeHtml(t)}</span>`)
        .join("");
      const hood = r.neighborhood
        ? `<span class="tag hood">${escapeHtml(r.neighborhood)}</span>`
        : "";
      const hasPin = r.latitude != null && r.longitude != null;

      card.innerHTML = `
        <div class="card-photo">
          <div class="photo-fallback" aria-hidden="true">
            <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M4 19h16M7 19V8a5 5 0 0 1 10 0v11M5 8h14"/></svg>
          </div>
          ${
            photo
              ? `<img src="${photo}" alt="${escapeHtml(r.name)}" loading="lazy"
                   onerror="this.remove()" />`
              : ""
          }
          ${r.price_range ? `<span class="price-badge">${escapeHtml(r.price_range)}</span>` : ""}
        </div>
        <div class="card-body">
          <h2 class="card-name">${escapeHtml(r.name)}</h2>
          <div class="card-meta">${hood}${tags}</div>
          ${r.description ? `<p class="card-desc">${escapeHtml(r.description)}</p>` : ""}
          <div class="card-foot">
            <span>${hasPin ? fmtDate(r.pub_date) : '<span class="no-pin-note">Not on map — no address in post</span>'}</span>
            ${r.post_url ? `<a href="${r.post_url}" target="_blank" rel="noopener" onclick="event.stopPropagation()">See the post &#8599;</a>` : ""}
          </div>
        </div>`;

      card.addEventListener("click", () => selectRestaurant(r.id, { fromList: true }));
      listEl.appendChild(card);
    });
  }

  function updateCount() {
    const total = allRestaurants.length;
    const shown = visible.length;
    spotCountEl.textContent =
      shown === total ? `${total} spots` : `${shown} of ${total} spots`;
  }

  // ------------------------------ Selection --------------------------------

  function selectRestaurant(id, { fromList = false } = {}) {
    selectedId = id;

    document.querySelectorAll(".card").forEach((c) => {
      c.classList.toggle("selected", Number(c.dataset.id) === id);
    });

    const onMap = FoodMap.select(id);

    // On mobile, jumping to the map when a card has a pin feels right
    if (fromList && onMap && window.matchMedia("(max-width: 860px)").matches) {
      setView("map");
    }
  }

  function onMarkerClick(id) {
    selectRestaurant(id, { fromList: false });
    const card = listEl.querySelector(`.card[data-id="${id}"]`);
    if (card) card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  // ------------------------------ Mobile view toggle ------------------------

  function setView(mode) {
    document.body.classList.toggle("map-view", mode === "map");
    viewToggle.querySelector('[data-mode="map"]').hidden = mode === "map";
    viewToggle.querySelector('[data-mode="list"]').hidden = mode !== "map";
    if (mode === "map") FoodMap.invalidateSize();
  }

  viewToggle.addEventListener("click", () => {
    const showingMap = document.body.classList.contains("map-view");
    setView(showingMap ? "list" : "map");
  });

  // ------------------------------ Status bar -------------------------------

  async function refreshStatus() {
    try {
      const s = await API.getStatus();
      lastUpdatedEl.textContent = s.last_fetched_at
        ? `Updated ${relTime(s.last_fetched_at)}`
        : "Waiting for first update";
    } catch {
      lastUpdatedEl.textContent = "";
    }
  }

  // ------------------------------ Boot -------------------------------------

  async function loadData() {
    allRestaurants = await API.getRestaurants();
    renderChips();
    applyFilters();
  }

  async function init() {
    FoodMap.init();

    searchEl.addEventListener("input", (e) => {
      query = e.target.value.trim();
      applyFilters();
    });

    clearBtn.addEventListener("click", clearFilters);

    try {
      await loadData();
    } catch (err) {
      console.error(err);
      toast("Couldn't load restaurants — is the server running?");
    }

    refreshStatus();

    // Light polling keeps the page fresh while the backend scheduler works.
    // New restaurants appear without anyone touching the page.
    setInterval(async () => {
      try {
        const latest = await API.getRestaurants();
        if (latest.length !== allRestaurants.length) {
          const added = latest.length - allRestaurants.length;
          allRestaurants = latest;
          renderChips();
          applyFilters();
          if (added > 0) toast(`${added} new spot${added > 1 ? "s" : ""} added`);
        }
        refreshStatus();
      } catch {
        /* transient network error — try again next tick */
      }
    }, 90_000);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
