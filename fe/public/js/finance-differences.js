// ==========================================
// Sales invoices: differences between Finance and Contracts, found by the daily check (BIL-6)
// ==========================================
// The tab shows only when the platform link is on (in mock mode: &contracts=1) and the person reads invoices.
// "Check now" and "Send again" need finance.invoice.write. A line cannot be dismissed.
const FinanceDifferences = (() => {
  const STATUS = {
    asked: "Asked", waiting: "Waiting", draft: "Draft", sent: "Sent", partially_paid: "Part paid", paid: "Paid",
    void: "Void", refused: "Refused", withdrawn: "Withdrawn", cancelled: "Cancelled",
  };
  let data = null;
  let asked = 0; // only the newest answer is drawn

  const el = (id) => document.getElementById(id);
  const esc = (v) => FinanceUI.esc(v);
  const can = (key) => typeof SessionInfo === "undefined" || SessionInfo.hasPermission(key);

  function isOn() {
    const query = window.location.search;
    const linked = query.includes("mock=")
      ? new URLSearchParams(query).get("contracts") === "1"
      : typeof SessionInfo !== "undefined" && SessionInfo.isPlatformLinked();
    return linked && can("finance.invoice.read");
  }

  // "today 06:00", "yesterday 06:00", "12 Dec 2026 06:00"
  function daysAgo(at) {
    const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    return Math.max(0, Math.round((midnight(new Date()) - midnight(at)) / 86400000));
  }

  function when(value) {
    const at = new Date(value);
    const days = daysAgo(at);
    const pad = (n) => String(n).padStart(2, "0");
    const local = `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}`;
    const day = days === 0 ? "today" : days === 1 ? "yesterday" : FinanceUI.formatDate(local);
    return `${day} ${pad(at.getHours())}:${pad(at.getMinutes())}`;
  }

  function since(value) {
    const days = daysAgo(new Date(value));
    return days === 0 ? "Today" : days === 1 ? "Yesterday" : `${days} days`;
  }

  function title(row) {
    if (row.kind === "missing_in_finance") return "A request did not arrive";
    if (row.kind === "unknown_to_contracts") return "Contracts does not know this request";
    if (row.kind === "cover_not_started") return "Cover did not start";
    if (row.kind === "message_parked") return "A message is stopped";
    if (row.what === "payment_not_shown") return "Payment is not shown";
    if (row.what === "closed_in_contracts") return "Contracts closed this request: refuse it here";
    if (row.what === "cancel_not_received") return "A cancellation did not arrive";
    return "The invoice differs";
  }

  // The number and the amount show only where they are what differs
  function side(row, mine, other, isContracts) {
    if (!mine.status) return "Nothing";
    if (isContracts && row.kind === "cover_not_started") return "Cover waiting";
    const money = mine.total ? FinanceFormat.formatMoney(Number(mine.total), mine.currency) : "";
    if (mine.status === "asked") return money ? `Asked for ${money}` : "Asked";
    const unpaid = isContracts && row.what === "payment_not_shown" && mine.status === "sent";
    const parts = [unpaid ? "Unpaid" : STATUS[mine.status] || mine.status];
    if (mine.number && other.number && mine.number !== other.number) parts.push(mine.number);
    if (money && other.total && (mine.total !== other.total || mine.currency !== other.currency)) parts.push(money);
    return parts.join(" · ");
  }

  async function load() {
    const tab = el("tabFinanceDifferences");
    if (!tab) return;
    if (!isOn()) {
      tab.style.display = "none";
      return;
    }
    tab.style.display = "";
    const mine = ++asked;
    try {
      const found = await FinanceApi.getBillingDifferences();
      if (mine === asked) render(found);
    } catch (err) {
      console.error("Failed to load billing differences:", err);
      showToast(describeLoadFailure("the differences with Contracts", err), "error");
    }
  }

  function render(found) {
    data = found;
    const rows = data.differences;
    const count = el("financeDifferencesCount");
    count.textContent = rows.length;
    count.style.display = rows.length ? "" : "none";

    const write = can("finance.invoice.write");
    const failed = data.last_check && !data.last_check.ok;
    const full = data.last_good_check ? `Last full check: ${when(data.last_good_check)}` : "Not checked yet";
    const agree = !rows.length && !failed && Boolean(data.last_good_check);

    el("financeDifferencesLast").textContent = failed
      ? `The last check failed. ${data.last_check.error || ""} ${full}.`
      : `${full}. Compares Contracts with Finance.`;
    el("financeDifferencesBar").classList.toggle("fv-callout--warn", Boolean(failed));
    el("financeDifferencesBar").style.display = agree ? "none" : "";
    el("financeDifferencesBarActions").style.display = write ? "" : "none";
    el("financeDifferencesNone").style.display = agree ? "" : "none";
    el("financeDifferencesNoneLast").textContent = agree ? full : "";
    el("financeDifferencesNoneActions").style.display = agree && write ? "" : "none";
    el("financeDifferencesCard").style.display = rows.length ? "" : "none";
    el("financeDifferencesNote").style.display = rows.length ? "" : "none";
    el("financeDifferencesTableBody").innerHTML = rows.map((row) => {
      const about = [row.agreement_number, row.client_name].filter(Boolean).join(" · ");
      const action = write && row.can_send
        ? `<button type="button" class="btn btn-outline btn-send-again" onclick="FinanceDifferences.send(${Number(row.id)}, this)" aria-label="Send again, ${esc(row.agreement_number)}">Send again</button>`
        : "";
      return `
      <tr data-difference-id="${Number(row.id)}">
        <td data-label="What is different"><div class="fv-cell-main__text"><span class="fv-strong">${esc(title(row))}</span><span class="fv-sub"><bdi>${esc(about)}</bdi></span></div></td>
        <td data-label="Contracts">${esc(side(row, row.contracts, row.finance, true))}</td>
        <td data-label="Finance">${esc(side(row, row.finance, row.contracts, false))}</td>
        <td data-label="Since">${esc(since(row.since))}</td>
        <td>${action}</td>
      </tr>`;
    }).join("");
  }

  async function check(button) {
    button.disabled = true;
    const mine = ++asked;
    try {
      const found = await FinanceApi.checkBillingNow();
      if (mine === asked) render(found);
    } catch (err) {
      showToast(err.message || "The check did not run.", "error");
    } finally {
      button.disabled = false;
    }
  }

  async function send(id, button) {
    button.disabled = true;
    try {
      await FinanceApi.sendBillingDifferenceAgain(id);
      button.textContent = "Sent";
      showToast("Sent again. The line stays until a check finds the two agree.", "success");
    } catch (err) {
      showToast(err.message || "It was not sent.", "error");
      button.disabled = false;
      load();
    }
  }

  return { load, check, send };
})();
window.FinanceDifferences = FinanceDifferences;
