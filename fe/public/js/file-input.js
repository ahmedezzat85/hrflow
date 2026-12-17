/*
 * The one file-upload control (HRFlow). Enhances <input type="file" data-hv-file> into a drop zone that
 * supports click, keyboard (Enter/Space) and drag and drop, then shows the chosen file as a card with a
 * remove button. The real input stays in the DOM (visually hidden) so .files, .value, change events,
 * label clicks and Playwright setInputFiles keep working; programmatic resets (input.value = "") update the UI.
 *
 * Markup: <input type="file" id="x" data-hv-file accept=".pdf,image/*">
 * Options (all optional, all attributes on the input):
 *   data-hv-hint="..."        hint line; default is built from accept and data-hv-max-mb
 *   data-hv-title="..."       prompt line; default "Choose a file or drop it here"
 *   data-hv-max-mb="4"        reject larger files (toast, selection cleared, change event not delivered)
 *   data-hv-size="compact"    one-line zone for tight dialogs
 *   data-hv-card="off"        keep the zone as it is after a pick (the page shows the file itself)
 * The file type is checked against `accept` and the size against data-hv-max-mb on click AND on drop.
 * Do not hand-build another upload zone: see AGENTS.md "File uploads".
 */
const HvFile = (() => {
  const valueDesc = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
  const KIND_NAMES = { pdf: 'PDF', csv: 'CSV', xlsx: 'XLSX', xls: 'XLS', zip: 'ZIP', png: 'PNG', jpg: 'JPG', jpeg: 'JPG', doc: 'DOC', docx: 'DOCX' };

  function fmtSize(n) {
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
    return (n / (1024 * 1024)).toFixed(1) + ' MB';
  }

  function ext(name) {
    const m = /\.([^.]+)$/.exec(name || '');
    return m ? m[1].toLowerCase() : '';
  }

  function iconFor(file) {
    const e = ext(file.name);
    const t = file.type || '';
    if (e === 'pdf' || t === 'application/pdf') return ['fa-file-pdf', 'is-pdf'];
    if (t.startsWith('image/') || ['jpg', 'jpeg', 'png', 'gif', 'webp'].includes(e)) return ['fa-file-image', 'is-image'];
    if (e === 'csv' || e === 'xlsx' || e === 'xls') return ['fa-file-excel', 'is-sheet'];
    if (e === 'zip') return ['fa-file-zipper', 'is-other'];
    return ['fa-file', 'is-other'];
  }

  function acceptTokens(input) {
    return (input.getAttribute('accept') || '').split(',').map((s) => s.trim().toLowerCase()).filter(Boolean);
  }

  function matchesAccept(file, tokens) {
    if (!tokens.length) return true;
    const e = '.' + ext(file.name);
    const t = (file.type || '').toLowerCase();
    return tokens.some((tok) => {
      if (tok.startsWith('.')) return tok === e;
      if (tok.endsWith('/*')) return t.startsWith(tok.slice(0, -1));
      return tok === t;
    });
  }

  function autoHint(input) {
    const names = [];
    acceptTokens(input).forEach((tok) => {
      let n = null;
      if (tok === 'image/*') n = 'image';
      else if (tok === 'application/pdf') n = 'PDF';
      else if (tok.startsWith('.')) n = KIND_NAMES[tok.slice(1)] || tok.slice(1).toUpperCase();
      if (n && !names.includes(n)) names.push(n);
    });
    const max = parseFloat(input.dataset.hvMaxMb);
    const parts = [];
    if (names.length) parts.push(names.length > 1 ? names.slice(0, -1).join(', ') + ' or ' + names[names.length - 1] : names[0]);
    if (max) parts.push('up to ' + max + ' MB' + (input.multiple ? ' each' : ''));
    return parts.join(', ');
  }

  function notify(msg) {
    if (typeof toast === 'function') toast(msg, 'fa-solid fa-triangle-exclamation');
  }

  function el(tag, cls, html) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }

  function enhance(input) {
    if (input.dataset.hvFileDone) return;
    input.dataset.hvFileDone = '1';

    const wrap = el('div', 'hv-file is-empty');
    if (input.dataset.hvSize === 'compact') wrap.classList.add('hv-file--compact');
    if (input.dataset.hvCard === 'off') wrap.classList.add('hv-file--nocard');

    const zone = el('div', 'hv-file__zone');
    zone.setAttribute('role', 'button');
    zone.tabIndex = 0;
    const title = el('span', 'hv-file__title');
    title.textContent = input.dataset.hvTitle || (input.multiple ? 'Choose files or drop them here' : 'Choose a file or drop it here');
    const hintText = input.dataset.hvHint || autoHint(input);
    zone.append(el('i', 'fa-solid fa-cloud-arrow-up hv-file__icon'), title);
    if (hintText) {
      const hint = el('span', 'hv-file__hint');
      hint.textContent = hintText;
      zone.append(hint);
    }
    zone.firstChild.setAttribute('aria-hidden', 'true');

    const card = el('div', 'hv-file__card');
    const fileIcon = el('span', 'hv-file__fileicon', '<i class="fa-solid fa-file" aria-hidden="true"></i>');
    const meta = el('span', 'hv-file__meta');
    const name = el('span', 'hv-file__name');
    name.setAttribute('aria-live', 'polite');
    const size = el('span', 'hv-file__size');
    meta.append(name, size);
    const remove = el('button', 'hv-file__remove', '<i class="fa-solid fa-xmark" aria-hidden="true"></i>');
    remove.type = 'button';
    card.append(fileIcon, meta, remove);

    input.parentNode.insertBefore(wrap, input);
    wrap.append(zone, card, input);
    input.classList.add('hv-file__native');
    input.tabIndex = -1;

    const lab = input.id && document.querySelector('label[for="' + input.id + '"]');
    title.id = (input.id || 'hvFile' + Math.random().toString(36).slice(2, 7)) + 'Title';
    if (lab) {
      if (!lab.id) lab.id = input.id + 'Label';
      zone.setAttribute('aria-labelledby', lab.id + ' ' + title.id);
    } else {
      zone.setAttribute('aria-labelledby', title.id);
    }

    const sync = () => {
      const files = input.files ? Array.from(input.files) : [];
      wrap.classList.toggle('is-empty', !files.length);
      wrap.classList.toggle('is-filled', !!files.length);
      wrap.classList.toggle('is-disabled', input.disabled);
      zone.setAttribute('aria-disabled', input.disabled ? 'true' : 'false');
      zone.tabIndex = input.disabled ? -1 : 0;
      remove.disabled = input.disabled;
      if (!files.length) { name.textContent = ''; size.textContent = ''; return; }
      const [icon, tone] = iconFor(files[0]);
      fileIcon.className = 'hv-file__fileicon ' + tone;
      fileIcon.firstChild.className = 'fa-solid ' + icon;
      name.textContent = files[0].name;
      name.title = files[0].name;
      const total = files.reduce((n, f) => n + f.size, 0);
      size.textContent = files.length === 1 ? fmtSize(total) : files.length + ' files, ' + fmtSize(total);
      remove.setAttribute('aria-label', 'Remove ' + (files.length === 1 ? files[0].name : 'files'));
    };

    const open = () => { if (!input.disabled) input.click(); };
    zone.addEventListener('click', open);
    zone.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      e.preventDefault();
      open();
    });
    remove.addEventListener('click', () => {
      input.value = '';
      input.dispatchEvent(new Event('change', { bubbles: true }));
    });

    // Reject a wrong type or an oversized file before any page handler sees the selection.
    input.addEventListener('change', (e) => {
      const files = input.files ? Array.from(input.files) : [];
      const tokens = acceptTokens(input);
      const max = parseFloat(input.dataset.hvMaxMb);
      const bad = files.find((f) => !matchesAccept(f, tokens) || (max && f.size > max * 1024 * 1024));
      if (bad) {
        const why = !matchesAccept(bad, tokens) ? 'is not a supported file type.' : 'is larger than ' + max + ' MB.';
        input.value = '';
        notify(bad.name + ' ' + why);
        e.stopImmediatePropagation();
        return;
      }
      sync();
    }, true);
    input.addEventListener('change', sync);

    let depth = 0;
    wrap.addEventListener('dragenter', (e) => { e.preventDefault(); if (!input.disabled) { depth++; wrap.classList.add('is-dragover'); } });
    wrap.addEventListener('dragover', (e) => { e.preventDefault(); if (e.dataTransfer) e.dataTransfer.dropEffect = input.disabled ? 'none' : 'copy'; });
    wrap.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) wrap.classList.remove('is-dragover'); });
    wrap.addEventListener('drop', (e) => {
      e.preventDefault();
      depth = 0;
      wrap.classList.remove('is-dragover');
      if (input.disabled || !e.dataTransfer || !e.dataTransfer.files.length) return;
      let list = e.dataTransfer.files;
      if (!input.multiple && list.length > 1) {
        const dt = new DataTransfer();
        dt.items.add(list[0]);
        list = dt.files;
      }
      input.files = list;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    });

    Object.defineProperty(input, 'value', {
      configurable: true,
      get() { return valueDesc.get.call(this); },
      set(v) { valueDesc.set.call(this, v); sync(); },
    });
    new MutationObserver(sync).observe(input, { attributes: true, attributeFilter: ['disabled'] });
    sync();
  }

  function init(root) {
    (root || document).querySelectorAll('input[type="file"][data-hv-file]').forEach(enhance);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => init());
  else init();

  return { init };
})();
