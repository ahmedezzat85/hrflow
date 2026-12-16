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

  const page = () => window.AnalyticsPage;
  const changeText = (now, before) => page().changeHtml(page().change(now, before));
  // Whole amounts lose the ".00"; anything with cents keeps it.
  const whole = (value, currency) => FinanceUI.moneyHtml(value, currency).replace(/\.00(?!\d)/, "");

  // One request per source, shared by the cards that need it.
  function once(key, fetcher) {
    const hit = cache.get(key);
    if (hit && Date.now() - hit.at < TTL_MS) return hit.promise;
    const promise = fetcher().catch((err) => { cache.delete(key); throw err; });
    cache.set(key, { at: Date.now(), promise });
    return promise;
  }
  // From two years back to the end of this month: enough for the 12-month shapes and the pinned headline figures.
  const range = () => {
    const [y, m] = thisMonth().split("-").map(Number);
    return { date_from: `${y - 2}-01-01`, date_to: `${thisMonth()}-${pad(new Date(y, m, 0).getDate())}` };
  };
  const revenueRows = () => once("revenue", () => FinanceApi.getAnalyticsRevenue(range()).then((d) => (d.rows || []).filter((r) => r.counted).map((r) => ({ month: r.month, currency: r.currency, value: r.amount }))));
  const incomeRows = () => once("income", () => FinanceApi.getIncomeBySource({ ...range(), currency: "ALL", limit: 1 }).then((d) => (d.months || []).map((r) => ({ month: r.month, currency: r.currency, value: r.amount }))));
  const salesRows = () => once("sales", () => FinanceApi.getCommissionPerformance().then((d) => d.rows || []));
  const collected = () => salesRows().then((rows) => rows.map((r) => ({ month: r.month, currency: r.currency, value: r.base_amount })));
  const earned = () => salesRows().then((rows) => rows.map((r) => ({ month: r.month, currency: r.currency, value: r.amount })));

  const SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  // The latest finished quarter, the one before it, the latest finished month, and this year to date.
  function periods() {
    const last = shift(thisMonth(), -1);
    const [y, m] = last.split("-").map(Number);
    const q = Math.floor(m / 3); // quarters finished in that year
    const end = q ? `${y}-${pad(q * 3)}` : `${y - 1}-12`;
    const months = [shift(end, -2), shift(end, -1), end];
    const now = thisMonth();
    const ytd = Array.from({ length: Number(now.slice(5)) }, (_, i) => `${now.slice(0, 4)}-${pad(i + 1)}`);
    const qn = Number(end.slice(5)) / 3;
    return { quarter: months, before: months.map((x) => shift(x, -3)), name: `Q${qn}`, prevName: `Q${qn === 1 ? 4 : qn - 1}`, month: last, monthName: SHORT[m - 1], prevMonthName: SHORT[(m + 10) % 12], ytd, lastYtd: ytd.map((x) => shift(x, -12)) };
  }

  // One currency (USD when it moved), the figure for `months`, for `before`, and the nine months up to them.
  function headlineSums(rows, months, before) {
    const inScope = new Set(months.concat(before));
    const currency = [...new Set(rows.filter((r) => inScope.has(r.month) && Number(r.value)).map((r) => r.currency))].sort((a, b) => (a === "USD" ? -1 : b === "USD" ? 1 : a.localeCompare(b)))[0];
    if (!currency) return null;
    const mine = rows.filter((r) => r.currency === currency);
    const total = (list) => mine.filter((r) => list.includes(r.month)).reduce((s, r) => s + Math.round(Number(r.value || 0) * 100), 0) / 100;
    const end = months[months.length - 1];
    return { currency, total: total(months), before: total(before), series: Array.from({ length: 9 }, (_, i) => total([shift(end, i - 8)])) };
  }
  const figure = async (rows, months, before, make) => { const s = headlineSums(await rows(), months, before); return s && { series: s.series, ...make(s) }; };

  const HEADLINES = {
    income: () => { const p = periods(); return figure(incomeRows, p.quarter, p.before, (s) => ({ title: `Egypt income, ${p.name}`, value: whole(s.total, s.currency), foot: `${changeText(s.total, s.before)} vs ${p.prevName}` })); },
    revenue: () => { const p = periods(); return figure(revenueRows, p.ytd, p.lastYtd, (s) => ({ title: "Revenue, year to date", value: whole(s.total, s.currency), foot: `${changeText(s.total, s.before)} vs last year` })); },
    compare: () => { const p = periods(); return figure(revenueRows, p.ytd, p.lastYtd, (s) => ({ title: "Revenue vs last year", value: changeText(s.total, s.before), foot: `${FinanceUI.esc(s.currency)}, year to date` })); },
    performance: () => { const p = periods(); return figure(collected, p.quarter, p.before, (s) => ({ title: `Sales collected, ${p.name}`, value: whole(s.total, s.currency), foot: `${changeText(s.total, s.before)} vs ${p.prevName}` })); },
    commissions: () => { const p = periods(); return figure(earned, [p.month], [shift(p.month, -1)], (s) => ({ title: `Commissions, ${p.monthName}`, value: whole(s.total, s.currency), foot: `${changeText(s.total, s.before)} vs ${p.prevMonthName}` })); },
  };

  const shape = async (source, kind) => { const s = summarise(await source()); return s && { kind, series: s.series }; };
  const PREVIEWS = {
    income: () => shape(incomeRows, "bars"),
    revenue: () => shape(revenueRows, "line"),
    compare: () => shape(revenueRows, "bars"),
    performance: () => shape(collected, "line"),
    commissions: () => shape(earned, "bars"),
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

  function paintHeadline(slot, p) {
    if (!p) return; // the card keeps its report name and still opens it
    slot.innerHTML = `<span class="fv-hub-stat__title">${FinanceUI.esc(p.title)}</span><span class="fv-hub-stat__value">${p.value}</span><span class="fv-hub-stat__foot"><span>${p.foot}</span>${chart("line", p.series)}</span>`;
  }
  const paintShape = (slot, p) => { slot.innerHTML = p ? chart(p.kind, p.series) : ""; };

  // Fills every slot on the gallery. A slot whose card was redrawn meanwhile is skipped.
  function fill(root) {
    const run = (slot, source, paint) => {
      if (!source) return;
      source().then((p) => { if (slot.isConnected) paint(slot, p); })
        .catch((err) => { console.warn("Analytics preview unavailable:", err); });
    };
    root.querySelectorAll("[data-preview]").forEach((slot) => run(slot, PREVIEWS[slot.dataset.preview], paintShape));
    root.querySelectorAll("[data-headline]").forEach((slot) => run(slot, HEADLINES[slot.dataset.headline], paintHeadline));
  }

  window.AnalyticsPreviews = { fill, summarise, windows, clear: () => cache.clear() };
})();
