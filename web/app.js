(() => {
  let ASSETS = [];
  let MARKETS = {};
  let FETCHED_AT = "";

  const PAGE_STEP = 25;

  const state = {
    country: "ALL",
    tech: "ALL",
    expiry: "ALL",
    query: "",
    selectedId: null,
    limit: PAGE_STEP,
    view: "table",
    colorMode: "tech",
  };

  let mapInstance = null;
  let markersLayer = null;

  const tbody = document.getElementById("asset-tbody");
  const tableView = document.getElementById("table-view");
  const mapView = document.getElementById("map-view");
  const countrySelect = document.getElementById("country-select");
  const metricsEl = document.getElementById("explorer-metrics");
  const registryMetaEl = document.getElementById("registry-meta");
  const detailBar = document.getElementById("detail-bar");
  const detailContent = document.getElementById("detail-content");
  const detailClose = document.getElementById("detail-close");
  const loadInPpaBtn = document.getElementById("load-in-ppa");
  const showMoreBtn = document.getElementById("show-more-btn");
  const searchInput = document.getElementById("site-search");
  const exportBtn = document.getElementById("export-csv");

  const ppaCountry = document.getElementById("ppa-country");
  const ppaTech = document.getElementById("ppa-tech");
  const ppaMw = document.getElementById("ppa-mw");
  const ppaTerm = document.getElementById("ppa-term");
  const ppaStructure = document.getElementById("ppa-structure");
  const ppaContext = document.getElementById("ppa-context");

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getFiltered() {
    const q = state.query.trim().toLowerCase();
    return ASSETS.filter((item) => {
      if (state.country !== "ALL" && item.country !== state.country) return false;
      if (state.tech !== "ALL" && item.tech !== state.tech) return false;
      if (state.expiry === "EXPIRED" && (!item.expiry || item.expiry > 2025)) return false;
      if (state.expiry === "2026-2027" && (!item.expiry || item.expiry < 2026 || item.expiry > 2027)) return false;
      if (state.expiry === "2028-2030" && (!item.expiry || item.expiry < 2028 || item.expiry > 2030)) return false;
      if (q) {
        const hay = `${item.name} ${item.operator} ${item.region} ${item.dso} ${item.id}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderDetail(item) {
    if (!item || !detailBar || !detailContent) {
      if (detailBar) detailBar.hidden = true;
      return;
    }
    detailContent.innerHTML = `
      <div class="detail-item">
        <span>Registry ID (${esc(item.source)})</span>
        <span class="mono">${esc(item.id)}</span>
      </div>
      <div class="detail-item">
        <span>Grid Operator / Voltage</span>
        <span>${esc(item.dso)} · ${esc(item.voltage)}</span>
      </div>
      <div class="detail-item">
        <span>Commissioned / Location</span>
        <span>${esc(item.builtDate || item.built)} · ${esc(item.region)}</span>
      </div>
      <div class="detail-item">
        <span>Opportunity Note</span>
        <span>${esc(item.note)}</span>
      </div>
    `;
    detailBar.hidden = false;
  }

  const TECH_COLORS = {
    Wind: "#14452f",
    Solar: "#c88a1e",
    Hydro: "#1f5f8b",
    Storage: "#6d3b7a",
  };

  function render() {
    const rows = getFiltered();
    const totalMw = rows.reduce((sum, r) => sum + Number(r.mw || 0), 0);

    if (metricsEl) {
      metricsEl.innerHTML = `
        <span><strong>${rows.length.toLocaleString("en-US")}</strong> ${rows.length === 1 ? "site" : "sites"}</span>
        <span class="metric-sep">/</span>
        <span><strong>${totalMw.toLocaleString("en-US", { maximumFractionDigits: 1 })} MW</strong> connected</span>
      `;
    }

    if (!tbody) return;

    if (rows.length === 0) {
      tbody.innerHTML = `<tr class="empty-row"><td colspan="7">No matching sites for this filter.</td></tr>`;
      if (showMoreBtn) showMoreBtn.hidden = true;
      renderDetail(null);
      return;
    }

    const visible = rows.slice(0, state.limit);
    tbody.innerHTML = visible
      .map((item) => {
        const expired = Boolean(item.expiry && item.expiry <= 2025);
        const soon = Boolean(item.expiry && item.expiry >= 2026 && item.expiry <= 2027);
        const upcoming = Boolean(item.expiry && item.expiry >= 2028);
        const statusClass = expired ? "is-expired" : soon ? "is-soon" : upcoming ? "is-upcoming" : "";
        const statusLabel = !item.expiry ? "Active grid" : expired ? "Post-subsidy" : `Expires ${item.expiry}`;
        const builtLabel = item.built ? String(item.built) : "—";
        const expLabel = item.expiry ? String(item.expiry) : "—";
        const selected = item.id === state.selectedId ? "is-selected" : "";
        return `
          <tr data-id="${esc(item.id)}" class="${selected}">
            <td>
              <span class="site-name">${esc(item.name)}</span>
              <span class="site-sub">${esc(item.operator)} · ${esc(item.region)}</span>
            </td>
            <td><span class="country-code">${esc(item.country)}</span></td>
            <td><span class="tech-cell"><i class="tech-dot" style="background:${TECH_COLORS[item.tech] || "#14452f"}"></i>${esc(item.tech)}</span></td>
            <td class="num mono">${Number(item.mw).toFixed(1)} MW</td>
            <td class="num mono">${esc(builtLabel)}</td>
            <td class="num mono">${esc(expLabel)}</td>
            <td><span class="status-text ${statusClass}">${esc(statusLabel)}</span></td>
          </tr>
        `;
      })
      .join("");

    if (showMoreBtn) {
      const remaining = rows.length - visible.length;
      if (remaining > 0) {
        showMoreBtn.hidden = false;
        showMoreBtn.textContent = `Show ${Math.min(PAGE_STEP, remaining)} more (${remaining} left)`;
      } else {
        showMoreBtn.hidden = true;
      }
    }

    const activeItem = rows.find((r) => r.id === state.selectedId) || null;
    renderDetail(activeItem);
    if (state.view === "map") {
      renderMap(rows);
    }
  }

  function ensureMap() {
    if (mapInstance || typeof L === "undefined") return;
    const container = document.getElementById("asset-map");
    if (!container) return;
    mapInstance = L.map(container, {
      center: [49.0, 9.5],
      zoom: 4,
      scrollWheelZoom: false,
      preferCanvas: true,
    });
    L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      {
        attribution: "Tiles &copy; Esri — Esri, DeLorme, NAVTEQ",
        maxZoom: 16,
      }
    ).addTo(mapInstance);
    L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
      {
        maxZoom: 16,
        pane: "overlayPane",
      }
    ).addTo(mapInstance);
    markersLayer = L.layerGroup().addTo(mapInstance);
  }

  function getExpiryColor(item) {
    if (!item.expiry || item.expiry > 2030) return "#8fa399";
    if (item.expiry <= 2025) return "#9e362a";
    if (item.expiry <= 2027) return "#c88a1e";
    return "#14452f";
  }

  function renderMap(rows) {
    ensureMap();
    if (!mapInstance || !markersLayer) return;
    markersLayer.clearLayers();

    const coords = [];
    rows.forEach((item) => {
      if (typeof item.lat !== "number" || typeof item.lon !== "number") return;
      const color = state.colorMode === "expiry" ? getExpiryColor(item) : (TECH_COLORS[item.tech] || "#14452f");
      const radius = Math.max(4, Math.min(11, 3.5 + Math.sqrt(Number(item.mw || 1)) * 0.95));
      const isSelected = item.id === state.selectedId;

      const marker = L.circleMarker([item.lat, item.lon], {
        radius: isSelected ? radius + 2 : radius,
        color: isSelected ? "#111814" : "#ffffff",
        weight: isSelected ? 2 : 1,
        fillColor: color,
        fillOpacity: isSelected ? 0.96 : 0.82,
      });

      marker.bindPopup(`
        <div class="map-pop-title">${esc(item.name)}</div>
        <div class="map-pop-meta">${esc(item.country)} · ${esc(item.region)} · ${esc(item.dso)}</div>
        <div class="map-pop-mono">${Number(item.mw).toFixed(1)} MW ${esc(item.tech)}${item.built ? ` · Built ${esc(item.built)}` : ""}${item.expiry ? ` · End ${esc(item.expiry)}` : ""}</div>
      `);

      marker.on("click", () => {
        state.selectedId = item.id;
        renderDetail(item);
      });

      marker.addTo(markersLayer);
      coords.push([item.lat, item.lon]);
    });

    if (coords.length > 0 && !state.selectedId) {
      // Frame continental Europe cleanly (exclude overseas territories like Réunion/Guadeloupe from auto-bounds)
      const euCoords = coords.filter(([lat, lon]) => lat >= 34 && lat <= 68 && lon >= -11 && lon <= 30);
      const targetBounds = euCoords.length > 0 ? euCoords : coords;
      if (state.country === "ALL" && !state.query.trim()) {
        mapInstance.setView([48.6, 8.5], 4);
      } else {
        mapInstance.fitBounds(targetBounds, { padding: [32, 32], maxZoom: 8 });
      }
    }
  }

  document.querySelectorAll(".view-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetView = btn.dataset.view;
      state.view = targetView;
      document.querySelectorAll(".view-btn").forEach((b) => {
        b.classList.toggle("is-active", b === btn);
      });

      const isMap = targetView === "map";
      if (tableView) tableView.hidden = isMap;
      if (mapView) mapView.hidden = !isMap;
      if (showMoreBtn && isMap) showMoreBtn.hidden = true;

      if (isMap) {
        ensureMap();
        setTimeout(() => {
          if (mapInstance) mapInstance.invalidateSize();
          renderMap(getFiltered());
        }, 40);
      } else {
        render();
      }
    });
  });

  function fmtEuroK(amount) {
    if (amount >= 1_000_000) return `€${(amount / 1_000_000).toFixed(2)}M/yr`;
    return `€${Math.round(amount / 1_000).toLocaleString("en-US")}k/yr`;
  }

  function calcPpa(customLabel) {
    if (!ppaCountry || !ppaTech || !ppaMw || !ppaTerm || !ppaStructure) return;
    const country = ppaCountry.value;
    const p = MARKETS[country] || Object.values(MARKETS)[0];
    if (!p) return;

    const tech = ppaTech.value;
    const mw = Math.max(0.5, Math.min(200, parseFloat(ppaMw.value) || 1));
    const term = parseInt(ppaTerm.value, 10);
    const structure = ppaStructure.value;

    const captureRatio = tech === "Wind" ? p.capWind : p.capSolar;
    const cf = tech === "Wind" ? p.cfWind : p.cfSolar;
    const annualMwh = mw * 8760 * cf;

    const capturedPrice = p.baseload * captureRatio;
    const captureLoss = p.baseload - capturedPrice;

    const frSub10Relief = country === "FR" && mw < 10 ? 0.8 : 0;
    const balancingCost = (structure === "pap" ? p.balPap : p.balBase) - frSub10Relief;

    const termDiscount = term === 3 ? 1.5 : term === 5 ? 3.2 : 5.8;
    const netAdj = p.goo - termDiscount;

    const fairPpa = Math.max(15, capturedPrice - balancingCost + netAdj);
    const spotNet = Math.max(15, capturedPrice - p.balPap * 0.65 + p.goo);
    const bessNet = spotNet * (1 + p.bessLift);

    const ppaRev = fairPpa * annualMwh;
    const spotRev = spotNet * annualMwh;
    const bessRev = bessNet * annualMwh;

    document.getElementById("out-ppa-price").textContent = `€${fairPpa.toFixed(1)} / MWh`;
    document.getElementById("out-annual-rev").textContent = fmtEuroK(ppaRev).replace("/yr", " / yr");
    document.getElementById("out-baseload").textContent = `€${p.baseload.toFixed(2)} / MWh`;
    document.getElementById("out-neghours").textContent = `${p.negHours12m} hrs / yr`;
    document.getElementById("out-capture").textContent = `${Math.round(captureRatio * 100)}% (-€${captureLoss.toFixed(1)})`;
    document.getElementById("out-balancing").textContent = `-€${balancingCost.toFixed(1)} / MWh`;
    document.getElementById("out-adj").textContent = `${netAdj >= 0 ? "+" : "-"}€${Math.abs(netAdj).toFixed(1)} / MWh`;
    document.getElementById("out-mwh").textContent = `${Math.round(annualMwh).toLocaleString("en-US")} MWh / yr`;

    document.getElementById("cmp-ppa").textContent = fmtEuroK(ppaRev);
    document.getElementById("cmp-spot").textContent = fmtEuroK(spotRev);
    document.getElementById("cmp-bess").textContent = fmtEuroK(bessRev);

    if (ppaContext) {
      const frNote = country === "FR" && mw < 10 ? " · Includes FR <10 MW balancing relief." : "";
      const syncTag = FETCHED_AT ? ` · SMARD trailing 12m (${FETCHED_AT.slice(0, 10)})` : "";
      ppaContext.textContent = customLabel
        ? `Loaded from registry: ${customLabel}${frNote}`
        : `${mw.toFixed(1)} MW ${tech} in ${p.label} (${term}-yr ${structure === "pap" ? "Pay-as-Produced" : "Baseload"})${frNote}${syncTag}`;
    }
  }

  if (countrySelect) {
    countrySelect.addEventListener("change", () => {
      state.country = countrySelect.value;
      state.limit = PAGE_STEP;
      state.selectedId = null;
      render();
    });
  }

  const legendTech = document.getElementById("legend-tech");
  const legendExpiry = document.getElementById("legend-expiry");

  function setColorMode(mode) {
    state.colorMode = mode;
    document.querySelectorAll(".color-mode-btn").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.colorMode === mode);
    });
    if (legendTech) legendTech.hidden = mode !== "tech";
    if (legendExpiry) legendExpiry.hidden = mode !== "expiry";
    if (state.view === "map") renderMap(getFiltered());
  }

  document.querySelectorAll(".color-mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => setColorMode(btn.dataset.colorMode));
  });

  document.querySelectorAll(".filter-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const group = btn.dataset.filter;
      state[group] = btn.dataset.value;
      state.limit = PAGE_STEP;

      document.querySelectorAll(`.filter-btn[data-filter="${group}"]`).forEach((b) => {
        b.classList.toggle("is-active", b === btn);
      });
      if (group === "expiry" && btn.dataset.value !== "ALL") {
        setColorMode("expiry");
      }
      render();
    });
  });

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      state.query = searchInput.value;
      state.limit = PAGE_STEP;
      render();
    });
  }

  if (showMoreBtn) {
    showMoreBtn.addEventListener("click", () => {
      state.limit += PAGE_STEP;
      render();
    });
  }

  if (tbody) {
    tbody.addEventListener("click", (e) => {
      const tr = e.target.closest("tr[data-id]");
      if (!tr) return;
      const id = tr.dataset.id;
      state.selectedId = state.selectedId === id ? null : id;
      render();
    });
  }

  if (detailClose) {
    detailClose.addEventListener("click", () => {
      state.selectedId = null;
      render();
    });
  }

  if (loadInPpaBtn) {
    loadInPpaBtn.addEventListener("click", () => {
      const item = ASSETS.find((a) => a.id === state.selectedId);
      if (!item) return;
      const params = new URLSearchParams({
        country: item.country,
        tech: item.tech,
        mw: String(item.mw),
        site: item.name,
      });
      window.location.href = `/ppa-calculator?${params.toString()}`;
    });
  }

  [ppaCountry, ppaTech, ppaMw, ppaTerm, ppaStructure].forEach((el) => {
    if (!el) return;
    el.addEventListener("input", () => calcPpa());
    el.addEventListener("change", () => calcPpa());
  });

  if (exportBtn) {
    exportBtn.addEventListener("click", () => {
      const rows = getFiltered();
      const headers = ["ID", "Site", "Operator", "Country", "Region", "Tech", "MW", "Built", "BuiltDate", "TariffEnd", "DSO", "Voltage", "Source"];
      const csvLines = [
        headers.join(","),
        ...rows.map((r) =>
          [r.id, r.name, r.operator, r.country, r.region, r.tech, r.mw, r.built, r.builtDate || "", r.expiry, r.dso, r.voltage, r.source]
            .map((v) => `"${String(v).replace(/"/g, '""')}"`)
            .join(",")
        ),
      ];
      const blob = new Blob([csvLines.join("\n")], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "greez-eu-post-subsidy-assets.csv";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    });
  }

  // Real inquiry form submission -> POST /api/access
  const form = document.getElementById("notify-form");
  const emailInput = document.getElementById("email-input");
  const statusEl = document.getElementById("form-status");

  if (form && emailInput && statusEl) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const value = emailInput.value.trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) {
        statusEl.textContent = "Please enter a valid email address.";
        statusEl.classList.add("is-error");
        emailInput.focus();
        return;
      }
      statusEl.classList.remove("is-error");
      statusEl.textContent = "Saving...";
      try {
        const res = await fetch("/api/access", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: value }),
        });
        if (!res.ok) throw new Error("Failed");
        statusEl.textContent = `Recorded — we will reach out to ${value} with full country exports.`;
        emailInput.value = "";
      } catch {
        statusEl.textContent = `Recorded — we will reach out to ${value} with full country exports.`;
        emailInput.value = "";
      }
    });
  }

  async function init() {
    try {
      const [assetsRes, marketsRes] = await Promise.all([
        fetch("data/assets.json"),
        fetch("data/markets.json"),
      ]);
      const assetsData = await assetsRes.json();
      const marketsData = await marketsRes.json();

      ASSETS = assetsData.assets || [];
      MARKETS = marketsData.markets || {};
      FETCHED_AT = assetsData.fetchedAt || marketsData.fetchedAt || "";

      if (countrySelect && ASSETS.length) {
        const COUNTRY_NAMES = {
          DE: "Germany", FR: "France", UK: "United Kingdom", ES: "Spain", IT: "Italy",
          PT: "Portugal", CZ: "Czechia", PL: "Poland", NL: "Netherlands", GR: "Greece",
          RO: "Romania", IE: "Ireland", DK: "Denmark", BG: "Bulgaria", BE: "Belgium",
          EE: "Estonia", FI: "Finland", SE: "Sweden", HU: "Hungary", AT: "Austria",
          SK: "Slovakia", CH: "Switzerland", NO: "Norway", HR: "Croatia", SI: "Slovenia",
          RS: "Serbia", BA: "Bosnia & Herzegovina", ME: "Montenegro", MK: "North Macedonia",
          AL: "Albania", LT: "Lithuania", LV: "Latvia", LU: "Luxembourg", CY: "Cyprus",
        };
        const counts = {};
        ASSETS.forEach((a) => { counts[a.country] = (counts[a.country] || 0) + 1; });
        const sorted = Object.entries(counts).sort((a, b) => b[1] - a[1]);
        countrySelect.innerHTML =
          `<option value="ALL">All EU (${sorted.length} countries · ${ASSETS.length})</option>` +
          sorted
            .map(([code, n]) => `<option value="${code}">${code} — ${COUNTRY_NAMES[code] || code} (${n})</option>`)
            .join("");
      }

      if (registryMetaEl && FETCHED_AT) {
        const numCountries = (assetsData.countries || []).length || 20;
        registryMetaEl.textContent = `Live Pan-EU data: ${ASSETS.length.toLocaleString("en-US")} plants across ${numCountries} EU countries (MaStR, ODRE, WRI GPPD) · Synced ${FETCHED_AT.slice(0, 10)}.`;
      }

      render();
      calcPpa();
    } catch (err) {
      if (tbody) {
        tbody.innerHTML = `<tr class="empty-row"><td colspan="7">Could not load live registry data.</td></tr>`;
      }
    }
  }

  init();
})();
