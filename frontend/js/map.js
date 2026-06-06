/**
 * Leaflet map module.
 *
 * Responsibilities:
 *  - Initialise the map centred on Houston
 *  - Add / remove restaurant markers
 *  - Open popups on marker click
 *  - Expose flyTo() so the sidebar can pan-to on card click
 */

const HOUSTON_CENTER = [29.7604, -95.3698];
const DEFAULT_ZOOM = 11;

// Custom pin SVG using the accent colour
const PIN_ICON = L.divIcon({
  className: "",
  html: `<svg xmlns="http://www.w3.org/2000/svg" width="28" height="36" viewBox="0 0 28 36">
    <path fill="#e8633a" stroke="#c44f27" stroke-width="1.5"
      d="M14 1C7.4 1 2 6.4 2 13c0 9 12 22 12 22S26 22 26 13C26 6.4 20.6 1 14 1z"/>
    <circle cx="14" cy="13" r="5" fill="#fff" opacity="0.9"/>
  </svg>`,
  iconSize: [28, 36],
  iconAnchor: [14, 36],
  popupAnchor: [0, -38],
});

let _map = null;
// Map of restaurant id → Leaflet marker
const _markers = new Map();

/**
 * Initialise the Leaflet map into the given DOM element id.
 * @param {string} containerId
 */
export function initMap(containerId) {
  _map = L.map(containerId, {
    center: HOUSTON_CENTER,
    zoom: DEFAULT_ZOOM,
    zoomControl: true,
  });

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    maxZoom: 19,
  }).addTo(_map);

  return _map;
}

/**
 * Build the popup HTML for a restaurant object.
 */
function _buildPopupHTML(r) {
  const cuisine   = r.cuisine     ? `<span class="tag">${escHtml(r.cuisine)}</span>` : "";
  const price     = r.price_range ? `<span class="tag price">${escHtml(r.price_range)}</span>` : "";
  const desc      = r.description ? `<div class="popup-desc">${escHtml(r.description)}</div>` : "";
  const address   = r.address     ? `<div class="popup-address">📍 ${escHtml(r.address)}</div>` : "";
  const hours     = r.hours       ? `<div class="popup-address">🕐 ${escHtml(r.hours)}</div>` : "";
  const igHandle  = r.instagram_handle ? r.instagram_handle.replace(/^@/, "") : null;

  const links = [];
  if (r.post_url)
    links.push(`<a class="popup-link" href="${r.post_url}" target="_blank" rel="noopener">📸 Instagram post</a>`);
  if (igHandle)
    links.push(`<a class="popup-link" href="https://instagram.com/${igHandle}" target="_blank" rel="noopener">@${igHandle}</a>`);

  return `
    <div style="min-width:200px; max-width:280px;">
      <div class="popup-name">${escHtml(r.name)}</div>
      <div class="popup-meta">${cuisine}${price}</div>
      ${desc}
      ${address}
      ${hours}
      ${links.length ? `<div class="popup-links">${links.join("")}</div>` : ""}
    </div>`;
}

/**
 * Render all restaurants that have coordinates as map markers.
 * Clears existing markers first.
 * @param {Array} restaurants
 * @param {Function} onMarkerClick - called with (restaurantId)
 */
export function renderMarkers(restaurants, onMarkerClick) {
  // Clear existing
  _markers.forEach((marker) => marker.remove());
  _markers.clear();

  restaurants.forEach((r) => {
    if (r.latitude == null || r.longitude == null) return;

    const marker = L.marker([r.latitude, r.longitude], { icon: PIN_ICON })
      .addTo(_map)
      .bindPopup(_buildPopupHTML(r), { maxWidth: 300 });

    marker.on("click", () => onMarkerClick(r.id));
    _markers.set(r.id, marker);
  });
}

/**
 * Pan + zoom the map to a restaurant and open its popup.
 * @param {number} restaurantId
 */
export function flyToRestaurant(restaurantId) {
  const marker = _markers.get(restaurantId);
  if (!marker) return;
  _map.flyTo(marker.getLatLng(), 15, { animate: true, duration: 0.6 });
  marker.openPopup();
}

/** Simple HTML escaping to prevent XSS in popups. */
function escHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
