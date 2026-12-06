// Analytics hub (D-069, H5): the small chart and headline figure on each gallery card.
// Each preview reads the data its report already uses, so the card and the report cannot disagree.
// Money is never added across currencies, and amounts in different currencies cannot be ranked, so a card
// shows USD (the reports' default) when it moved in the last 12 months, else the first other currency that did. A preview that cannot load is left out; the card still opens its report.
(function () {
  "use strict";

  const TTL_MS = 5 * 60 * 1000;
  const cache = new Map();

  const pad = (n) => String(n).padStart(2, "0");
  const thisMonth = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`; };
  const shift = (month, by) => { const [y, m] = month.split("-").map(Number); const d = new Date(y, m - 1 + by, 1); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`; };

  // The 12 finished months, oldest first, and the 12 before them. The running month is left out: it is not like for like.
  function windows() {
    const last = shift(thisMonth(), -1);
    const now = Array.from({ length: 12 }, (_, i) => shift(last, i - 11));
    const before = now.map((m) => shift(m, -12));
    return { now, before, from: before[0], to: last };
  }

  // rows: { month, currency, value }. Returns one currency with its 12 monthly figures and the 12 before.
  function summarise(rows) {
    const w = windows();
    const byCur = new Map();
    rows.forEach((r) => {
      if (!r.currency || r.month < w.from || r.month > w.to) return;
      const cur = byCur.get(r.currency) || new Map();
      cur.set(r.month, (cur.get(r.month) || 0) + Math.round(Number(r.value || 0) * 100));
      byCur.set(r.currency, cur);
    });
    const total = (map, months) => months.reduce((s, m) => s + (map.get(m) || 0), 0);
    let best = null;
    [...byCur.keys()].sort((a, b) => (a === "USD" ? -1 : b === "USD" ? 1 : a.localeCompare(b))).forEach((c) => {
      const t = total(byCur.get(c), w.now);
      if (t > 0 && !best) best = { currency: c, cents: t, map: byCur.get(c) };
    });
    if (!best) return null;
    return {
      currency: best.currency,
      total: best.cents / 100,
      before: total(best.map, w.before) / 100,
      series: w.now.map((m) => (best.map.get(m) || 0) / 100),
    };
  }

  const figure = (s) => FinanceUI.moneyHtml(s.total, s.currency);
  const page = () => window.AnalyticsPage;
  const changeText = (s) => page().changeHtml(page().change(s.total, s.before));

  // One request per source, shared by the cards that need it.
  function once(key, fetcher) {
    const hit = cache.get(key);
    if (hit && Date.now() - hit.at < TTL_MS) return hit.promise;
    const promise = fetcher().catch((err) => { cache.delete(key); throw err; });
    cache.set(key, { at: Date.now(), promise });
    return promise;
  }
  const range = () => {
    const w = windows();
    const [y, m] = w.to.split("-").map(Number);
    return { date_from: `${w.from}-01`, date_to: `${w.to}-${pad(new Date(y, m, 0).getDate())}` };
  };
  const revenueRows = () => once("revenue", () => FinanceApi.getAnalyticsRevenue(range()).then((d) => (d.rows || []).filter((r) => r.counted).map((r) => ({ month: r.month, currency: r.currency, value: r.amount }))));
  const incomeRows = () => once("income", () => FinanceApi.getIncomeBySource({ ...range(), currency: "ALL", limit: 1 }).then((d) => (d.months || []).map((r) => ({ month: r.month, currency: r.currency, value: r.amount }))));
  const salesRows = () => once("sales", () => FinanceApi.getCommissionPerformance().then((d) => d.rows || []));

  const PREVIEWS = {
    income: async () => { const s = summarise(await incomeRows()); return s && { kind: "bars", series: s.series, figure: figure(s), caption: `${s.currency} in, last 12 months`, change: changeText(s) }; },
    revenue: async () => { const s = summarise(await revenueRows()); return s && { kind: "bars", series: s.series, figure: figure(s), caption: `${s.currency} received, last 12 months`, change: changeText(s) }; },
    compare: async () => { const s = summarise(await revenueRows()); return s && { kind: "line", series: s.series, figure: changeText(s), caption: `${s.currency} revenue, last 12 months vs the 12 before` }; },
    performance: async () => { const s = summarise((await salesRows()).map((r) => ({ month: r.month, currency: r.currency, value: r.base_amount }))); return s && { kind: "bars", series: s.series, figure: figure(s), caption: `${s.currency} collected, last 12 months`, change: changeText(s) }; },
    commissions: async () => { const s = summarise((await salesRows()).map((r) => ({ month: r.month, currency: r.currency, value: r.amount }))); return s && { kind: "bars", series: s.series, figure: figure(s), caption: `${s.currency} earned, last 12 months`, change: changeText(s) }; },
  };

  // Tiny chart. It has no axis because it is a shape, not a reading; the report has the numbers.
  function chart(kind, series) {
    const W = 120, H = 32, max = Math.max(...series, 0) || 1;
    if (kind === "line") {
      const lo = Math.min(...series), span = (max - lo) || 1;
      const pts = series.map((v, i) => `${((i / (series.length - 1)) * (W - 4) + 2).toFixed(1)},${(H - 3 - ((v - lo) / span) * (H - 6)).toFixed(1)}`).join(" ");
      return `<svg class="fv-hub-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg>`;
    }
    const gap = 3, w = (W - gap * (series.length - 1)) / series.length;
    const bars = series.map((v, i) => { const h = Math.max(v > 0 ? 2 : 0, (v / max) * (H - 2)); return `<rect x="${(i * (w + gap)).toFixed(1)}" y="${(H - h).toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="1.5" fill="currentColor"${i === series.length - 1 ? "" : ' fill-opacity="0.55"'}/>`; }).join("");
    return `<svg class="fv-hub-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${bars}</svg>`;
  }

  function paint(slot, p) {
    if (!p) { slot.innerHTML = ""; slot.classList.add("is-empty"); return; }
    slot.classList.remove("is-empty");
    slot.innerHTML = `<span class="fv-hub-preview__fig">${p.figure}${p.change ? `<span class="fv-hub-preview__chg">${p.change}</span>` : ""}</span>${chart(p.kind, p.series)}<span class="fv-hub-preview__cap">${FinanceUI.esc(p.caption)}</span>`;
  }

  // Fills every slot on the gallery. A slot whose card was redrawn meanwhile is skipped.
  function fill(root) {
    root.querySelectorAll("[data-preview]").forEach((slot) => {
      const run = PREVIEWS[slot.dataset.preview];
      if (!run) { slot.remove(); return; }
      run().then((p) => { if (slot.isConnected) paint(slot, p); })
        .catch((err) => { console.warn("Analytics preview unavailable:", slot.dataset.preview, err); if (slot.isConnected) paint(slot, null); });
    });
  }

  window.AnalyticsPreviews = { fill, summarise, windows, clear: () => cache.clear() };
})();
