// Admin "Game" page: shows zones, spots and cards on a map and lets an admin add or remove them.
// All changes go through the admin API with the session's CSRF token (X-CSRF-Token header).
(function () {
  "use strict";

  const CSRF = document.querySelector('meta[name="csrf-token"]').content;
  const ZONE_STYLE = {
    play_area: { color: "#1f7a4d", weight: 3, fillOpacity: 0.04, dashArray: "6 6" },
    restricted: { color: "#b3261e", weight: 2, fillOpacity: 0.25 },
    dangerous: { color: "#d9822b", weight: 2, fillOpacity: 0.25 },
  };
  const RARITY_COLOR = { common: "#8a8a85", rare: "#2f6fd3", epic: "#8e3fd0", legendary: "#e08a00" };

  const statusEl = document.getElementById("status");
  const map = L.map("game-map", { zoomControl: true }).setView([43.2555, 76.943], 17);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 20, maxNativeZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);

  const layers = { zones: L.layerGroup().addTo(map), spots: L.layerGroup().addTo(map), cards: L.layerGroup().addTo(map) };
  const draft = L.layerGroup().addTo(map);
  let data = { zones: [], spots: [], cards: [] };
  let mode = null;        // null, "zone", "spot" or "card"
  // The forms are the source of truth: clicking the map only fills them in, so everything can also be typed
  // with the keyboard (WCAG 2.1.1). Zone corners live in a textarea, spot/card positions in lat/lng inputs.
  let fitted = false;

  // ---------- helpers ----------
  function say(text, bad) {
    statusEl.textContent = text;
    statusEl.classList.toggle("bad", !!bad);
    statusEl.classList.toggle("ok", !bad && !!text);
  }

  async function api(method, path, body) {
    const res = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: Object.assign({ "X-CSRF-Token": CSRF }, body ? { "Content-Type": "application/json" } : {}),
      body: body ? JSON.stringify(body) : undefined,
    });
    let payload = null;
    try { payload = await res.json(); } catch (e) { /* empty body */ }
    if (!res.ok) {
      let msg = payload && payload.detail;
      if (Array.isArray(msg)) msg = msg.map((d) => d.msg).join("; ");
      throw new Error(msg || "Request failed (" + res.status + ")");
    }
    return payload;
  }

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (k === "class") node.className = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    });
    children.flat().forEach((c) => node.append(c instanceof Node ? c : document.createTextNode(String(c))));
    return node;
  }

  function removeButton(label, onClick) {
    return el("button", { type: "button", class: "small-btn", onclick: onClick }, label);
  }

  function fmt(n) { return Number(n).toFixed(6); }

  function validPoint(lat, lng) {
    return Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180;
  }

  // "43.2556, 76.9431" or "43.2556 76.9431" -> [43.2556, 76.9431], or null
  function parsePoint(text) {
    const parts = String(text).trim().split(/[\s,;]+/).filter(Boolean).map(Number);
    return parts.length === 2 && validPoint(parts[0], parts[1]) ? parts : null;
  }

  function readCorners() {
    const lines = forms.zone.elements.corners.value.split("\n").map((l) => l.trim()).filter(Boolean);
    const points = lines.map(parsePoint);
    const bad = points.findIndex((p) => p === null);
    return { points: points.filter(Boolean), badLine: bad === -1 ? null : bad + 1 };
  }

  function readPoint(form) {
    const lat = parseFloat(String(form.elements.lat.value).replace(",", "."));
    const lng = parseFloat(String(form.elements.lng.value).replace(",", "."));
    return validPoint(lat, lng) ? [lat, lng] : null;
  }

  // ---------- loading and drawing ----------
  async function load() {
    try {
      const [zones, spots, cards] = await Promise.all([
        api("GET", "/admin/zones"), api("GET", "/admin/spots"), api("GET", "/admin/cards"),
      ]);
      data = { zones, spots: spots.filter((s) => s.is_active), cards };
      render();
    } catch (e) {
      say("Could not load the map data: " + e.message, true);
    }
  }

  function spotName(id) {
    const s = data.spots.find((x) => x.id === id);
    return s ? s.name : "—";
  }

  function render() {
    Object.values(layers).forEach((g) => g.clearLayers());

    // Zones (play areas first so blocked zones are drawn on top).
    const order = { play_area: 0, dangerous: 1, restricted: 2 };
    [...data.zones].sort((a, b) => order[a.kind] - order[b.kind]).forEach((z) => {
      const shape = L.geoJSON(z.geometry, { style: ZONE_STYLE[z.kind] || {} });
      shape.bindPopup(() => popup(z.name, z.kind.replace("_", " "), "Turn off zone", () => deactivate("zone", z)));
      layers.zones.addLayer(shape);
    });

    data.spots.forEach((s) => {
      const m = L.circleMarker([s.lat, s.lng], { radius: 11, color: "#1f1f1d", weight: 3, fillColor: "#ffffff", fillOpacity: 0.9 });
      m.bindPopup(() => popup(s.name,
        `photos ${s.photos} · need ${s.need} · cards ${s.cards_active}/${s.cards_claimed}/${s.cards_respawning}`,
        "Turn off spot", () => deactivate("spot", s)));
      layers.spots.addLayer(m);
    });

    data.cards.forEach((c) => {
      const claimed = c.status === "claimed";
      const m = L.circleMarker([c.lat, c.lng], {
        radius: 6, color: RARITY_COLOR[c.rarity] || "#888", weight: 2,
        fillColor: RARITY_COLOR[c.rarity] || "#888", fillOpacity: claimed ? 0.25 : 0.85, opacity: claimed ? 0.5 : 1,
      });
      m.bindPopup(() => popup(c.rarity + " card", `${c.status} · ${c.base_reward} coins · spot: ${spotName(c.spot_id)}`,
        "Remove card", () => deactivate("card", c)));
      layers.cards.addLayer(m);
    });

    renderLists();

    if (!fitted) {
      const play = data.zones.filter((z) => z.kind === "play_area");
      if (play.length) map.fitBounds(L.geoJSON(play.map((z) => z.geometry)).getBounds(), { padding: [20, 20] });
      fitted = true;
    }
  }

  function popup(title, line, buttonLabel, onClick) {
    return el("div", { class: "popup" },
      el("strong", {}, title), el("div", { class: "small muted" }, line),
      el("button", { type: "button", class: "small-btn danger-text", onclick: onClick }, buttonLabel));
  }

  function renderLists() {
    const zb = document.getElementById("zones-body");
    zb.replaceChildren(...data.zones.map((z) => el("tr", {},
      el("td", {}, z.name), el("td", {}, z.kind.replace("_", " ")),
      el("td", {}, removeButton("Turn off", () => deactivate("zone", z))))));
    document.getElementById("zones-count").textContent = data.zones.length;

    const sb = document.getElementById("spots-body");
    sb.replaceChildren(...data.spots.map((s) => el("tr", {},
      el("td", {}, el("button", { type: "button", class: "link", onclick: () => map.setView([s.lat, s.lng], 19) }, s.name)),
      el("td", {}, s.photos), el("td", {}, s.need),
      el("td", {}, `${s.cards_active} / ${s.cards_claimed} / ${s.cards_respawning}`),
      el("td", {}, removeButton("Turn off", () => deactivate("spot", s))))));
    document.getElementById("spots-count").textContent = data.spots.length;

    const cb = document.getElementById("cards-body");
    cb.replaceChildren(...data.cards.map((c) => el("tr", {},
      el("td", {}, el("span", { class: "dot r-" + c.rarity }), " ", c.rarity),
      el("td", {}, c.status), el("td", {}, spotName(c.spot_id)),
      el("td", {}, el("button", { type: "button", class: "link", onclick: () => map.setView([c.lat, c.lng], 20) },
        `${fmt(c.lat)}, ${fmt(c.lng)}`)),
      el("td", {}, removeButton("Remove", () => deactivate("card", c))))));
    document.getElementById("cards-count").textContent = data.cards.length;
  }

  async function deactivate(kind, item) {
    const names = { zone: "zone", spot: "spot", card: "card" };
    const label = item.name || item.rarity + " card";
    const warn = kind === "spot" ? "\nCaught cards here will stop respawning." :
                 kind === "zone" ? "\nCards it removed will not come back automatically." : "";
    if (!window.confirm(`Turn off ${names[kind]} "${label}"?${warn}`)) return;
    try {
      await api("POST", `/admin/${kind}s/${item.id}/deactivate`);
      map.closePopup();
      say(`${label}: turned off.`);
      await load();
    } catch (e) {
      say(e.message, true);
    }
  }

  // ---------- modes ----------
  const forms = { zone: document.getElementById("zone-form"), spot: document.getElementById("spot-form"), card: document.getElementById("card-form") };
  const modeButtons = document.querySelectorAll("[data-mode]");

  function setMode(next) {
    mode = next;
    map.closePopup();
    draft.clearLayers();
    forms.zone.elements.corners.value = "";
    [forms.spot, forms.card].forEach((f) => { f.elements.lat.value = ""; f.elements.lng.value = ""; });
    Object.entries(forms).forEach(([k, f]) => { f.hidden = k !== next; });
    modeButtons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === next)));
    document.getElementById("game-map").classList.toggle("picking", !!next);
    updateCorners();
    if (next) forms[next].querySelector("input, select").focus();
  }

  modeButtons.forEach((b) => b.addEventListener("click", () => setMode(mode === b.dataset.mode ? null : b.dataset.mode)));
  document.querySelectorAll(".cancel").forEach((b) => b.addEventListener("click", () => setMode(null)));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && mode) setMode(null); });

  function updateCorners() {
    const { points: corners, badLine } = readCorners();
    document.getElementById("zone-points").textContent = corners.length + (corners.length === 1 ? " corner" : " corners") +
      (badLine ? ` · line ${badLine} is not "latitude, longitude"` : "");
    if (mode !== "zone") return;
    draft.clearLayers();
    const style = ZONE_STYLE[forms.zone.elements.kind.value] || {};
    if (corners.length >= 3) draft.addLayer(L.polygon(corners, Object.assign({}, style, { dashArray: "4 4" })));
    else if (corners.length === 2) draft.addLayer(L.polyline(corners, { color: style.color, dashArray: "4 4" }));
    corners.forEach((c) => draft.addLayer(L.circleMarker(c, { radius: 4, color: style.color || "#333", fillOpacity: 1 })));
  }
  forms.zone.elements.kind.addEventListener("change", updateCorners);
  forms.zone.elements.corners.addEventListener("input", updateCorners);
  document.getElementById("zone-undo").addEventListener("click", () => {
    const area = forms.zone.elements.corners;
    const lines = area.value.split("\n").filter((l) => l.trim());
    lines.pop();
    area.value = lines.join("\n");
    updateCorners();
  });

  function drawPickedPoint() {
    if (mode !== "spot" && mode !== "card") return;
    draft.clearLayers();
    const p = readPoint(forms[mode]);
    if (!p) return;
    draft.addLayer(L.circleMarker(p, { radius: mode === "spot" ? 11 : 6, color: "#2f5bd3", weight: 3, fillOpacity: 0.3 }));
    if (mode === "spot") draft.addLayer(L.circle(p, { radius: 15, color: "#2f5bd3", weight: 1, fillOpacity: 0.05 }));
  }
  [forms.spot, forms.card].forEach((f) => {
    f.elements.lat.addEventListener("input", drawPickedPoint);
    f.elements.lng.addEventListener("input", drawPickedPoint);
  });

  map.on("click", (e) => {
    const p = [e.latlng.lat, e.latlng.lng];
    if (mode === "zone") {
      const area = forms.zone.elements.corners;
      area.value = (area.value.trim() ? area.value.trim() + "\n" : "") + `${fmt(p[0])}, ${fmt(p[1])}`;
      updateCorners();
    } else if (mode === "spot" || mode === "card") {
      forms[mode].elements.lat.value = fmt(p[0]);
      forms[mode].elements.lng.value = fmt(p[1]);
      drawPickedPoint();
    }
  });

  forms.zone.addEventListener("submit", async (e) => {
    e.preventDefault();
    const { points: corners, badLine } = readCorners();
    if (badLine) return say(`Corner line ${badLine} is not "latitude, longitude".`, true);
    if (corners.length < 3) return say("Add at least 3 corners: click the map or type them.", true);
    const ring = corners.map(([lat, lng]) => [lng, lat]);
    ring.push(ring[0]);
    const f = forms.zone.elements;
    try {
      const r = await api("POST", "/admin/zones", {
        name: f.name.value.trim(), kind: f.kind.value, geojson: { type: "Polygon", coordinates: [ring] },
      });
      say(`Zone saved.` + (r.cards_deactivated ? ` ${r.cards_deactivated} card(s) inside it were turned off.` : ""));
      f.name.value = "";
      setMode(null);
      await load();
    } catch (err) { say(err.message, true); }
  });

  forms.spot.addEventListener("submit", async (e) => {
    e.preventDefault();
    const point = readPoint(forms.spot);
    if (!point) return say("Enter a valid latitude and longitude, or click the map.", true);
    const f = forms.spot.elements;
    try {
      const r = await api("POST", "/admin/spots", { name: f.name.value.trim(), lat: point[0], lng: point[1] });
      say(`Spot "${r.name}" saved, ${r.cards_linked} existing card(s) linked.`);
      f.name.value = "";
      setMode(null);
      await load();
    } catch (err) { say(err.message, true); }
  });

  forms.card.addEventListener("submit", async (e) => {
    e.preventDefault();
    const point = readPoint(forms.card);
    if (!point) return say("Enter a valid latitude and longitude, or click the map.", true);
    try {
      const r = await api("POST", "/admin/cards", { lat: point[0], lng: point[1], rarity: forms.card.elements.rarity.value });
      say(`${r.rarity} card saved` + (r.spot_id ? ` as a slot of spot "${spotName(r.spot_id)}".` : "."));
      forms.card.elements.lat.value = "";
      forms.card.elements.lng.value = "";
      draft.clearLayers();
      await load();
    } catch (err) { say(err.message, true); }
  });

  load();
})();
