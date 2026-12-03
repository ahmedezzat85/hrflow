/**
 * fe/public/js/finance-analytics-compare.js
 * Analytics page, Compare tab (D-068): a table of periods by product, company or customer, and the change
 * between any two of its columns. Shares the figures and filters of finance-analytics-page.js.
 */
window.AnalyticsCompare = (() => {
  const state = { grain: "quarter", rows: "product", picked: [], equal: true, scrollTo: true };
  const $ = (id) => document.getElementById(id);
  const page = () => window.AnalyticsPage;

  // Oldest first, from the first period that has any revenue (never fewer than two columns).
  function columns() {
    const p = page();
    const list = p.periodsFor(state.grain).reverse();
    const first = p.state.rows.filter((r) => r.counted).map((r) => r.month).sort()[0];
    const at = first ? list.findIndex((c) => c.months[c.months.length - 1] >= first) : list.length - 2;
    return list.slice(Math.max(0, Math.min(at, list.length - 2)));
  }

  // The latest finished column against the same one a year earlier.
  function defaultPicks(cols) {
    const to = [...cols].reverse().find((c) => !page().isRunning(c)) || cols[cols.length - 1];
    const from = cols.find((c) => c.year === to.year - 1 && c.index === to.index) || cols[cols.indexOf(to) - 1] || cols[1] || to;
    return [from.key, to.key];
  }

  // A US figure for a year with no US receipts is unknown, not zero.
  function unknown(company, column) {
    const p = page();
    return (company === "overseas" || p.state.company === "overseas") && p.usMissing(column);
  }

  function tableRows(all, cols) {
    const p = page();
    const rows = p.ofCompany(all);
    if (state.rows === "company") {
      return Object.entries(p.COMPANIES)
        .filter(([book]) => p.state.company === "all" || p.state.company === book)
        .map(([book, name]) => ({ name, book, rows: rows.filter((r) => r.book_code === book) }));
    }
    const key = state.rows === "customer" ? "customer_name" : "product_name";
    const last = cols[cols.length - 1];
    return [...p.groupBy(rows, key)]
      .map(([name, list]) => ({ name, book: null, rows: list }))
      .sort((a, b) => p.total(p.inPeriod(b.rows, last)) - p.total(p.inPeriod(a.rows, last)) || p.total(b.rows) - p.total(a.rows) || String(a.name).localeCompare(String(b.name)));
  }

  function renderTable(cols, lines, all, from, to) {
    const p = page();
    const values = lines.map((line) => cols.map((c) => (unknown(line.book, c) ? null : p.total(p.inPeriod(line.rows, c)))));
    const max = Math.max(0, ...values.flat().filter((v) => v !== null));
    const heading = state.rows === "company" ? "Company" : state.rows === "customer" ? "Customer" : "Product";
    $("compareHead").innerHTML = `<tr><th scope="col">${p.esc(heading)}</th>${cols.map((c) => {
      const mark = c === from ? " is-from" : c === to ? " is-to" : "";
      return `<th scope="col" class="fv-num"><button type="button" class="fv-an-colbtn${mark}" data-column="${p.esc(c.key)}" aria-pressed="${Boolean(mark)}">${p.esc(c.label)}${p.isRunning(c) ? " *" : ""}</button></th>`;
    }).join("")}</tr>`;
    const cell = (v) => {
      if (v === null) return '<td class="fv-num"><span class="fv-sub">Not recorded</span></td>';
      const heat = max > 0 ? Math.max(0, (v / max) * 30).toFixed(0) : 0;
      return `<td class="fv-num fv-an-heat" style="--fv-an-heat:${heat}%">${p.money(v)}</td>`;
    };
    $("compareBody").innerHTML = lines.length
      ? lines.map((line, i) => `<tr data-row="${p.esc(line.name)}"><td>${p.esc(line.name)}</td>${values[i].map(cell).join("")}</tr>`).join("")
      : `<tr><td colspan="${cols.length + 1}" class="fv-an-empty">No revenue recorded.</td></tr>`;
    const scoped = p.ofCompany(all);
    $("compareFoot").innerHTML = `<tr class="fv-total-row"><td><strong>Total</strong></td>${cols.map((c) => `<td class="fv-num" data-total="${p.esc(c.key)}">${unknown(null, c) ? '<span class="fv-sub">Not recorded</span>' : `<strong>${p.money(p.total(p.inPeriod(scoped, c)))}</strong>`}</td>`).join("")}</tr>`;
  }

  // "Jan–Apr 2025", the months of a period that are being compared.
  function monthsLabel(months) {
    const p = page();
    const name = (m) => p.MONTHS[Number(m.slice(5)) - 1];
    const first = months[0];
    const last = months[months.length - 1];
    return `${first === last ? name(first) : `${name(first)}–${name(last)}`} ${first.slice(0, 4)}`;
  }

  // With "equal months only", an unfinished period limits both to the month positions finished in both.
  function comparedMonths(from, to) {
    const p = page();
    const running = [from, to].filter(p.isRunning);
    if (!running.length || !state.equal) return { from, to, running, limited: false };
    const now = p.thisMonth();
    const at = from.months.map((_, i) => i).filter((i) => from.months[i] < now && to.months[i] < now);
    return { from: { ...from, months: at.map((i) => from.months[i]) }, to: { ...to, months: at.map((i) => to.months[i]) }, running, limited: true };
  }

  function renderPanel(lines, all, from, to) {
    const p = page();
    const panel = $("comparePanel");
    const titleHtml = `<h2 class="fv-an-title" id="compareTitle">${p.esc(from.label)} &rarr; ${p.esc(to.label)}</h2>`;
    const compared = comparedMonths(from, to);
    const unfinished = compared.running.map((c) => c.label).join(" and ");
    if (!compared.from.months.length) {
      panel.innerHTML = `${titleHtml}<div class="fv-sub" id="compareBasis">${p.esc(unfinished)} has no finished month to compare. Turn off "Equal months only" to see it so far.</div>`;
      return;
    }
    const basis = compared.limited
      ? `Comparing ${monthsLabel(compared.from.months)} with ${monthsLabel(compared.to.months)} only, because ${unfinished} is not finished.`
      : compared.running.length ? `${unfinished} is not finished, so it counts fewer months.` : "";

    const scoped = p.ofCompany(all);
    const before = p.total(p.inPeriod(scoped, compared.from));
    const now = p.total(p.inPeriod(scoped, compared.to));
    const signed = (v) => `${v > 0 ? "+" : ""}${p.money(v)}`;
    const missing = [from, to].filter((c) => unknown(null, c));
    const summaryHtml = missing.length
      ? `<span id="compareChange" class="fv-sub">No US revenue recorded for ${p.esc(missing.map((c) => c.year).join(" and "))}</span>`
      : `<span class="fv-sub">${p.money(before)} to ${p.money(now)}</span><span id="compareChange"><strong>${signed(Math.round((now - before) * 100) / 100)}</strong> ${p.changeHtml(p.change(now, before))}</span>`;

    const moves = lines.map((line) => {
      if (unknown(line.book, from) || unknown(line.book, to)) return { name: line.name, diff: null };
      return { name: line.name, diff: Math.round((p.total(p.inPeriod(line.rows, compared.to)) - p.total(p.inPeriod(line.rows, compared.from))) * 100) / 100 };
    }).filter((m) => m.diff !== 0).sort((a, b) => (b.diff ?? -Infinity) - (a.diff ?? -Infinity));
    const max = Math.max(0, ...moves.map((m) => Math.abs(m.diff || 0)));
    const movers = moves.map((m) => `
      <div class="fv-an-mover" data-mover="${p.esc(m.name)}">
        <span class="fv-an-mover__name">${p.esc(m.name)}</span>
        <span class="fv-an-mover__track" aria-hidden="true">${m.diff === null ? "" : `<span class="fv-an-mover__bar fv-an-mover__bar--${m.diff > 0 ? "up" : "down"}" style="width:${((Math.abs(m.diff) / max) * 48).toFixed(2)}%"></span>`}</span>
        <span class="fv-an-mover__diff">${m.diff === null ? '<span class="fv-sub">Not recorded</span>' : signed(m.diff)}</span>
      </div>`).join("");

    panel.innerHTML = `<div class="fv-an-totals">${titleHtml}${summaryHtml}</div>
      ${basis ? `<div class="fv-sub" id="compareBasis">${p.esc(basis)}</div>` : ""}
      ${movers || '<div class="fv-sub">Nothing moved between these periods.</div>'}`;
  }

  function render() {
    const p = page();
    const cols = columns();
    const keys = cols.map((c) => c.key);
    if (state.picked.length !== 2 || !state.picked.every((k) => keys.includes(k))) state.picked = defaultPicks(cols);
    // Always read the pair from the earlier column to the later one
    const [a, b] = state.picked.map((k) => keys.indexOf(k)).sort((x, y) => x - y);
    const from = cols[a];
    const to = cols[b];
    const all = p.filtered();
    const lines = tableRows(all, cols);
    renderTable(cols, lines, all, from, to);
    renderPanel(lines, all, from, to);
    p.showNotes([
      p.missingUsNote([from, to]),
      p.reviewNote([...new Set([...from.months, ...to.months])], `${from.label} and ${to.label}`),
      cols.some(p.isRunning) ? "* Not finished yet." : "",
    ]);
    // Open on the latest columns
    if (state.scrollTo) {
      $("compareScroll").scrollLeft = $("compareScroll").scrollWidth;
      state.scrollTo = false;
    }
  }

  function wire(segmented) {
    segmented("compareGrain", "grain", (v) => { state.grain = v; state.picked = []; state.scrollTo = true; render(); }, "active");
    segmented("compareRows", "rows", (v) => { state.rows = v; render(); }, "active");
    $("compareEqual").addEventListener("click", () => {
      state.equal = !state.equal;
      $("compareEqual").classList.toggle("active", state.equal);
      $("compareEqual").setAttribute("aria-pressed", String(state.equal));
      render();
    });
    // The two latest clicks are the pair
    $("compareHead").addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-column]");
      if (!btn || state.picked.includes(btn.dataset.column)) return;
      state.picked = [state.picked[1], btn.dataset.column];
      render();
      $("compareHead").querySelector(`[data-column="${CSS.escape(btn.dataset.column)}"]`)?.focus();
    });
  }

  return { render, wire };
})();
