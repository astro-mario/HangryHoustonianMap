/**
 * Leaflet map wrapper. Owns the map and all markers.
 *
 *   FoodMap.init()
 *   FoodMap.setSpots(list, popupHtml, onMarkerClick)
 *   FoodMap.select(id)   — highlight + popup + pan
 *
 * Tiles: CARTO Positron on OpenStreetMap data (attribution required).
 */

const FoodMap = (() => {
  const HOUSTON_CENTER = [29.7604, -95.3698];

  let map = null;
  let markersById = new Map();
  let selectedId = null;

  function init() {
    map = L.map("map", { center: HOUSTON_CENTER, zoom: 11, zoomControl: false });
    L.control.zoom({ position: "bottomright" }).addTo(map);
    L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", {
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
      subdomains: "abcd",
      maxZoom: 19,
    }).addTo(map);
  }

  function pinIcon() {
    return L.divIcon({
      className: "pin-wrap",
      html: '<div class="pin"></div>',
      iconSize: [16, 16],
      iconAnchor: [8, 8],
      popupAnchor: [0, -10],
    });
  }

  /** Replace all markers with the given list. popupHtml(spot) must return safe HTML. */
  function setSpots(spots, popupHtml, onMarkerClick) {
    markersById.forEach((m) => m.remove());
    markersById = new Map();
    selectedId = null;

    const pinned = spots.filter((s) => s.lat != null && s.lng != null);
    pinned.forEach((s) => {
      const marker = L.marker([s.lat, s.lng], { icon: pinIcon(), title: s.name })
        .addTo(map)
        .bindPopup(popupHtml(s), { closeButton: false, maxWidth: 250 });
      marker.on("click", () => onMarkerClick(s.id));
      markersById.set(s.id, marker);
    });

    if (pinned.length > 0) {
      map.fitBounds(L.latLngBounds(pinned.map((s) => [s.lat, s.lng])), {
        padding: [48, 48],
        maxZoom: 14,
      });
    }
  }

  function select(id) {
    const prev = markersById.get(selectedId);
    if (prev && prev.getElement()) prev.getElement().classList.remove("pin-selected");
    selectedId = null;

    const marker = markersById.get(id);
    if (!marker) return false;

    selectedId = id;
    if (marker.getElement()) marker.getElement().classList.add("pin-selected");
    map.flyTo(marker.getLatLng(), Math.max(map.getZoom(), 14), { duration: 0.6 });
    marker.openPopup();
    return true;
  }

  /** Leaflet needs a size refresh when its container becomes visible. */
  function invalidateSize() {
    if (map) setTimeout(() => map.invalidateSize(), 60);
  }

  return { init, setSpots, select, invalidateSize };
})();
