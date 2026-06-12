/**
 * Leaflet map wrapper.
 *
 * Owns the map instance and all markers. The app layer calls:
 *   FoodMap.init()
 *   FoodMap.setRestaurants(list, onMarkerClick)
 *   FoodMap.select(id)         — highlight + popup + pan
 *   FoodMap.clearSelection()
 *
 * Tiles: CARTO Positron — a quiet, light basemap that lets the
 * chili-colored pins carry the visual weight (free tier, attribution required).
 */

const FoodMap = (() => {
  const HOUSTON_CENTER = [29.7604, -95.3698];

  let map = null;
  let markersById = new Map();
  let selectedId = null;

  function init() {
    map = L.map("map", {
      center: HOUSTON_CENTER,
      zoom: 11,
      zoomControl: false,
      attributionControl: true,
    });

    L.control.zoom({ position: "bottomright" }).addTo(map);

    L.tileLayer(
      "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
      {
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
        subdomains: "abcd",
        maxZoom: 19,
      }
    ).addTo(map);
  }

  function _pinIcon() {
    return L.divIcon({
      className: "pin-wrap",
      html: '<div class="pin"></div>',
      iconSize: [16, 16],
      iconAnchor: [8, 8],
      popupAnchor: [0, -10],
    });
  }

  function _photoSrc(r) {
    if (r.image_path) return `/images/${r.image_path}`;
    return r.image_url || null;
  }

  function _popupHtml(r) {
    const photo = _photoSrc(r);
    const meta = [r.cuisine, r.price_range].filter(Boolean).join(" · ");
    return `
      <div class="popup-card">
        ${photo ? `<div class="popup-photo"><img src="${photo}" alt="" onerror="this.parentElement.remove()" /></div>` : ""}
        <div class="popup-body">
          <div class="popup-name">${r.name}</div>
          ${meta ? `<div class="popup-meta">${meta}</div>` : ""}
          ${r.address ? `<div class="popup-address">${r.address}</div>` : ""}
          ${r.post_url ? `<a class="popup-link" href="${r.post_url}" target="_blank" rel="noopener">See the post &#8599;</a>` : ""}
        </div>
      </div>`;
  }

  /** Replace all markers with the given restaurant list. */
  function setRestaurants(restaurants, onMarkerClick) {
    markersById.forEach((m) => m.remove());
    markersById = new Map();

    const withCoords = restaurants.filter(
      (r) => r.latitude != null && r.longitude != null
    );

    withCoords.forEach((r) => {
      const marker = L.marker([r.latitude, r.longitude], { icon: _pinIcon() })
        .addTo(map)
        .bindPopup(_popupHtml(r), { closeButton: false, maxWidth: 250 });

      marker.on("click", () => onMarkerClick && onMarkerClick(r.id));
      markersById.set(r.id, marker);
    });

    if (withCoords.length > 0) {
      const bounds = L.latLngBounds(
        withCoords.map((r) => [r.latitude, r.longitude])
      );
      map.fitBounds(bounds, { padding: [48, 48], maxZoom: 14 });
    }
  }

  /** Highlight a marker, open its popup, and pan to it. */
  function select(id) {
    clearSelection();
    const marker = markersById.get(id);
    if (!marker) return false;

    selectedId = id;
    const el = marker.getElement();
    if (el) el.classList.add("pin-selected");

    map.flyTo(marker.getLatLng(), Math.max(map.getZoom(), 14), {
      duration: 0.6,
    });
    marker.openPopup();
    return true;
  }

  function clearSelection() {
    if (selectedId == null) return;
    const prev = markersById.get(selectedId);
    if (prev) {
      const el = prev.getElement();
      if (el) el.classList.remove("pin-selected");
      prev.closePopup();
    }
    selectedId = null;
  }

  /** Leaflet needs a size refresh when its container becomes visible. */
  function invalidateSize() {
    if (map) setTimeout(() => map.invalidateSize(), 60);
  }

  return { init, setRestaurants, select, clearSelection, invalidateSize };
})();
