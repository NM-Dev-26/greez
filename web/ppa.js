(() => {
  let MARKETS = {};
  let FETCHED_AT = "";

  const ppaCountry = document.getElementById("ppa-country");
  const ppaTech = document.getElementById("ppa-tech");
  const ppaMw = document.getElementById("ppa-mw");
  const ppaTerm = document.getElementById("ppa-term");
  const ppaStructure = document.getElementById("ppa-structure");
  const ppaContext = document.getElementById("ppa-context");

  let loadedSiteLabel = "";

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

  [ppaCountry, ppaTech, ppaMw, ppaTerm, ppaStructure].forEach((el) => {
    if (!el) return;
    el.addEventListener("input", () => calcPpa());
    el.addEventListener("change", () => calcPpa());
  });

  async function init() {
    try {
      const res = await fetch("/data/markets.json");
      const data = await res.json();
      MARKETS = data.markets || {};
      FETCHED_AT = data.fetchedAt || "";

      const params = new URLSearchParams(window.location.search);
      const qCountry = params.get("country");
      const qTech = params.get("tech");
      const qMw = params.get("mw");
      const qSite = params.get("site");

      if (qCountry && MARKETS[qCountry] && ppaCountry) ppaCountry.value = qCountry;
      if ((qTech === "Wind" || qTech === "Solar") && ppaTech) ppaTech.value = qTech;
      if (qMw && !Number.isNaN(parseFloat(qMw)) && ppaMw) ppaMw.value = parseFloat(qMw);
      if (qSite) loadedSiteLabel = `${qSite} (${qMw || ""} MW ${qTech || ""}, ${qCountry || ""})`;

      calcPpa(loadedSiteLabel || undefined);
    } catch {
      // keep placeholder
    }
  }

  init();
})();
