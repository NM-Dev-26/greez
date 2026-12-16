(() => {
  const ASSETS = [
    {
      id: "SEE904812031",
      name: "Windpark Uckermark Nord",
      operator: "Bürgerwind Uckermark GmbH & Co. KG",
      country: "DE",
      region: "17291 Brandenburg",
      tech: "Wind",
      mw: 18.0,
      built: 2005,
      expiry: 2025,
      dso: "E.DIS Netz GmbH",
      voltage: "110 kV",
      source: "MaStR",
      note: "Ü20 post-EEG · Repowering / BESS candidate",
    },
    {
      id: "SEE912440892",
      name: "Solarpark Neustadt Süd",
      operator: "Südsolar Beteiligungs GmbH",
      country: "DE",
      region: "91413 Bavaria",
      tech: "Solar",
      mw: 6.4,
      built: 2006,
      expiry: 2026,
      dso: "N-ERGIE Netz GmbH",
      voltage: "20 kV",
      source: "MaStR",
      note: "EEG ends Dec 2026 · Co-located BESS fit",
    },
    {
      id: "ODRE-80-4412",
      name: "Parc Éolien de la Somme Est",
      operator: "SAS Éoliennes Picardie II",
      country: "FR",
      region: "80200 Hauts-de-France",
      tech: "Wind",
      mw: 14.0,
      built: 2011,
      expiry: 2026,
      dso: "Enedis",
      voltage: "20 kV HTA",
      source: "ODRE",
      note: "15-yr OA contract ends 2026 · Merchant / PPA",
    },
    {
      id: "ODRE-34-1908",
      name: "Centrale Solaire Hérault-Ouest",
      operator: "Soleil Occitanie SAS",
      country: "FR",
      region: "34500 Occitanie",
      tech: "Solar",
      mw: 8.2,
      built: 2010,
      expiry: 2030,
      dso: "Enedis",
      voltage: "20 kV HTA",
      source: "ODRE",
      note: "20-yr CRE tariff ends 2030 · High midday solar",
    },
    {
      id: "PRETOR-22041",
      name: "Parque Eólico Monegros II",
      operator: "Eólica Aragón Renovables S.L.",
      country: "ES",
      region: "22200 Aragón",
      tech: "Wind",
      mw: 24.0,
      built: 2006,
      expiry: 2026,
      dso: "e-distribución",
      voltage: "66 kV",
      source: "PRETOR",
      note: "20-yr regulatory life ends 2026 · Repowering",
    },
    {
      id: "PRETOR-13884",
      name: "Planta Fotovoltaica La Mancha",
      operator: "Sol Ibérica Generación S.L.",
      country: "ES",
      region: "13005 Castilla-La Mancha",
      tech: "Solar",
      mw: 9.8,
      built: 2008,
      expiry: 2028,
      dso: "i-DE Redes Eléctricas",
      voltage: "45 kV",
      source: "PRETOR",
      note: "Hybridization + BESS eligible",
    },
    {
      id: "GSE-AP-00941",
      name: "Parco Eolico Daunia Sud",
      operator: "Vento Puglia S.r.l.",
      country: "IT",
      region: "71121 Puglia",
      tech: "Wind",
      mw: 16.5,
      built: 2010,
      expiry: 2025,
      dso: "Terna / e-distribuzione",
      voltage: "150 kV",
      source: "GSE",
      note: "15-yr incentive expired · Merchant / MACSE BESS",
    },
    {
      id: "GSE-SI-04118",
      name: "Impianto Fotovoltaico Catania 4",
      operator: "Energia Solare Sicilia S.r.l.",
      country: "IT",
      region: "95100 Sicily",
      tech: "Solar",
      mw: 5.5,
      built: 2009,
      expiry: 2029,
      dso: "e-distribuzione",
      voltage: "20 kV",
      source: "GSE",
      note: "Conto Energia II ends 2029 · Storage retrofit",
    },
    {
      id: "SEE908219540",
      name: "Windfeld Husum West",
      operator: "Nordfriesland Windkraft KG",
      country: "DE",
      region: "25813 Schleswig-Holstein",
      tech: "Wind",
      mw: 12.6,
      built: 2007,
      expiry: 2027,
      dso: "SH Netz AG",
      voltage: "110 kV",
      source: "MaStR",
      note: "High curtailment zone · BESS co-location",
    },
    {
      id: "ODRE-11-7721",
      name: "Parc Éolien Corbières",
      operator: "Aude Vent Énergie SAS",
      country: "FR",
      region: "11200 Occitanie",
      tech: "Wind",
      mw: 11.2,
      built: 2012,
      expiry: 2027,
      dso: "Enedis",
      voltage: "20 kV HTA",
      source: "ODRE",
      note: "OA tariff ends 2027 · Post-subsidy PPA",
    },
    {
      id: "SEE915003214",
      name: "Gewerbedach Logistikpark Erfurt",
      operator: "Thüringen Solar Gewerbe GmbH",
      country: "DE",
      region: "99084 Thuringia",
      tech: "Solar",
      mw: 2.4,
      built: 2005,
      expiry: 2025,
      dso: "TEN Thüringer Energienetze",
      voltage: "20 kV",
      source: "MaStR",
      note: "Ü20 expired · On-site self-consumption + BESS",
    },
    {
      id: "PRETOR-09215",
      name: "Parque Eólico Páramo Norte",
      operator: "Castilla Viento S.L.",
      country: "ES",
      region: "09001 Castilla y León",
      tech: "Wind",
      mw: 20.0,
      built: 2008,
      expiry: 2028,
      dso: "i-DE Redes Eléctricas",
      voltage: "66 kV",
      source: "PRETOR",
      note: "Existing 66 kV hookup · Repowering target",
    },
  ];

  const state = {
    country: "ALL",
    tech: "ALL",
    expiry: "ALL",
    query: "",
    selectedId: null,
  };

  const tbody = document.getElementById("asset-tbody");
  const metricsEl = document.getElementById("explorer-metrics");
  const detailBar = document.getElementById("detail-bar");
  const detailContent = document.getElementById("detail-content");
  const detailClose = document.getElementById("detail-close");
  const loadInPpaBtn = document.getElementById("load-in-ppa");
  const searchInput = document.getElementById("site-search");
  const exportBtn = document.getElementById("export-csv");

  function getFiltered() {
    const q = state.query.trim().toLowerCase();
    return ASSETS.filter((item) => {
      if (state.country !== "ALL" && item.country !== state.country) return false;
      if (state.tech !== "ALL" && item.tech !== state.tech) return false;
      if (state.expiry === "EXPIRED" && item.expiry > 2025) return false;
      if (state.expiry === "2026-2027" && (item.expiry < 2026 || item.expiry > 2027)) return false;
      if (state.expiry === "2028-2030" && (item.expiry < 2028 || item.expiry > 2030)) return false;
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
        <span>Registry ID (${item.source})</span>
        <span class="mono">${item.id}</span>
      </div>
      <div class="detail-item">
        <span>Grid Operator / Voltage</span>
        <span>${item.dso} · ${item.voltage}</span>
      </div>
      <div class="detail-item">
        <span>Location</span>
        <span>${item.region}</span>
      </div>
      <div class="detail-item">
        <span>Opportunity Note</span>
        <span>${item.note}</span>
      </div>
    `;
    detailBar.hidden = false;
  }

  function render() {
    const rows = getFiltered();
    const totalMw = rows.reduce((sum, r) => sum + r.mw, 0);

    if (metricsEl) {
      metricsEl.innerHTML = `
        <span><strong>${rows.length}</strong> ${rows.length === 1 ? "site" : "sites"}</span>
        <span class="metric-sep">/</span>
        <span><strong>${totalMw.toFixed(1)} MW</strong> connected</span>
      `;
    }

    if (!tbody) return;

    if (rows.length === 0) {
      tbody.innerHTML = `<tr class="empty-row"><td colspan="7">No matching sites in this sample filter.</td></tr>`;
      renderDetail(null);
      return;
    }

    tbody.innerHTML = rows
      .map((item) => {
        const expired = item.expiry <= 2025;
        const statusLabel = expired ? "Post-subsidy" : `Expires ${item.expiry}`;
        const selected = item.id === state.selectedId ? "is-selected" : "";
        return `
          <tr data-id="${item.id}" class="${selected}">
            <td>
              <span class="site-name">${item.name}</span>
              <span class="site-sub">${item.operator} · ${item.region}</span>
            </td>
            <td><span class="country-code">${item.country}</span></td>
            <td>${item.tech}</td>
            <td class="num mono">${item.mw.toFixed(1)} MW</td>
            <td class="num mono">${item.built}</td>
            <td class="num mono">${item.expiry}</td>
            <td><span class="status-text ${expired ? "is-expired" : ""}">${statusLabel}</span></td>
          </tr>
        `;
      })
      .join("");

    const activeItem = rows.find((r) => r.id === state.selectedId) || null;
    renderDetail(activeItem);
  }

  document.querySelectorAll(".filter-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const group = btn.dataset.filter;
      const val = btn.dataset.value;
      state[group] = val;

      document.querySelectorAll(`.filter-btn[data-filter="${group}"]`).forEach((b) => {
        b.classList.toggle("is-active", b === btn);
      });
      render();
    });
  });

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      state.query = searchInput.value;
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

  if (exportBtn) {
    exportBtn.addEventListener("click", () => {
      const rows = getFiltered();
      const headers = ["ID", "Site", "Operator", "Country", "Region", "Tech", "MW", "Built", "TariffEnd", "DSO", "Voltage", "Source"];
      const csvLines = [
        headers.join(","),
        ...rows.map((r) =>
          [r.id, r.name, r.operator, r.country, r.region, r.tech, r.mw, r.built, r.expiry, r.dso, r.voltage, r.source]
            .map((v) => `"${String(v).replace(/"/g, '""')}"`)
            .join(",")
        ),
      ];
      const blob = new Blob([csvLines.join("\n")], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "greez-post-subsidy-sample.csv";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    });
  }

  // PPA & Post-Subsidy Fair-Value Calculator
  const MARKET_PARAMS = {
    DE: { label: "DE-LU", baseload: 82.0, capWind: 0.86, capSolar: 0.69, cfWind: 0.24, cfSolar: 0.115, balPap: 4.2, balBase: 7.5, goo: 1.2, bessLift: 0.14 },
    FR: { label: "FR", baseload: 68.0, capWind: 0.88, capSolar: 0.72, cfWind: 0.25, cfSolar: 0.135, balPap: 3.1, balBase: 6.2, goo: 1.1, bessLift: 0.11 },
    ES: { label: "ES", baseload: 61.0, capWind: 0.84, capSolar: 0.66, cfWind: 0.27, cfSolar: 0.195, balPap: 3.6, balBase: 6.8, goo: 1.0, bessLift: 0.16 },
    IT: { label: "IT", baseload: 104.0, capWind: 0.90, capSolar: 0.81, cfWind: 0.23, cfSolar: 0.165, balPap: 4.5, balBase: 7.9, goo: 1.3, bessLift: 0.13 },
    NL: { label: "NL", baseload: 80.0, capWind: 0.85, capSolar: 0.68, cfWind: 0.28, cfSolar: 0.11, balPap: 4.4, balBase: 7.6, goo: 1.4, bessLift: 0.15 },
  };

  const ppaCountry = document.getElementById("ppa-country");
  const ppaTech = document.getElementById("ppa-tech");
  const ppaMw = document.getElementById("ppa-mw");
  const ppaTerm = document.getElementById("ppa-term");
  const ppaStructure = document.getElementById("ppa-structure");
  const ppaContext = document.getElementById("ppa-context");

  function fmtEuroK(amount) {
    if (amount >= 1_000_000) return `€${(amount / 1_000_000).toFixed(2)}M/yr`;
    return `€${Math.round(amount / 1_000).toLocaleString("en-US")}k/yr`;
  }

  function calcPpa(customLabel) {
    if (!ppaCountry || !ppaTech || !ppaMw || !ppaTerm || !ppaStructure) return;
    const country = ppaCountry.value;
    const tech = ppaTech.value;
    const mw = Math.max(0.5, Math.min(100, parseFloat(ppaMw.value) || 1));
    const term = parseInt(ppaTerm.value, 10);
    const structure = ppaStructure.value;
    const p = MARKET_PARAMS[country] || MARKET_PARAMS.DE;

    const captureRatio = tech === "Wind" ? p.capWind : p.capSolar;
    const cf = tech === "Wind" ? p.cfWind : p.cfSolar;
    const annualMwh = mw * 8760 * cf;

    const capturedPrice = p.baseload * captureRatio;
    const captureLoss = p.baseload - capturedPrice;

    // France sub-10 MW assets are exempt from mandatory RTE balancing mechanism
    const frSub10Relief = country === "FR" && mw < 10 ? 0.8 : 0;
    const balancingCost = (structure === "pap" ? p.balPap : p.balBase) - frSub10Relief;

    // Longer terms carry a modest liquidity/discount factor
    const termDiscount = term === 3 ? 1.5 : term === 5 ? 3.2 : 5.8;
    const netAdj = p.goo - termDiscount;

    const fairPpa = Math.max(15, capturedPrice - balancingCost + netAdj);
    const spotNet = Math.max(15, capturedPrice - (p.balPap * 0.65) + p.goo);
    const bessNet = spotNet * (1 + p.bessLift);

    const ppaRev = fairPpa * annualMwh;
    const spotRev = spotNet * annualMwh;
    const bessRev = bessNet * annualMwh;

    document.getElementById("out-ppa-price").textContent = `€${fairPpa.toFixed(1)} / MWh`;
    document.getElementById("out-annual-rev").textContent = fmtEuroK(ppaRev).replace("/yr", " / yr");
    document.getElementById("out-baseload").textContent = `€${p.baseload.toFixed(1)} / MWh`;
    document.getElementById("out-capture").textContent = `${Math.round(captureRatio * 100)}% (-€${captureLoss.toFixed(1)})`;
    document.getElementById("out-balancing").textContent = `-€${balancingCost.toFixed(1)} / MWh`;
    document.getElementById("out-adj").textContent = `${netAdj >= 0 ? "+" : "-"}€${Math.abs(netAdj).toFixed(1)} / MWh`;
    document.getElementById("out-mwh").textContent = `${Math.round(annualMwh).toLocaleString("en-US")} MWh / yr`;

    document.getElementById("cmp-ppa").textContent = fmtEuroK(ppaRev);
    document.getElementById("cmp-spot").textContent = fmtEuroK(spotRev);
    document.getElementById("cmp-bess").textContent = fmtEuroK(bessRev);

    if (ppaContext) {
      const frNote = country === "FR" && mw < 10 ? " · Includes FR <10 MW balancing relief." : "";
      ppaContext.textContent = customLabel
        ? `Loaded from registry: ${customLabel}${frNote}`
        : `Active preset: ${mw.toFixed(1)} MW ${tech} in ${p.label} (${term}-yr ${structure === "pap" ? "Pay-as-Produced" : "Baseload"}).${frNote}`;
    }
  }

  [ppaCountry, ppaTech, ppaMw, ppaTerm, ppaStructure].forEach((el) => {
    if (!el) return;
    el.addEventListener("input", () => calcPpa());
    el.addEventListener("change", () => calcPpa());
  });

  if (loadInPpaBtn) {
    loadInPpaBtn.addEventListener("click", () => {
      const item = ASSETS.find((a) => a.id === state.selectedId);
      if (!item || !ppaCountry || !ppaTech || !ppaMw) return;
      ppaCountry.value = item.country;
      ppaTech.value = item.tech;
      ppaMw.value = item.mw;
      calcPpa(`${item.name} (${item.mw} MW ${item.tech}, ${item.country})`);
      document.getElementById("ppa")?.scrollIntoView({ behavior: "smooth" });
    });
  }

  // Early access form
  const form = document.getElementById("notify-form");
  const emailInput = document.getElementById("email-input");
  const statusEl = document.getElementById("form-status");

  if (form && emailInput && statusEl) {
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const value = emailInput.value.trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) {
        statusEl.textContent = "Please enter a valid email address.";
        statusEl.classList.add("is-error");
        emailInput.focus();
        return;
      }
      statusEl.classList.remove("is-error");
      statusEl.textContent = `Recorded — we will reach out to ${value} with full country exports.`;
      emailInput.value = "";
    });
  }

  render();
  calcPpa();
})();
