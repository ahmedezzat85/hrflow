// ==========================================
// Sales invoices: completing or refusing a draft made from Contracts (BIL-2a), reissuing a voided one (BIL-5),
// linking an invoice Finance has to an imported contract (BIL-3d)
// ==========================================
// An invoice carries `contract` only with the platform link on. The server locks its customer, currency and lines.
const FinanceContracts = (() => {
  let draft = null; // the invoice open in the review window
  let target = null; // what the refusal window refuses: { requestId, title }
  let voided = null; // the invoice the reissue window would replace
  let links = []; // requests that wait to be linked
  let linking = null; // the one open in the link window, as the server compared it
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
        `Contracts cancelled ${ref.cancelled.agreement_number || "this contract"}${ref.cancelled.by ? ` (${ref.cancelled.by}, ${day(ref.cancelled.at)})` : ""}: ${ref.cancelled.reason}`;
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
    ["contractDraftRefuseBtn", "contractDraftSaveBtn", "contractDraftIssueBtn", "contractRefuseSubmitBtn", "contractReissueSubmitBtn", "contractLinkSubmitBtn"]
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

  // `unlink`: a linked invoice that was voided is let go of (BIL-3d); the same call, in other words
  function openRefusal(requestId, title, cancelled, unlink) {
    target = { requestId, unlink: !!unlink };
    el("contractRefuseTitle").textContent = unlink ? "Unlink from the contract" : "Refuse this request";
    el("contractRefuseSubmitBtn").textContent = unlink ? "Unlink" : "Refuse";
    el("contractRefuseSubtitle").textContent = title;
    el("contractRefuseReason").value = cancelled ? `The contract was cancelled: ${cancelled.reason}`.slice(0, 2000) : "";
    el("contractRefuseError").style.display = "none";
    openModal("contractRefuseModal");
  }

  async function openUnlink(invoiceId) {
    try {
      const invoice = await FinanceApi.getInvoice(invoiceId);
      const ref = invoice.contract;
      if (!ref || !ref.linked || invoice.status !== "void") return loadFinanceInvoices(); // it changed
      // The reason is filled in only when the cancelled contract is the one being unlinked
      const own = ref.cancelled && (ref.cancelled.agreement_number || ref.agreement_number) === ref.agreement_number;
      openRefusal(ref.request_id, `${invoice.invoice_number} · ${ref.agreement_number}`, own ? ref.cancelled : null, true);
    } catch (err) {
      showToast(err.message || "The invoice could not be opened.", "error");
    }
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
      closeModal("contractLinkModal");
      showBanner(target.unlink ? "Unlinked. Contracts can ask to link another invoice." : "Sent back to Contracts with your reason.", "See it in Contracts");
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

  // --- linking an imported contract to its invoice (BIL-3d) ----------------------------------------------------------

  const linkOn = () => {
    const query = window.location.search;
    const linked = query.includes("mock=")
      ? new URLSearchParams(query).get("contracts") === "1"
      : typeof SessionInfo !== "undefined" && SessionInfo.isPlatformLinked();
    return linked && (typeof SessionInfo === "undefined" || SessionInfo.hasPermission("finance.customer.read"));
  };

  async function loadLinks() {
    const template = el("financeLinksTemplate");
    if (!template) return;
    if (!linkOn()) {
      el("financeWaitingLinks")?.remove();
      return;
    }
    if (!el("financeWaitingLinks")) template.before(template.content.cloneNode(true));
    try {
      links = (await FinanceApi.getWaitingLinks()) || [];
    } catch (err) {
      console.error("Failed to load requests to link:", err);
      showToast(describeLoadFailure("requests from Contracts", err), "error");
      return;
    }
    el("financeWaitingLinks").style.display = links.length ? "" : "none";
    el("financeLinksCount").textContent = links.length === 1
      ? "1 contract from Contracts asks to be linked to an invoice."
      : `${links.length} contracts from Contracts ask to be linked to an invoice.`;
    const label = canWrite() ? "Review" : "View";
    el("financeLinksTableBody").innerHTML = links.map((row) => `
      <tr data-request-id="${row.request_id}">
        <td data-label="Payer"><div class="fv-cell-main__text"><span class="fv-strong"><bdi>${esc(row.payer_name)}</bdi></span>${row.cancelled
          ? `<span class="fv-note fv-note--warn">Contract cancelled: ${esc(row.cancelled.reason)}</span>` : ""}</div></td>
        <td data-label="Contract">${esc(row.agreement_number)}</td>
        <td data-label="Asked">${esc([row.asked_by, day(row.asked_at)].filter(Boolean).join(", "))}</td>
        <td data-label="Invoice number"><bdi>${esc(row.invoice_number)}</bdi></td>
        <td><button type="button" class="btn ${canWrite() ? "btn-fill" : "btn-outline"} btn-review-link" onclick="FinanceContracts.openLink(${row.request_id})" aria-label="${esc(label)} link of ${esc(row.invoice_number)}, ${esc(row.agreement_number)}">${esc(label)}</button></td>
      </tr>`).join("");
  }

  async function openLink(requestId) {
    try {
      linking = await FinanceApi.getRequestLink(requestId);
    } catch (err) {
      showToast(err.message || "The request could not be opened.", "error");
      loadFinanceInvoices();
      return;
    }
    const found = linking.invoice;
    const write = canWrite();
    el("contractLinkSubtitle").textContent = [
      linking.agreement_number, linking.client_name, linking.asked_by ? `asked by ${linking.asked_by}` : "",
    ].filter(Boolean).join(" · ");
    const STATUS = { draft: "Draft", sent: "Sent", partially_paid: "Partially paid", paid: "Paid", void: "Void" };
    const warn = (key) => (linking.warnings.includes(key) ? '<span class="fv-note fv-note--warn">Different</span>' : "");
    const rows = [
      ["Invoice number", linking.invoice_number, found ? esc(found.number) : "No invoice with this number"],
      ["Payer", linking.payer_name, found ? `<bdi>${esc(found.customer_name)}</bdi> ${warn("payer")}` : ""],
      ["Currency", linking.currency, found ? `${esc(found.currency)} ${warn("currency")}` : ""],
      ["Amount", linking.amount_before_tax === null ? "Not in the import" : `${money(linking.amount_before_tax, linking.currency)} before tax`,
        found ? esc(`${money(found.total, found.currency)} with tax`) : ""],
      ["Payment", "", found ? esc(STATUS[found.status] || found.status) : ""],
    ];
    el("contractLinkRows").innerHTML = rows.map(([label, said, has]) => `
      <tr><th scope="row">${esc(label)}</th><td data-label="Contracts says"><bdi>${esc(said)}</bdi></td><td data-label="Finance has">${has}</td></tr>`).join("");
    const notes = [];
    if (linking.problem) notes.push(`${linking.problem.message} Refuse the request, so that Contracts can correct it.`);
    if (linking.cancelled) notes.push(`Contracts cancelled this contract: ${linking.cancelled.reason}`);
    if (linking.also_linked.length) notes.push(`This invoice is also linked to ${linking.also_linked.join(", ")}.`);
    el("contractLinkWarning").textContent = notes.join(" ");
    el("contractLinkWarning").style.display = notes.length ? "" : "none";
    const remember = write && !linking.problem && !linking.matched_customer && !linking.warnings.includes("payer")
      && (typeof SessionInfo === "undefined" || SessionInfo.hasPermission("finance.customer.write"));
    el("contractLinkInfo").textContent = "Linking changes nothing on the invoice. Contracts will see its amounts and payments, and cover starts when it is paid in full."
      + (remember ? ` HRFlow will remember ${linking.payer_name} as ${found.customer_name}.` : "");
    el("contractLinkInfo").style.display = linking.problem ? "none" : "";
    el("contractLinkError").style.display = "none";
    el("contractLinkRefuseBtn").style.display = write ? "" : "none";
    el("contractLinkSubmitBtn").style.display = write && !linking.problem ? "" : "none";
    // A wrong link is undone only by voiding the invoice, so anything that differs is confirmed once more
    const differs = write && !linking.problem && (linking.warnings.length > 0 || Boolean(linking.cancelled));
    el("contractLinkConfirm").style.display = differs ? "" : "none";
    el("contractLinkConfirmBox").checked = false;
    el("contractLinkSubmitBtn").disabled = differs;
    openModal("contractLinkModal");
  }

  function confirmLink() {
    el("contractLinkSubmitBtn").disabled = !el("contractLinkConfirmBox").checked;
  }

  function refuseLink() {
    if (!linking) return;
    openRefusal(linking.request_id, `${linking.invoice_number} · ${linking.agreement_number}`, linking.cancelled);
  }

  async function link() {
    if (busy || !linking || !linking.invoice) return;
    el("contractLinkError").style.display = "none";
    setBusy(true);
    try {
      const made = await FinanceApi.linkBillingRequest(linking.request_id, linking.invoice.id, linking.warnings);
      closeModal("contractLinkModal");
      loadFinanceInvoices();
      const drafts = made.drafted && made.drafted.length ? ` Drafts made: ${made.drafted.join(", ")}.` : "";
      showBanner(`${made.invoice_number} linked to ${made.agreement_number}.${drafts}`, "See it in Contracts");
    } catch (err) {
      fail("contractLinkError", err.message || "The invoice was not linked.");
      loadFinanceInvoices(); // it may have changed
    } finally {
      setBusy(false);
    }
  }

  return { review, totals, save, refuse, refuseOpen, openRefusal, openReissue, reissue, clearBanner,
    openUnlink, loadLinks, openLink, confirmLink, refuseLink, link };
})();
window.FinanceContracts = FinanceContracts;
