/**
 * fe/public/js/statutory-proof.js
 * Shared proof-of-payment helpers for statutory remittances. Used by the Spend > Statutory page and by the
 * payroll statutory step, so both show and attach proof the same way. One proof file per remittance.
 */
const StatutoryProof = (() => {
  const esc = (v) => (typeof FinanceUI !== "undefined" ? FinanceUI.esc(v) : String(v == null ? "" : v));
  const toast = (msg, kind) => { if (typeof showToast === "function") showToast(msg, kind); };

  const payments = (obl) => (obl && Array.isArray(obl.payments) ? obl.payments : []);
  const latestPayment = (obl) => payments(obl).slice(-1)[0] || null;
  // A remittance still in force that has no proof yet
  const unproven = (obl) => payments(obl).filter((p) => !p.proof);
  const isMissing = (obl) => unproven(obl).length > 0;

  function canWrite() {
    return typeof SessionInfo !== "undefined" && SessionInfo.hasPermission ? SessionInfo.hasPermission("finance.statutory.write") : true;
  }

  // Table cell on the statutory page: "1 file" with view, "Missing" with attach, or a quiet dash before payment
  function cellHtml(obl) {
    const pays = payments(obl);
    if (!pays.length) return `<span class="fv-muted">${esc(obl.status === "remitted" ? "–" : "After payment")}</span>`;
    const parts = [];
    const proven = pays.filter((p) => p.proof);
    const missing = unproven(obl);
    if (proven.length) {
      const first = proven[0];
      parts.push(`<button type="button" class="fv-note fv-note--btn btn-proof-view" data-payment-id="${first.payment_id}" onclick="StatutoryProof.view(${first.payment_id})" title="${esc(first.proof.file_name)}"><i class="fa-solid fa-paperclip" aria-hidden="true"></i> ${proven.length === 1 ? "1 file" : proven.length + " files"}</button>`);
    }
    if (missing.length) {
      const target = missing[0];
      parts.push(canWrite()
        ? `<button type="button" class="fv-note fv-note--warn fv-note--btn btn-proof-attach" onclick="StatutoryProof.openAttach(${obl.id}, ${target.payment_id})" title="Attach the bank advice or portal receipt"><i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> Missing</button>`
        : `<span class="fv-note fv-note--warn"><i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> Missing</span>`);
    }
    return `<div class="fv-amount">${parts.join("")}</div>`;
  }

  async function view(paymentId) {
    const modal = document.getElementById("documentPreviewModal");
    const container = document.getElementById("docPreviewContainer");
    const title = document.getElementById("docPreviewTitle");
    const downloadBtn = document.getElementById("docPreviewDownloadBtn");
    try {
      const url = await FinanceApi.getStatutoryPaymentProofBlobUrl(paymentId);
      if (!modal || !container) { window.open(url, "_blank"); return; }
      if (title) title.textContent = "Proof of payment";
      if (downloadBtn) { downloadBtn.href = url; downloadBtn.download = `proof-of-payment-${paymentId}`; }
      container.innerHTML = `<iframe src="${url}" title="Proof of payment" style="width:100%; height:75vh; border:none;"></iframe>`;
      if (typeof openModal === "function") openModal(modal.id);
    } catch (err) {
      toast("Could not open the proof: " + (err.message || err), "error");
    }
  }

  // Upload for a payment that was just recorded. Never throws: the payment is already saved either way.
  async function attachAfterSettle(settledObligation, file) {
    if (!file) return { ok: true, skipped: true };
    const pay = latestPayment(settledObligation);
    if (!pay) return { ok: false, error: "no payment" };
    try {
      await FinanceApi.uploadStatutoryPaymentProof(pay.payment_id, file);
      return { ok: true };
    } catch (err) {
      return { ok: false, error: err.message || String(err) };
    }
  }

  // "Attach proof" dialog on the statutory page (remitted rows that are missing a file)
  function openAttach(obligationId, paymentId) {
    const idEl = document.getElementById("statProofPaymentId");
    const oblEl = document.getElementById("statProofObligationId");
    const fileEl = document.getElementById("statProofFile");
    const info = document.getElementById("statProofInfo");
    if (!idEl || !fileEl) return;
    idEl.value = paymentId;
    if (oblEl) oblEl.value = obligationId;
    fileEl.value = "";
    const err = document.getElementById("statProofError");
    if (err) err.textContent = "";
    if (info && typeof _statutoryObligations !== "undefined") {
      const obl = _statutoryObligations.find((o) => o.id === Number(obligationId));
      const pay = payments(obl).find((p) => p.payment_id === Number(paymentId));
      if (obl && pay) {
        const label = (typeof OBLIGATION_TYPE_LABELS !== "undefined" && OBLIGATION_TYPE_LABELS[obl.obligation_type]) || obl.obligation_type;
        info.textContent = `${label}, ${obl.period}. Paid ${FinanceUI.formatDate(pay.payment_date)}, ${FinanceFormat.formatMoney(pay.amount, obl.currency || "EGP")}.`;
      }
    }
    if (typeof openModal === "function") openModal("statutoryProofModal");
  }

  async function submitAttach() {
    const paymentId = Number((document.getElementById("statProofPaymentId") || {}).value);
    const fileEl = document.getElementById("statProofFile");
    const err = document.getElementById("statProofError");
    const btn = document.getElementById("statProofSaveBtn");
    const file = fileEl && fileEl.files && fileEl.files[0];
    if (!file) { if (err) err.textContent = "Choose a file first."; return; }
    if (btn) btn.disabled = true;
    try {
      await FinanceApi.uploadStatutoryPaymentProof(paymentId, file);
      toast("Proof attached", "success");
      if (typeof closeModal === "function") closeModal("statutoryProofModal");
      if (typeof loadFinanceStatutory === "function" && document.getElementById("financeStatutoryTableBody")) await loadFinanceStatutory();
    } catch (e) {
      if (err) err.textContent = e.message || "Could not attach the file. Try again.";
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  return { payments, latestPayment, unproven, isMissing, canWrite, cellHtml, view, attachAfterSettle, openAttach, submitAttach };
})();
window.StatutoryProof = StatutoryProof;
