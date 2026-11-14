/**
 * App: load data/spots.json, then filter and render.
 *
 *   allSpots --(search / cuisine / price)--> visible --> list + map
 *
 * All text from the data file goes through esc() before it enters the page.
 * Post photos and videos come only from the official Instagram embed.
 */

(() => {
  let allSpots = [];
  let visible = [];
  let activeCuisine = null;
  let activePrice = null;
  let query = "";

  const $ = (id) => document.getElementById(id);
  const listEl = $("restaurant-list");
  const emptyEl = $("empty-state");
  const searchEl = $("search-input");
  const viewToggle = $("view-toggle");

  // ------------------------------ Helpers ----------------------------------

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  /** Only links to Instagram posts and Google Maps are allowed in the page. */
  function safeUrl(url, prefix) {
    return typeof url === "string" && url.startsWith(prefix) ? esc(url) : null;
  }
  const postUrl = (p) => safeUrl(p.url, "https://www.instagram.com/");
  const mapsUrl = (s) => safeUrl(s.maps_url, "https://www.google.com/maps/");

  function fmtDate(iso) {
    const d = new Date(String(iso || "").replace(/([+-]\d{2})(\d{2})$/, "$1:$2"));
    if (isNaN(d)) return "";
    return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  }

  const cuisineTags = (s) =>
    (s.cuisine || "").split(/[,/]/).map((t) => t.trim()).filter(Boolean);

  const VENUE_LABELS = {
    bar: "Bar", coffee_shop: "Coffee", bakery: "Bakery", dessert_shop: "Dessert",
    grocery: "Grocery", market: "Market", food_hall: "Food hall", food_truck: "Food truck",
  };

  // ------------------------------ Filtering --------------------------------

  function applyFilters() {
    const q = query.toLowerCase();
    visible = allSpots.filter((s) => {
      if (activeCuisine && !cuisineTags(s).includes(activeCuisine)) return false;
      if (activePrice && s.price !== activePrice) return false;
      if (!q) return true;
      return [s.name, s.cuisine, s.neighborhood, s.address, s.description]
        .filter(Boolean).join(" ").toLowerCase().includes(q);
    });

    renderList();
    FoodMap.setSpots(visible, popupHtml, onMarkerClick);
    const total = allSpots.length;
    $("spot-count").textContent =
      visible.length === total ? `${total} spots` : `${visible.length} of ${total} spots`;
  }

  function clearFilters() {
    activeCuisine = activePrice = null;
    query = searchEl.value = "";
    renderChips();
    applyFilters();
  }

  // ------------------------------ Rendering --------------------------------

  function chip(label, active, onClick) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip" + (active ? " active" : "");
    b.setAttribute("aria-pressed", String(active));
    b.textContent = label;
    b.addEventListener("click", () => { onClick(); renderChips(); applyFilters(); });
    return b;
  }

  function renderChips() {
    const counts = new Map();
    allSpots.forEach((s) => cuisineTags(s).forEach((t) => counts.set(t, (counts.get(t) || 0) + 1)));
    const cuisines = [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 14).map(([t]) => t);

    const cuisineEl = $("cuisine-chips");
    cuisineEl.innerHTML = "";
    if (cuisines.length) {
      cuisineEl.appendChild(chip("All", activeCuisine === null, () => (activeCuisine = null)));
      cuisines.forEach((c) =>
        cuisineEl.appendChild(chip(c, activeCuisine === c, () => (activeCuisine = activeCuisine === c ? null : c))));
    }

    const priceEl = $("price-chips");
    priceEl.innerHTML = "";
    ["$", "$$", "$$$", "$$$$"]
      .filter((t) => allSpots.some((s) => s.price === t))
      .forEach((t) =>
        priceEl.appendChild(chip(t, activePrice === t, () => (activePrice = activePrice === t ? null : t))));
  }

  function postsHtml(s) {
    return (s.posts || [])
      .map((p) => {
        const url = postUrl(p);
        const date = fmtDate(p.date);
        return `<li><span>${date ? `Featured ${date}` : "Featured"}</span>${
          url ? `<a href="${url}" target="_blank" rel="noopener">See the post &#8599;</a>` : ""}</li>`;
      })
      .join("");
  }

  function cardHtml(s) {
    const pinned = s.lat != null && s.lng != null;
    const venue = VENUE_LABELS[s.venue_type];
    const tags =
      (s.neighborhood ? `<span class="tag hood">${esc(s.neighborhood)}</span>` : "") +
      cuisineTags(s).map((t) => `<span class="tag">${esc(t)}</span>`).join("") +
      (venue && !cuisineTags(s).includes(venue) ? `<span class="tag hood">${venue}</span>` : "");
    const maps = mapsUrl(s);
    const hasEmbed = (s.posts || []).some(postUrl);

    return `
      <div class="card-body">
        <div class="card-head">
          <h2 class="card-name">${esc(s.name)}</h2>
          ${s.price ? `<span class="card-price" title="Price level">${esc(s.price)}</span>` : ""}
        </div>
        ${tags ? `<div class="card-meta">${tags}</div>` : ""}
        ${s.description ? `<p class="card-desc">${esc(s.description)}</p>` : ""}
        <p class="card-address">
          ${esc(s.address || "")}
          ${pinned ? "" : '<span class="no-pin-note">Not on the map yet.</span>'}
          ${maps ? `<a href="${maps}" target="_blank" rel="noopener">Open in Google Maps &#8599;</a>` : ""}
        </p>
        <ul class="card-posts">${postsHtml(s)}</ul>
        ${hasEmbed ? '<button type="button" class="embed-toggle" aria-expanded="false">Show the post here</button><div class="embed-slot" hidden></div>' : ""}
      </div>`;
  }

  function renderList() {
    listEl.innerHTML = "";
    emptyEl.hidden = visible.length > 0;
    const noData = allSpots.length === 0;
    $("empty-title").textContent = noData ? "No spots yet" : "No spots match";
    $("empty-sub").textContent = noData
      ? "The map fills automatically when new posts are processed."
      : "Try clearing the search or filters.";
    $("clear-filters").hidden = noData;

    visible.forEach((s) => {
      const card = document.createElement("article");
      card.className = "card";
      card.dataset.id = s.id;
      card.innerHTML = cardHtml(s);
      card.addEventListener("click", (e) => {
        if (e.target.closest("a, .embed-slot")) return;
        if (e.target.closest(".embed-toggle")) return toggleEmbed(card, s);
        selectSpot(s.id, true);
      });
      listEl.appendChild(card);
    });
  }

  function popupHtml(s) {
    const meta = [s.cuisine, s.price].filter(Boolean).map(esc).join(" · ");
    const post = (s.posts || [])[0];
    const url = post && postUrl(post);
    const maps = mapsUrl(s);
    const count = (s.posts || []).length;
    return `
      <div class="popup-body">
        <div class="popup-name">${esc(s.name)}</div>
        ${meta ? `<div class="popup-meta">${meta}</div>` : ""}
        ${s.address ? `<div class="popup-address">${esc(s.address)}</div>` : ""}
        ${post ? `<div class="popup-post">Featured ${esc(fmtDate(post.date))}${count > 1 ? ` · ${count} posts` : ""}</div>` : ""}
        <div class="popup-links">
          ${url ? `<a href="${url}" target="_blank" rel="noopener">See the post &#8599;</a>` : ""}
          ${maps ? `<a href="${maps}" target="_blank" rel="noopener">Directions &#8599;</a>` : ""}
        </div>
      </div>`;
  }

  // ------------------------- Official Instagram embed ------------------------
  // Loaded only when a visitor asks for it: faster page, no third-party
  // requests to Instagram until then.

  function toggleEmbed(card, s) {
    const slot = card.querySelector(".embed-slot");
    const button = card.querySelector(".embed-toggle");
    const open = slot.hidden;
    slot.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    button.textContent = open ? "Hide the post" : "Show the post here";
    if (!open || slot.childElementCount) return;

    const url = (s.posts || []).map(postUrl).find(Boolean);
    slot.innerHTML = `<blockquote class="instagram-media" data-instgrm-permalink="${url}" data-instgrm-version="14"><a href="${url}" target="_blank" rel="noopener">View this post on Instagram</a></blockquote>`;

    if (window.instgrm) {
      window.instgrm.Embeds.process();
    } else if (!document.getElementById("ig-embed-js")) {
      const script = document.createElement("script");
      script.id = "ig-embed-js";
      script.async = true;
      script.src = "https://www.instagram.com/embed.js";
      document.body.appendChild(script);
    }
  }

  // ------------------------------ Selection --------------------------------

  function selectSpot(id, fromList) {
    listEl.querySelectorAll(".card").forEach((c) => c.classList.toggle("selected", c.dataset.id === id));
    const onMap = FoodMap.select(id);
    if (fromList && onMap && window.matchMedia("(max-width: 860px)").matches) setView("map");
  }

  function onMarkerClick(id) {
    selectSpot(id, false);
    const card = listEl.querySelector(`.card[data-id="${CSS.escape(id)}"]`);
    if (card) card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function setView(mode) {
    document.body.classList.toggle("map-view", mode === "map");
    viewToggle.querySelector('[data-mode="map"]').hidden = mode === "map";
    viewToggle.querySelector('[data-mode="list"]').hidden = mode !== "map";
    if (mode === "map") FoodMap.invalidateSize();
  }

  // ------------------------------ Boot -------------------------------------

  async function init() {
    FoodMap.init();
    searchEl.addEventListener("input", (e) => { query = e.target.value.trim(); applyFilters(); });
    $("clear-filters").addEventListener("click", clearFilters);
    viewToggle.addEventListener("click", () =>
      setView(document.body.classList.contains("map-view") ? "list" : "map"));

    try {
      const res = await fetch("data/spots.json", { cache: "no-cache" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      allSpots = data.spots || [];
      if (data.updated_at) $("last-updated").textContent = `Updated ${fmtDate(data.updated_at)}`;
    } catch (err) {
      console.error(err);
      const toast = document.createElement("div");
      toast.className = "toast";
      toast.textContent = "Couldn't load the restaurant data. Try again later.";
      $("toast-container").appendChild(toast);
    }
    renderChips();
    applyFilters();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
