// Map page: reads restaurants.json and shows each place as a card and a map pin.

// The map itself (Google Maps, or a free backup) lives in map.js.

const els = {
  cards: document.getElementById("cards"),
  count: document.getElementById("count"),
  search: document.getElementById("search"),
  cuisine: document.getElementById("cuisine"),
  toggle: document.getElementById("toggle"),
};
let places = [];

// Escape text before putting it in HTML.
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const latestPost = (p) => p.posts[p.posts.length - 1] || {};
const meta = (p) => [p.cuisine, p.price].filter(Boolean).map(esc).join(" · ");

function popupHtml(p) {
  const post = latestPost(p);
  return `<div class="popup">
    ${post.photo ? `<img src="${esc(post.photo)}" alt="">` : ""}
    <h3>${esc(p.name)}</h3>
    <div>${meta(p)}</div>
    ${p.summary ? `<p>${esc(p.summary)}</p>` : ""}
    ${p.address ? `<div>${esc(p.address)}</div>` : ""}
    <p><a href="${esc(post.link)}" target="_blank" rel="noopener">See the post</a> ·
       <a href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(p.name + " " + (p.address || "Houston"))}" target="_blank" rel="noopener">Directions</a></p>
  </div>`;
}

function render() {
  const q = els.search.value.trim().toLowerCase();
  const c = els.cuisine.value;
  const shown = places.filter((p) =>
    (!c || p.cuisine === c) &&
    (!q || [p.name, p.cuisine, p.address, p.summary].join(" ").toLowerCase().includes(q))
  );

  els.count.textContent = places.length
    ? `${shown.length} of ${places.length} places`
    : "No places yet. The map fills in after the first update runs.";

  els.cards.innerHTML = shown.map((p) => {
    const post = latestPost(p);
    return `<li class="card" data-id="${esc(p.id)}">
      ${post.photo ? `<img src="${esc(post.photo)}" alt="" loading="lazy">` : ""}
      <div>
        <h2>${esc(p.name)}</h2>
        <div class="meta">${meta(p)}</div>
        ${p.summary ? `<p>${esc(p.summary)}</p>` : ""}
        ${p.lat == null ? `<div class="nomap">Not on the map yet</div>` : ""}
      </div>
    </li>`;
  }).join("");

  const ids = new Set(shown.map((p) => p.id));
  for (const p of places) MapView.setVisible(p.id, ids.has(p.id));
}

function focus(id) {
  document.querySelectorAll(".card").forEach((el) => el.classList.toggle("active", el.dataset.id === id));
  if (!MapView.has(id)) return;
  document.body.classList.add("show-map");
  els.toggle.textContent = "Show list";
  MapView.focus(id);
}

els.cards.addEventListener("click", (e) => {
  const card = e.target.closest(".card");
  if (card) focus(card.dataset.id);
});
els.search.addEventListener("input", render);
els.cuisine.addEventListener("change", render);
els.toggle.addEventListener("click", () => {
  const showMap = document.body.classList.toggle("show-map");
  els.toggle.textContent = showMap ? "Show list" : "Show map";
  MapView.resize();
});

fetch("restaurants.json", { cache: "no-cache" })
  .then((r) => r.json())
  .then((data) => {
    places = data.restaurants || [];
    for (const p of places) MapView.addPin(p, popupHtml(p));
    const cuisines = [...new Set(places.map((p) => p.cuisine).filter(Boolean))].sort();
    els.cuisine.innerHTML += cuisines.map((c) => `<option>${esc(c)}</option>`).join("");
    render();
  })
  .catch(() => { els.count.textContent = "Could not load the restaurant list."; });
