// The map. It shows Google Maps when a Google key is set (config.js),
// and the free OpenFreeMap map when there is no key or Google does not load.
// app.js uses only these four calls:
//   MapView.addPin(place, popupHtml)   MapView.setVisible(id, true/false)
//   MapView.focus(id)                  MapView.resize()

const MapView = (() => {
  const HOUSTON = { lat: 29.76, lng: -95.37 };
  const START_ZOOM = 11;
  const cfg = window.MAP_CONFIG || {};
  const holder = document.getElementById("map");

  // Each map draws in its own box inside #map, so we can throw one away cleanly.
  function newBox() {
    const box = document.createElement("div");
    box.style.cssText = "width:100%;height:100%";
    holder.replaceChildren(box);
    return box;
  }

  const pins = new Map(); // id -> { place, html, visible }
  let base = null; // the map that is in use now (Google or backup)

  function loadScript(src) {
    return new Promise((ok, fail) => {
      const s = document.createElement("script");
      s.src = src;
      s.async = true;
      s.onload = ok;
      s.onerror = fail;
      document.head.appendChild(s);
    });
  }
  function loadCss(href) {
    const l = document.createElement("link");
    l.rel = "stylesheet";
    l.href = href;
    // Put it before style.css, so the site's own map styles still win.
    const site = document.querySelector('link[href="style.css"]');
    document.head.insertBefore(l, site);
  }

  // ---- Google Maps ----
  async function startGoogle() {
    await new Promise((ok, fail) => {
      window.__googleMapReady = ok;
      // Google calls this if the key is wrong, or not allowed on this website.
      window.gm_authFailure = () => switchToBackup("Google Maps refused the key");
      const q = new URLSearchParams({
        key: cfg.googleMapsKey, v: "weekly", loading: "async",
        libraries: "marker", callback: "__googleMapReady",
      });
      loadScript("https://maps.googleapis.com/maps/api/js?" + q).catch(fail);
    });

    if (switched) throw new Error("Already using the backup map");
    const el = newBox();
    const map = new google.maps.Map(el, {
      center: HOUSTON,
      zoom: START_ZOOM,
      // A Map ID is needed for the pins. DEMO_MAP_ID works until you make your own.
      mapId: cfg.googleMapId || "DEMO_MAP_ID",
      clickableIcons: false, // Google's own shop icons do not open pop-ups
      mapTypeControl: false,
      streetViewControl: false,
      fullscreenControl: false,
    });
    const popup = new google.maps.InfoWindow({ maxWidth: 280 });
    const markers = {};
    map.addListener("click", () => popup.close());

    // Pin colors: the site's brand colors from style.css, if it has them.
    const css = getComputedStyle(document.documentElement);
    const color = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
    const pinStyle = {
      background: color("--chili", "#e8432e"),
      borderColor: color("--ink", "#2a1712"),
      glyphColor: color("--cream", "#fff6ea"),
    };

    return {
      draw(id, pin) {
        const m = new google.maps.marker.AdvancedMarkerElement({
          position: { lat: pin.place.lat, lng: pin.place.lng },
          title: pin.place.name,
          content: new google.maps.marker.PinElement(pinStyle).element,
          gmpClickable: true,
        });
        m.addEventListener("gmp-click", () => {
          popup.setContent(pin.html);
          popup.open({ anchor: m, map });
        });
        markers[id] = m;
      },
      show(id, on) { if (markers[id]) markers[id].map = on ? map : null; },
      focus(id) {
        const m = markers[id];
        if (!m) return;
        popup.close();
        map.setZoom(15);
        map.setCenter(m.position);
        // Open the pop-up after the map stops moving, so it can pan to fit on small screens.
        google.maps.event.addListenerOnce(map, "idle", () => {
          popup.setContent(pins.get(id).html);
          popup.open({ anchor: m, map });
        });
      },
      resize() {}, // Google redraws by itself when its box changes size
      remove() { popup.close(); el.remove(); },
    };
  }

  // ---- Backup: OpenFreeMap (free, no key) ----
  async function startBackup() {
    loadCss("https://unpkg.com/leaflet@1.9.4/dist/leaflet.css");
    loadCss("https://unpkg.com/maplibre-gl@5.24.1/dist/maplibre-gl.css");
    await loadScript("https://unpkg.com/leaflet@1.9.4/dist/leaflet.js");
    await loadScript("https://unpkg.com/maplibre-gl@5.24.1/dist/maplibre-gl.js")
      .then(() => loadScript("https://unpkg.com/@maplibre/maplibre-gl-leaflet@0.1.4/dist/leaflet-maplibre-gl.js"))
      .catch(() => {}); // if these fail, plain OpenStreetMap is used below

    const el = newBox();
    const map = L.map(el).setView([HOUSTON.lat, HOUSTON.lng], START_ZOOM);

    if (L.maplibreGL) {
      // OpenFreeMap "Liberty" style. It looks like Google or Apple street maps.
      const gl = L.maplibreGL({
        style: "https://tiles.openfreemap.org/styles/liberty",
        attribution:
          '<a href="https://openfreemap.org" target="_blank">OpenFreeMap</a> ' +
          '&copy; <a href="https://www.openmaptiles.org/" target="_blank">OpenMapTiles</a> ' +
          'Data from <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>',
      }).addTo(map).getMaplibreMap();
      // Hide the map's own shop and bus-stop icons, so our pins stand out.
      gl.on("style.load", () => {
        for (const layer of gl.getStyle().layers) {
          if (layer["source-layer"] === "poi") gl.setLayoutProperty(layer.id, "visibility", "none");
        }
      });
    } else {
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        maxZoom: 19,
      }).addTo(map);
    }

    const markers = {};
    return {
      draw(id, pin) {
        markers[id] = L.marker([pin.place.lat, pin.place.lng], { title: pin.place.name }).bindPopup(pin.html);
      },
      show(id, on) { if (markers[id]) on ? markers[id].addTo(map) : markers[id].remove(); },
      focus(id) {
        const m = markers[id];
        if (!m) return;
        map.invalidateSize();
        // Jump with no animation, so the pop-up can pan to fit on small screens.
        map.setView(m.getLatLng(), 15, { animate: false });
        m.openPopup();
      },
      resize() { map.invalidateSize(); },
      remove() {},
    };
  }

  // Draw every pin we know on the map in use.
  function drawAll() {
    for (const [id, pin] of pins) {
      base.draw(id, pin);
      base.show(id, pin.visible);
    }
  }

  let switched = false;
  async function switchToBackup(why) {
    if (switched) return;
    switched = true;
    console.warn(why + ". Using the free backup map.");
    if (base) base.remove();
    base = null;
    base = await startBackup();
    drawAll();
  }

  const ready = (cfg.googleMapsKey ? startGoogle() : Promise.reject(new Error("No Google key")))
    .then((g) => { if (!switched) { base = g; drawAll(); } })
    .catch((e) => switchToBackup(e && e.message ? e.message : "Google Maps did not load"));

  // ---- The calls app.js uses ----
  return {
    ready,
    addPin(place, html) {
      if (place.lat == null) return;
      const pin = { place, html, visible: false };
      pins.set(place.id, pin);
      if (base) base.draw(place.id, pin);
    },
    setVisible(id, on) {
      const pin = pins.get(id);
      if (!pin) return;
      pin.visible = on;
      if (base) base.show(id, on);
    },
    has(id) { return pins.has(id); },
    focus(id) { if (base) base.focus(id); },
    resize() { if (base) base.resize(); },
  };
})();
