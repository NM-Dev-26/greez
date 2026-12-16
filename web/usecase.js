(() => {
  // Handle inquiry form with use_case tag
  const form = document.getElementById("notify-form");
  const emailInput = document.getElementById("email-input");
  const noteInput = document.getElementById("note-input");
  const statusEl = document.getElementById("form-status");

  if (form && emailInput && statusEl) {
    const useCase = form.dataset.useCase || "general";
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = emailInput.value.trim();
      const note = noteInput ? noteInput.value.trim() : "";

      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        statusEl.textContent = "Please enter a valid work email address.";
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
          body: JSON.stringify({ email, use_case: useCase, note }),
        });
        if (!res.ok) throw new Error("Failed");
        statusEl.textContent = `Saved — we will contact ${email} about this dataset.`;
        emailInput.value = "";
        if (noteInput) noteInput.value = "";
      } catch {
        statusEl.textContent = "Could not save right now. Please try again.";
        statusEl.classList.add("is-error");
      }
    });
  }

  // Hydrate live stats if present on the page
  async function hydrateStats() {
    const statEls = document.querySelectorAll("[data-live-stat]");
    if (!statEls.length) return;
    try {
      const [aRes, mRes] = await Promise.all([
        fetch("/data/assets.json"),
        fetch("/data/markets.json"),
      ]);
      const assets = await aRes.json();
      const markets = (await mRes.json()).markets || {};

      const map = {
        total_assets: String(assets.count || 0),
        total_mw: `${Number(assets.totalMw || 0).toLocaleString("en-US", { maximumFractionDigits: 0 })} MW`,
        de_count: String((assets.sources || []).find((s) => s.code === "DE")?.count || 0),
        fr_count: String((assets.sources || []).find((s) => s.code === "FR")?.count || 0),
        de_neg: `${markets.DE?.negHours12m ?? "—"} hrs`,
        fr_neg: `${markets.FR?.negHours12m ?? "—"} hrs`,
        be_neg: `${markets.BE?.negHours12m ?? "—"} hrs`,
        at_neg: `${markets.AT?.negHours12m ?? "—"} hrs`,
        de_base: markets.DE ? `€${markets.DE.baseload.toFixed(1)}/MWh` : "—",
        fr_base: markets.FR ? `€${markets.FR.baseload.toFixed(1)}/MWh` : "—",
        it_base: markets.IT ? `€${markets.IT.baseload.toFixed(1)}/MWh` : "—",
        nl_base: markets.NL ? `€${markets.NL.baseload.toFixed(1)}/MWh` : "—",
      };

      statEls.forEach((el) => {
        const key = el.dataset.liveStat;
        if (map[key] !== undefined) el.textContent = map[key];
      });
    } catch {
      // keep fallback text
    }
  }

  hydrateStats();
})();
