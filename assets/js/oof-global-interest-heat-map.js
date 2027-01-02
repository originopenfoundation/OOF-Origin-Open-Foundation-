(function () {
  "use strict";

  const COLORS = { "very-high": "#167a45", high: "#167a45", moderate: "#2468b4", emerging: "#d6a51f", insufficient: "#a3a3a3" };
  const STATUS_LABELS = { "very-high": "High Interest", high: "High Interest", moderate: "Moderate Interest", emerging: "Emerging Interest", insufficient: "Insufficient Signal" };
  const MOMENTUM_LABELS = { "rapidly-rising": "Rapidly rising", rising: "Rising", stable: "Stable", declining: "Declining" };
  const PUBLIC_STATUS_ORDER = { "very-high": 0, high: 1, moderate: 2, emerging: 3, insufficient: 4 };
  const WORLD_BOUNDS = [[-58, -180], [84, 180]];
  const STALE_AFTER_MS = 36 * 60 * 60 * 1000;
  const SHORT_COUNTRY_NAMES = { CN: "China", US: "USA" };
  const regionNames = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames(["en"], { type: "region" }) : null;

  const container = document.getElementById("global-interest-globe");
  const fallback = document.getElementById("global-interest-fallback");
  const select = document.getElementById("global-interest-country-select");
  const countryList = document.getElementById("global-interest-country-list");
  const card = document.getElementById("global-interest-country-card");
  const countryName = document.getElementById("global-interest-country-name");
  const countryStatus = document.getElementById("global-interest-country-status");
  const countryMomentum = document.getElementById("global-interest-country-momentum");
  const viewControls = document.querySelector(".oof-global-interest-view-controls");
  const dataModeControls = document.querySelector('.oof-global-interest-data-mode[aria-label="Traffic quality view"]');
  const periodControls = document.querySelector(".oof-global-interest-period-mode");
  const periodLimitation = document.getElementById("global-interest-period-limitation");
  const mapTitle = document.getElementById("global-interest-map-title");
  const viewNotice = document.getElementById("global-interest-view-notice");
  const updated = document.getElementById("global-interest-updated");
  const dataWindow = document.getElementById("global-interest-window");
  const dataSource = document.getElementById("global-interest-source");
  const staleWarning = document.getElementById("global-interest-stale-warning");
  if (!container || !select || !card) return;

  let map;
  let selectedEntry = null;
  let selectedFeature = null;
  let hoveredFeature = null;
  let countryLayers = [];
  let labelLayers = [];
  let catalog = new Map();
  let activeDataset = null;
  let activeWorld = null;
  let interestView = "raw";
  let interestPeriod = "recent";
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const precisePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  function dockAssistant() {
    const dock = document.querySelector(".oof-global-interest-assistant-dock");
    if (!dock) return;
    const attach = () => {
      const root = document.getElementById("lara-root");
      if (!root) return false;
      dock.append(root);
      return true;
    };
    if (!attach()) {
      const observer = new MutationObserver(() => { if (attach()) observer.disconnect(); });
      observer.observe(document.body, { childList: true, subtree: true });
    }
  }
  dockAssistant();

  function countryCode(feature) {
    const properties = feature && feature.properties ? feature.properties : {};
    const candidates = [properties.ISO_A2_EH, properties.ISO_A2];
    return String(candidates.find(code => code && code !== "-99") || "").toUpperCase();
  }

  function countryLabel(feature) {
    const properties = feature && feature.properties ? feature.properties : {};
    return properties.NAME_EN || properties.ADMIN || properties.NAME_LONG || properties.NAME || "Unknown country";
  }

  function shortCountryLabel(name, iso) { return SHORT_COUNTRY_NAMES[iso] || name; }

  function labelForIso(iso) {
    try { return SHORT_COUNTRY_NAMES[iso] || (regionNames && regionNames.of(iso)) || iso; }
    catch (_) { return SHORT_COUNTRY_NAMES[iso] || iso; }
  }

  function featureCenter(feature) {
    const properties = feature && feature.properties ? feature.properties : {};
    const lat = Number(properties.LABEL_Y);
    const lng = Number(properties.LABEL_X);
    return Number.isFinite(lat) && Number.isFinite(lng) ? [lat, lng] : null;
  }

  function isTinyFeature(feature) { return Number((feature && feature.properties ? feature.properties : {}).TINY) > 0; }

  function flagUrl(iso) {
    return /^[A-Z]{2}$/.test(iso) ? `/assets/vendor/flag-icons/flags/4x3/${iso.toLowerCase()}.svg` : "";
  }

  function makeFlag(iso) {
    const url = flagUrl(iso);
    if (!url) return document.createTextNode("");
    const img = document.createElement("img");
    img.className = "oof-interest-flag";
    img.src = url;
    img.alt = "";
    img.addEventListener("error", () => { img.hidden = true; }, { once: true });
    return img;
  }

  function stateForFeature(feature) { return feature.__oofInterest || { status: "insufficient" }; }

  function viewDefinition(dataset = activeDataset) {
    return dataset && dataset.trafficViews ? dataset.trafficViews[interestView] : null;
  }

  function countriesForView(dataset) {
    const definition = viewDefinition(dataset);
    if (interestView === "raw" && dataset.algorithmVersion === "5.0" && definition && definition.periods) {
      return definition.periods[interestPeriod].countries;
    }
    return interestView === "raw" && definition && definition.countryData === "countries" ? dataset.countries || [] : definition && Array.isArray(definition.countries) ? definition.countries : [];
  }

  function applyViewPresentation() {
    const definition = viewDefinition();
    const available = definition && definition.status === "available";
    if (mapTitle) mapTitle.textContent = "OOF® Global Interest Heat Map™";
    if (viewNotice) viewNotice.textContent = available
      ? interestView === "raw" ? "Observed Activity Map" : definition.description
      : definition && definition.reason ? definition.reason : "This traffic quality view is unavailable.";
    if (dataModeControls) dataModeControls.querySelectorAll("button[data-interest-view]").forEach(button => {
      const option = activeDataset && activeDataset.trafficViews && activeDataset.trafficViews[button.dataset.interestView];
      button.hidden = button.dataset.interestView !== "raw" && (!option || option.status !== "available");
      button.setAttribute("aria-pressed", String(button.dataset.interestView === interestView));
    });
  }

  function escapeHtml(value) {
    const span = document.createElement("span");
    span.textContent = value;
    return span.innerHTML;
  }

  function showCountry(entry) {
    card.hidden = !entry;
    if (!entry) {
      countryName.textContent = "Select a country";
      countryStatus.textContent = "Interest classification will appear here.";
      countryMomentum.hidden = true;
      return;
    }
    countryName.replaceChildren(makeFlag(entry.iso), document.createTextNode(` ${entry.name}`));
    if (viewDefinition() && viewDefinition().status !== "available") {
      countryStatus.textContent = "Quality-adjusted classification is unavailable pending sufficient documented evidence.";
      countryMomentum.hidden = true;
      return;
    }
    countryStatus.textContent = `Interest: ${STATUS_LABELS[entry.state.status] || STATUS_LABELS.insufficient}`;
    if (entry.state.momentum && MOMENTUM_LABELS[entry.state.momentum]) {
      countryMomentum.textContent = `Momentum: ${MOMENTUM_LABELS[entry.state.momentum]}`;
      countryMomentum.hidden = false;
    } else {
      countryMomentum.hidden = true;
    }
  }

  function countryStyle(feature) {
    const state = stateForFeature(feature);
    const highlighted = feature === selectedFeature || feature === hoveredFeature;
    const activeTiny = isTinyFeature(feature) && state.status !== "insufficient";
    return { color: highlighted ? "#ffffff" : "rgba(255,255,255,0.68)", weight: feature === selectedFeature ? 3.4 : highlighted ? 2.4 : activeTiny ? 3 : 0.7, opacity: 1, fillColor: COLORS[state.status] || COLORS.insufficient, fillOpacity: state.status === "insufficient" ? 0.7 : 0.92 };
  }

  function validDate(value) {
    if (!value) return null;
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  }

  function readableDate(value) {
    const parsed = validDate(value);
    return parsed ? new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(parsed) + " UTC" : "Unavailable";
  }

  function applyFreshness(dataset) {
    const retrieved = validDate(dataset.lastSuccessfulCloudflareRetrievalAt || dataset.lastCheckedAt);
    if (updated) { updated.dateTime = ""; updated.textContent = "Not yet verified"; }
    const period = dataset.algorithmVersion === "5.0" && dataset.trafficViews.raw.periods[interestPeriod];
    const start = validDate(period ? period.windowStart : dataset.windowStart);
    const end = validDate(period ? period.windowEnd : dataset.windowEnd);
    if (dataWindow) {
      const formatter = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" });
      const lastDay = end && ["4.0", "5.0"].includes(dataset.algorithmVersion) ? new Date(end.getTime() - 1) : end;
      const days = start && end ? Math.round((end - start) / 86400000) : null;
      dataWindow.textContent = start && lastDay ? `Rolling ${days} days: ${formatter.format(start)} to ${formatter.format(lastDay)} (UTC)` : "Observation period unavailable";
    }
    if (dataSource) dataSource.textContent = dataset.source || "Cloudflare Web Analytics";
    if (staleWarning) {
      staleWarning.hidden = Boolean(retrieved) && Date.now() - retrieved.getTime() <= STALE_AFTER_MS;
      staleWarning.textContent = retrieved
        ? "The latest valid dataset is more than 36 hours old. The map remains available while the next verified refresh is pending."
        : "The last successful data retrieval is unavailable, so freshness cannot be verified.";
    }
  }

  function loadVerifiedPublication(dataset) {
    if (!updated || !dataset.dataRevision) return;
    fetch("data/oof-global-interest-publication.json", { cache: "no-store" })
      .then(response => { if (!response.ok) throw new Error("Publication verification unavailable"); return response.json(); })
      .then(status => {
        const verified = validDate(status.verifiedAt);
        const sameDataset = ["dataRevision", "windowStart", "windowEnd", "generatedAt", "lastSuccessfulCloudflareRetrievalAt"]
          .every(key => typeof dataset[key] === "string" && dataset[key] && status[key] === dataset[key]);
        if (!sameDataset || !verified || verified.getTime() > Date.now() + 600000) return;
        updated.dateTime = verified.toISOString();
        updated.textContent = readableDate(verified);
      })
      .catch(() => {});
  }

  function refreshHighlights() { countryLayers.forEach(({ feature, layer }) => layer.setStyle(countryStyle(feature))); }

  function selectCountry(entry, focus) {
    selectedEntry = entry;
    selectedFeature = entry && entry.feature ? entry.feature : null;
    showCountry(entry);
    select.value = entry ? entry.iso : "";
    if (countryList) countryList.querySelectorAll(".oof-global-interest-country-option").forEach(button => button.setAttribute("aria-pressed", String(Boolean(entry) && button.dataset.countryIso === entry.iso)));
    refreshHighlights();
    if (!map || !entry || !entry.feature || !focus) return;
    const center = featureCenter(entry.feature);
    if (center) map.flyTo(center, Math.max(map.getZoom(), isTinyFeature(entry.feature) ? 8 : 4), { animate: !reducedMotion, duration: reducedMotion ? 0 : 0.55 });
  }

  function minimumLabelZoom(feature) {
    if (isTinyFeature(feature) && stateForFeature(feature).status !== "insufficient") return 1;
    const properties = feature.properties || {};
    const sourceZoom = Number(properties.MIN_LABEL);
    const rank = Number(properties.LABELRANK);
    const suggested = Number.isFinite(sourceZoom) && sourceZoom > 0 ? sourceZoom : rank;
    return Math.max(3, Math.min(6, Number.isFinite(suggested) ? suggested : 5));
  }

  function createLabel(feature, minimumZoom, maximumZoom, callout) {
    const center = featureCenter(feature);
    if (!center) return;
    const iso = countryCode(feature);
    const state = stateForFeature(feature);
    const icon = L.divIcon({
      className: `oof-country-label-marker${callout ? ` is-tiny-callout is-${state.status}` : ""}`,
      html: `<span>${state.status !== "insufficient" && flagUrl(iso) ? `<img class="oof-interest-flag" src="${flagUrl(iso)}" alt=""> ` : ""}${escapeHtml(shortCountryLabel(countryLabel(feature), iso))}</span>`,
      iconSize: callout ? [140, 32] : null,
      iconAnchor: callout ? [0, 16] : undefined
    });
    const marker = L.marker(center, { icon, interactive: Boolean(callout), keyboard: Boolean(callout), title: callout ? `Show ${countryLabel(feature)}` : undefined });
    if (callout) marker.on("click", () => selectCountry(catalog.get(iso), true));
    labelLayers.push({ minimumZoom, maximumZoom, layer: marker, priority: state.status === "insufficient" ? 1 : 0 });
  }

  function updateLabels() {
    if (!map) return;
    const zoom = map.getZoom();
    labelLayers.forEach(item => {
      const shouldShow = zoom >= item.minimumZoom && (!item.maximumZoom || zoom < item.maximumZoom);
      if (shouldShow && !map.hasLayer(item.layer)) item.layer.addTo(map);
      if (!shouldShow && map.hasLayer(item.layer)) item.layer.removeFrom(map);
    });
    const mapBounds = container.getBoundingClientRect();
    const occupied = [viewControls, document.querySelector(".oof-global-interest-map-title"), container.querySelector(".leaflet-control-attribution")]
      .filter(Boolean).map(element => element.getBoundingClientRect());
    labelLayers.slice().sort((a, b) => a.priority - b.priority).forEach(item => {
      if (!map.hasLayer(item.layer)) return;
      const element = item.layer.getElement();
      const label = element && element.querySelector("span");
      if (!label) return;
      element.style.visibility = "visible";
      const rect = label.getBoundingClientRect();
      const outside = rect.left < mapBounds.left || rect.right > mapBounds.right || rect.top < mapBounds.top || rect.bottom > mapBounds.bottom;
      const overlaps = outside || occupied.some(other => rect.left < other.right + 3 && rect.right + 3 > other.left && rect.top < other.bottom + 3 && rect.bottom + 3 > other.top);
      if (overlaps) element.style.visibility = "hidden";
      else occupied.push(rect);
    });
  }

  function buildCatalog(dataset, features) {
    const publicCountries = new Map(countriesForView(dataset).map(item => [String(item.iso || "").toUpperCase(), item]));
    const entries = new Map();
    (features || []).forEach(feature => {
      const iso = countryCode(feature);
      if (!iso || iso === "AQ") return;
      const state = publicCountries.get(iso) || { status: "insufficient" };
      feature.__oofInterest = state;
      entries.set(iso, { iso, name: shortCountryLabel(countryLabel(feature), iso), state, feature });
    });
    publicCountries.forEach((state, iso) => {
      if (!entries.has(iso)) entries.set(iso, { iso, name: labelForIso(iso), state, feature: null });
    });
    catalog = entries;
  }

  function sortedCatalog(includeInsufficient) {
    return [...catalog.values()].filter(entry => includeInsufficient || entry.state.status !== "insufficient").sort((a, b) => a.name.localeCompare(b.name, "en"));
  }

  function sortedPublicCatalog() {
    return sortedCatalog(false).sort((a, b) => {
      const statusDifference = (PUBLIC_STATUS_ORDER[a.state.status] ?? Number.MAX_SAFE_INTEGER) - (PUBLIC_STATUS_ORDER[b.state.status] ?? Number.MAX_SAFE_INTEGER);
      return statusDifference || a.name.localeCompare(b.name, "en");
    });
  }

  function populateCountrySelector() {
    select.replaceChildren(new Option("Select a country", ""));
    const fragment = document.createDocumentFragment();
    sortedCatalog(true).forEach(entry => fragment.appendChild(new Option(entry.name, entry.iso)));
    select.appendChild(fragment);
    select.onchange = () => selectCountry(catalog.get(select.value) || null, true);
  }

  function populateCountryList() {
    if (!countryList) return;
    const countries = sortedPublicCatalog();
    const fragment = document.createDocumentFragment();
    ["very-high", "high", "moderate", "emerging"].forEach(status => {
      const heading = document.createElement("li");
      heading.className = "oof-interest-group-heading";
      const marker = document.createElement("span");
      marker.className = `oof-global-interest-country-swatch is-${status}`;
      marker.setAttribute("aria-hidden", "true");
      heading.append(marker, document.createTextNode(STATUS_LABELS[status]));
      fragment.appendChild(heading);
      countries.filter(entry => entry.state.status === status).forEach(entry => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      const swatch = document.createElement("span");
      const name = document.createElement("span");
      button.type = "button";
      button.className = "oof-global-interest-country-option";
      button.dataset.countryIso = entry.iso;
      button.setAttribute("aria-pressed", "false");
      button.setAttribute("aria-label", `${entry.name}: ${STATUS_LABELS[entry.state.status] || STATUS_LABELS.insufficient}. Select country.`);
      swatch.className = `oof-global-interest-country-swatch is-${entry.state.status}`;
      swatch.setAttribute("aria-hidden", "true");
      name.className = "oof-global-interest-country-option-name";
      name.textContent = entry.name;
      button.append(swatch, makeFlag(entry.iso), name);
      button.addEventListener("click", () => selectCountry(entry, true));
      item.appendChild(button);
      fragment.appendChild(item);
      });
    });
    countryList.replaceChildren(fragment);
    countryList.setAttribute("aria-busy", "false");
    if (!countries.length) {
      const empty = document.createElement("li");
      empty.className = "oof-global-interest-country-list-empty";
      empty.textContent = viewDefinition() && viewDefinition().status !== "available"
        ? "Quality-Adjusted View Temporarily Unavailable. This view cannot currently be displayed. Please use the Global Interest Heat Map."
        : "No countries have a sufficient public signal in this data window.";
      countryList.appendChild(empty);
    }
  }

  function prepareDataset(dataset) { buildCatalog(dataset, []); populateCountrySelector(); populateCountryList(); applyFreshness(dataset); loadVerifiedPublication(dataset); }

  function showFallback(message) {
    container.classList.add("is-fallback");
    container.innerHTML = `<p>${escapeHtml(message)}</p>`;
    if (viewControls) viewControls.hidden = true;
    if (fallback) fallback.hidden = false;
  }

  function initializeMap(world, dataset) {
    if (typeof window.L !== "object") throw new Error("2D map library unavailable");
    const features = (world.features || []).filter(feature => { const iso = countryCode(feature); return iso && iso !== "AQ"; });
    buildCatalog(dataset, features);
    populateCountrySelector();
    populateCountryList();
    container.classList.remove("is-fallback");
    container.innerHTML = "";
    map = L.map(container, { attributionControl: true, zoomControl: false, minZoom: 0, maxZoom: 9, zoomSnap: 0.25, zoomDelta: 0.5, wheelPxPerZoomLevel: 90, maxBounds: [[-85, -190], [85, 190]], maxBoundsViscosity: 1, worldCopyJump: false, preferCanvas: true });
    map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
    map.attributionControl.addAttribution('<a href="https://www.naturalearthdata.com" target="_blank" rel="noopener">Natural Earth</a>');
    map.fitBounds(WORLD_BOUNDS, { padding: [8, 8], animate: false });
    L.geoJSON(features, {
      style: countryStyle,
      onEachFeature(feature, layer) {
        countryLayers.push({ feature, layer });
        layer.on({
          click: () => selectCountry(catalog.get(countryCode(feature)), false),
          mouseover: () => { if (!precisePointer) return; hoveredFeature = feature; refreshHighlights(); layer.bringToFront(); },
          mouseout: () => { if (!precisePointer) return; hoveredFeature = null; refreshHighlights(); }
        });
        const hasPublicSignal = stateForFeature(feature).status !== "insufficient";
        if (isTinyFeature(feature) && hasPublicSignal) {
          createLabel(feature, 1, 4, true);
          createLabel(feature, 4);
        } else if (hasPublicSignal) {
          // Publicly classified countries remain identifiable in the overview.
          createLabel(feature, 0);
        } else {
          createLabel(feature, minimumLabelZoom(feature));
        }
      }
    }).addTo(map);
    updateLabels();
    map.on("zoomend moveend", () => { updateLabels(); refreshHighlights(); });
    if ("ResizeObserver" in window) new ResizeObserver(() => { map.invalidateSize({ pan: false }); requestAnimationFrame(updateLabels); }).observe(container);
    else window.addEventListener("resize", () => map.invalidateSize({ pan: false }));
  }

  // Keep Leaflet's coordinate system intact when the print layout narrows.
  window.addEventListener("beforeprint", () => {
    if (!map) return;
    const { x, y } = map.getSize();
    container.style.setProperty("--map-print-width", x + "px");
    container.style.setProperty("--map-print-height", y + "px");
    container.style.setProperty("--map-print-scale", Math.min(1, 650 / x, 355 / y));
  });

  function rebuildMap() {
    selectedEntry = null;
    selectedFeature = null;
    hoveredFeature = null;
    if (map) map.remove();
    map = null;
    countryLayers = [];
    labelLayers = [];
    applyViewPresentation();
    if (activeDataset) { applyFreshness(activeDataset); loadVerifiedPublication(activeDataset); }
    if (activeWorld) initializeMap(activeWorld, activeDataset);
    else if (activeDataset) prepareDataset(activeDataset);
    showCountry(null);
  }

  if (viewControls) viewControls.addEventListener("click", event => {
    const button = event.target.closest("button[data-map-action]");
    if (!button || !map) return;
    if (button.dataset.mapAction === "zoom-in") map.zoomIn(0.5);
    if (button.dataset.mapAction === "zoom-out") map.zoomOut(0.5);
    if (button.dataset.mapAction === "reset") { selectedEntry = null; selectedFeature = null; hoveredFeature = null; selectCountry(null, false); map.fitBounds(WORLD_BOUNDS, { padding: [8, 8], animate: !reducedMotion }); }
  });

  if (dataModeControls) dataModeControls.addEventListener("click", event => {
    const button = event.target.closest("button[data-interest-view]");
    if (!button || button.dataset.interestView === interestView) return;
    interestView = button.dataset.interestView;
    rebuildMap();
  });

  if (periodControls) periodControls.addEventListener("click", event => {
    const button = event.target.closest("button[data-interest-period]");
    if (!button || !activeDataset || activeDataset.algorithmVersion !== "5.0" || button.dataset.interestPeriod === interestPeriod) return;
    interestPeriod = button.dataset.interestPeriod;
    periodControls.querySelectorAll("button[data-interest-period]").forEach(option => option.setAttribute("aria-pressed", String(option.dataset.interestPeriod === interestPeriod)));
    if (periodLimitation) periodLimitation.hidden = interestPeriod !== "allTime";
    rebuildMap();
  });

  fetch("data/oof-global-interest-heat-map.json", { cache: "no-store" })
    .then(response => { if (!response.ok) throw new Error("Public interest dataset unavailable"); return response.json(); })
    .then(dataset => {
      if (!dataset || dataset.schemaVersion !== "1.3" || !["3.2", "4.0", "5.0"].includes(dataset.algorithmVersion) || !Array.isArray(dataset.countries) || !dataset.trafficViews) throw new Error("Public Global Interest Heat Map dataset is invalid");
      if (dataset.algorithmVersion === "5.0" && (!dataset.trafficViews.raw || !dataset.trafficViews.raw.periods || !dataset.trafficViews.raw.periods.recent || !dataset.trafficViews.raw.periods.allTime)) throw new Error("Public observation periods are unavailable");
      activeDataset = dataset;
      if (periodControls) periodControls.hidden = dataset.algorithmVersion !== "5.0";
      if (["4.0", "5.0"].includes(dataset.algorithmVersion)) {
        Object.assign(COLORS, { "very-high": "#22bd79", high: "#418eeb", moderate: "#ed8739", emerging: "#e8ba39" });
        STATUS_LABELS["very-high"] = "Very High Interest";
        document.body.classList.add("oof-interest-v4");
        const legendItem = document.getElementById("global-interest-very-high");
        if (legendItem) legendItem.hidden = false;
      }
      applyViewPresentation();
      prepareDataset(dataset);
      return fetch("assets/data/ne_50m_admin_0_countries.geojson", { cache: "force-cache" })
        .then(response => { if (!response.ok) throw new Error("Country geometry unavailable"); return response.json(); })
        .then(world => { activeWorld = world; initializeMap(world, dataset); })
        .catch(error => { showFallback("The interactive map is temporarily unavailable. Available country classifications remain accessible below."); console.warn("OOF Global Interest Heat Map fallback:", error); });
    })
    .catch(error => { showFallback("The public map and its classification dataset could not be loaded."); console.error("OOF Global Interest Heat Map:", error); });
})();
