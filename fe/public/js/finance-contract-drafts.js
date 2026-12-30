// ==========================================
// Sales invoices: completing or refusing a draft made from Contracts (BIL-2a), reissuing a voided one (BIL-5)
// ==========================================
// An invoice carries `contract` only with the platform link on. The server locks its customer, currency and lines.
const FinanceContracts = (() => {
  let draft = null; // the invoice open in the review window
  let target = null; // what the refusal window refuses: { requestId, title }
  let voided = null; // the invoice the reissue window would replace
  let busy = false;

  const el = (id) => document.getElementById(id);
  const esc = (v) => FinanceUI.esc(v);
  const canWrite = () => typeof SessionInfo === "undefined" || SessionInfo.hasPermission("finance.invoice.write");
  const day = (value) => (value ? FinanceUI.formatDate(String(value).slice(0, 10)) : "");
  const money = (value, currency) => FinanceFormat.formatMoney(Number(value) || 0, currency);
  const isDraftNumber = (value) => /^draft-/i.test(value.trim());

  // --- the banner above the list -------------------------------------------------------------------------------------

  function clearBanner() {
    const banner = el("financeContractBanner");
    if (banner) banner.style.display = "none";
  }

  // The link to Contracts shows only to a person who has that app
  function showBanner(title, linkText) {
    const banner = el("financeContractBanner");
    if (!banner) return;
    const url = window.HomePage && HomePage.appUrl ? HomePage.appUrl("contracts") : null;
    const link = url ? `<a class="fv-link" href="${esc(url)}" rel="noopener">${esc(linkText)}</a>` : "";
    banner.innerHTML = `<span><strong>${esc(title)}</strong> ${link}</span>`;
    banner.style.display = "";
  }

  // --- the review window ---------------------------------------------------------------------------------------------

  async function review(invoiceId) {
    try {
      draft = await FinanceApi.getInvoice(invoiceId);
      await _loadInvoiceProducts();
    } catch (err) {
      showToast(err.message || "The draft could not be opened.", "error");
      return;
    }
    const ref = draft.contract;
    if (!ref || draft.status !== "draft") {
      loadFinanceInvoices(); // it changed since the list was drawn
      return;
    }
    const write = canWrite();
    el("contractDraftSubtitle").textContent = `${draft.customer_name || ""} · ${money(draft.total, draft.currency)}`;
    el("contractDraftFrom").textContent = [
      "From Contracts", ref.agreement_number, ref.client_name,
      ref.asked_by ? `asked by ${ref.asked_by}${ref.asked_at ? ` on ${day(ref.asked_at)}` : ""}` : "",
    ].filter(Boolean).join(" · ");
    el("contractDraftCancelled").style.display = ref.cancelled ? "" : "none";
    if (ref.cancelled) {
      el("contractDraftCancelledText").textContent =
        `Contracts cancelled this contract${ref.cancelled.by ? ` (${ref.cancelled.by}, ${day(ref.cancelled.at)})` : ""}: ${ref.cancelled.reason}`;
    }
    el("contractDraftCancelledRefuse").style.display = write ? "" : "none";
    el("contractDraftNumber").value = isDraftNumber(draft.invoice_number) ? "" : draft.invoice_number;
    el("contractDraftReplaces").textContent = isDraftNumber(draft.invoice_number) ? `Replaces ${draft.invoice_number}.` : "";
    el("contractDraftIssueDate").value = draft.issue_date || "";
    el("contractDraftDueDate").value = draft.due_date || "";
    el("contractDraftVat").value = draft.vat_rate || 0;
    el("contractDraftWht").value = draft.withholding_tax_rate || 0;
    el("contractDraftLink").value = draft.payment_link || "";
    el("contractDraftChannel").value = draft.revenue_channel || "";
    el("contractDraftNotes").value = draft.notes || "";
    await _fillAccounts();
    el("contractDraftLines").innerHTML = (draft.lines || []).map((ln) => `
      <tr>
        <td data-label="Product"><div class="fv-cell-main__text"><span class="fv-strong">${esc(ln.product_name || _productName(ln.product_id) || "No product")}</span><span class="fv-sub">${esc(ln.description)}</span></div></td>
        <td data-label="Total" class="cell-money fv-num">${esc(money(ln.line_total, draft.currency))}</td>
      </tr>`).join("");
    el("contractDraftError").style.display = "none";
    ["contractDraftRefuseBtn", "contractDraftSaveBtn", "contractDraftIssueBtn"].forEach((id) => {
      el(id).style.display = write ? "" : "none";
    });
    totals();
    openModal("contractDraftModal");
  }

  // The saved account stays chosen when the list did not load or no longer has it: a save must not clear it
  async function _fillAccounts() {
    const accounts = await FinanceApi.getAccounts({ is_active: true }).catch(() => []);
    const options = [new Option("— Any / Unspecified —", "")]
      .concat((accounts || []).map((a) => new Option(`${a.account_name} (${a.currency})`, String(a.id))));
    const saved = draft.expected_bank_account_id ? String(draft.expected_bank_account_id) : "";
    if (saved && !options.some((o) => o.value === saved)) {
      options.push(new Option(draft.expected_bank_account_name || `Account ${saved}`, saved));
    }
    el("contractDraftAccount").replaceChildren(...options);
    el("contractDraftAccount").value = saved;
  }

  function _productName(id) {
    const found = (_invoiceProducts || []).find((p) => p.id === id);
    return found ? found.name : "";
  }

  function totals() {
    if (!draft) return;
    const net = Number(draft.subtotal) || 0;
    const vat = Math.round(net * (parseFloat(el("contractDraftVat").value) || 0)) / 100;
    el("contractDraftTotals").textContent =
      `Subtotal ${money(net, draft.currency)} · VAT ${money(vat, draft.currency)} · Total ${money(net + vat, draft.currency)}`;
  }

  function fail(box, message) {
    el(box).textContent = message;
    el(box).style.display = "";
  }

  function setBusy(value) {
    busy = value;
    ["contractDraftRefuseBtn", "contractDraftSaveBtn", "contractDraftIssueBtn", "contractRefuseSubmitBtn", "contractReissueSubmitBtn"]
      .forEach((id) => { el(id).disabled = value; });
  }

  async function save(issue) {
    if (busy || !draft) return;
    el("contractDraftError").style.display = "none";
    const number = el("contractDraftNumber").value.trim();
    const issued = el("contractDraftIssueDate").value;
    const due = el("contractDraftDueDate").value;
    const link = el("contractDraftLink").value.trim();
    if (issue && (!number || isDraftNumber(number))) {
      return fail("contractDraftError", "Give the invoice its own number before you issue it.");
    }
    if (!issued || !due) return fail("contractDraftError", "Enter the issue date and the due date.");
    if (due < issued) return fail("contractDraftError", "Due date cannot precede issue date.");
    if (link && !/^https:\/\//i.test(link)) return fail("contractDraftError", "The payment link must start with https://");
    const payload = {
      issue_date: issued,
      due_date: due,
      vat_rate: parseFloat(el("contractDraftVat").value) || 0,
      withholding_tax_rate: parseFloat(el("contractDraftWht").value) || 0,
      payment_link: link || null,
      notes: el("contractDraftNotes").value.trim(),
    };
    // Sent only when changed: an account or channel saved earlier is not checked again for an unrelated edit
    const account = Number(el("contractDraftAccount").value) || null;
    if (account !== (draft.expected_bank_account_id || null)) payload.expected_bank_account_id = account;
    const channel = el("contractDraftChannel").value || null;
    if (channel !== (draft.revenue_channel || null)) payload.revenue_channel = channel;
    if (number) payload.invoice_number = number;
    setBusy(true);
    try {
      await FinanceApi.updateInvoice(draft.id, payload);
      if (issue) {
        const sent = await FinanceApi.sendInvoice(draft.id);
        closeModal("contractDraftModal");
        loadFinanceInvoices();
        showBanner(`${sent.invoice_number} issued and sent.`, "Contracts now shows “Sent”. Open it there");
        _toastVatObligationNotice(sent);
      } else {
        closeModal("contractDraftModal");
        showToast("Draft saved", "success");
        loadFinanceInvoices();
      }
    } catch (err) {
      fail("contractDraftError", err.message || "The draft was not saved.");
    } finally {
      setBusy(false);
    }
  }

  // --- refusing ------------------------------------------------------------------------------------------------------

  function openRefusal(requestId, title, cancelled) {
    target = { requestId };
    el("contractRefuseSubtitle").textContent = title;
    el("contractRefuseReason").value = cancelled ? `The contract was cancelled: ${cancelled.reason}`.slice(0, 2000) : "";
    el("contractRefuseError").style.display = "none";
    openModal("contractRefuseModal");
  }

  // From the review window
  function refuseOpen() {
    const ref = draft && draft.contract;
    if (!ref) return;
    openRefusal(ref.request_id, `${draft.invoice_number} · ${ref.agreement_number} · ${money(draft.total, draft.currency)}`, ref.cancelled);
  }

  async function refuse() {
    if (busy || !target) return;
    const reason = el("contractRefuseReason").value.trim();
    if (!reason) return fail("contractRefuseError", "Say what Contracts should change.");
    setBusy(true);
    try {
      await FinanceApi.refuseBillingRequest(target.requestId, reason);
      closeModal("contractRefuseModal");
      closeModal("contractDraftModal");
      loadFinanceInvoices();
      showBanner("Sent back to Contracts with your reason.", "See it in Contracts");
    } catch (err) {
      fail("contractRefuseError", err.message || "The request was not refused.");
    } finally {
      setBusy(false);
    }
  }

  // --- reissuing a voided invoice (BIL-5) ----------------------------------------------------------------------------

  async function openReissue(invoiceId) {
    try {
      voided = await FinanceApi.getInvoice(invoiceId);
    } catch (err) {
      showToast(err.message || "The invoice could not be opened.", "error");
      return;
    }
    const ref = voided.contract;
    if (!ref || !ref.reissuable || voided.status !== "void") {
      loadFinanceInvoices(); // it changed since the list was drawn
      return;
    }
    el("contractReissueSubtitle").textContent =
      [voided.invoice_number, voided.customer_name, ref.agreement_number].filter(Boolean).join(" · ");
    el("contractReissueCancelled").style.display = ref.cancelled ? "" : "none";
    el("contractReissueCancelled").textContent = ref.cancelled ? `Contracts cancelled this contract: ${ref.cancelled.reason}` : "";
    el("contractReissueLines").innerHTML = (voided.lines || []).map((ln) => `
      <tr>
        <td data-label="Line">${esc(ln.description)}</td>
        <td data-label="Amount before tax" class="cell-money fv-num">${esc(money(ln.line_total, voided.currency))}</td>
      </tr>`).join("");
    const by = ref.voided_by_name ? `, voided by ${ref.voided_by_name}` : "";
    el("contractReissueOld").textContent = `Old invoice: ${voided.invoice_number}${by}. It is kept.`;
    el("contractReissueError").style.display = "none";
    openModal("contractReissueModal");
  }

  async function reissue() {
    if (busy || !voided) return;
    el("contractReissueError").style.display = "none";
    setBusy(true);
    try {
      const made = await FinanceApi.reissueBillingRequest(voided.contract.request_id, voided.id);
      closeModal("contractReissueModal");
      loadFinanceInvoices();
      showBanner(`${made.invoice_number} made in place of ${made.previous_number}.`, "See it in Contracts");
    } catch (err) {
      fail("contractReissueError", err.message || "The new draft was not made.");
      loadFinanceInvoices(); // someone else may have made it
    } finally {
      setBusy(false);
    }
  }

  return { review, totals, save, refuse, refuseOpen, openRefusal, openReissue, reissue, clearBanner };
})();
window.FinanceContracts = FinanceContracts;
