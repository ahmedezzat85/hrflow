/*
 * Searchable select. Enhances <select data-hv-search="placeholder"> into a text field plus listbox popup (BIL-8).
 * The real <select> stays in the DOM (visually hidden), so .value, change events, validation and
 * Playwright selectOption keep working.
 * Per option: text (name), data-search (more names to match), data-code (a number, matched without
 * punctuation), data-sub and data-meta (shown), data-recent (ISO date; those options come first, newest first).
 * The filler sets data-hv-state="loading" or "error" on the select while there is no list to search.
 * data-unlisted: can be shown as the current choice, but is not offered in the list.
 * On the select: data-hv-next (id focused after a pick), data-hv-recent-label, data-hv-other-label, data-hv-empty.
 * A change event fires only when the choice changes, so the form's per-choice defaults are not re-applied.
 */
const HvSearchSelect = (() => {
  const valueDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
  let openState = null;
  let uid = 0;

  // Spelling variants match each other: case, accents, Arabic marks, hamza forms of alef, ى/ي, ة/ه, Arabic digits.
  function fold(text) {
    return String(text || '')
      .toLowerCase()
      .normalize('NFKD')
      .replace(/[\u0300-\u036f\u0640\u064b-\u065f\u0670]/g, '')
      .replace(/\u0671/g, '\u0627')
      .replace(/\u0649/g, '\u064a')
      .replace(/\u0629/g, '\u0647')
      .replace(/[\u0660-\u0669\u06f0-\u06f9]/g, (d) => String(d.charCodeAt(0) & 15));
  }
  const compact = (text) => fold(text).replace(/[^\p{L}\p{N}]/gu, '');

  function matches(opt, query) {
    const words = fold(query).split(/\s+/).filter(Boolean);
    const names = fold(opt.text + ' ' + (opt.dataset.search || ''));
    if (words.every((w) => names.includes(w))) return true;
    const code = compact(query);
    return /\d/.test(code) && compact(opt.dataset.code).includes(code);
  }

  function results(select, query) {
    const hits = Array.from(select.options).filter((o) => o.value && !o.dataset.unlisted && matches(o, query));
    const byName = (a, b) => a.text.localeCompare(b.text);
    const recent = hits.filter((o) => o.dataset.recent)
      .sort((a, b) => b.dataset.recent.localeCompare(a.dataset.recent) || byName(a, b));
    return { recent, other: hits.filter((o) => !o.dataset.recent).sort(byName) };
  }

  // div() with the first occurrence of each typed word underlined; positions are found in the folded text.
  function marked(className, text, query) {
    const el = div(className);
    el.dir = 'auto';
    let folded = '';
    const at = [];
    for (let i = 0; i < text.length; i++) {
      const f = fold(text[i]);
      folded += f;
      for (let n = 0; n < f.length; n++) at.push(i);
    }
    const hit = new Set();
    fold(query).split(/\s+/).filter(Boolean).forEach((word) => {
      const start = folded.indexOf(word);
      if (start >= 0) for (let i = at[start]; i <= at[start + word.length - 1]; i++) hit.add(i);
    });
    for (let i = 0; i < text.length;) {
      let j = i + 1;
      while (j < text.length && hit.has(j) === hit.has(i)) j++;
      const part = text.slice(i, j);
      if (hit.has(i)) {
        const u = document.createElement('u');
        u.textContent = part;
        el.appendChild(u);
      } else el.appendChild(document.createTextNode(part));
      i = j;
    }
    return el;
  }

  function div(className, text) {
    const el = document.createElement('div');
    el.className = className;
    if (text) { el.textContent = text; el.dir = 'auto'; }
    return el;
  }

  function enhance(select) {
    if (select.dataset.hvSsReady) return;
    select.dataset.hvSsReady = '1';
    const wrap = div('hv-dd hv-ss');
    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);
    select.classList.add('hv-dd__native');
    select.tabIndex = -1;
    select.setAttribute('aria-hidden', 'true');

    const input = document.createElement('input');
    input.type = 'text';
    input.id = select.id + 'Search';
    input.className = 'hv-ss__input';
    input.placeholder = select.dataset.hvSearch;
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.dir = 'auto';
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-expanded', 'false');
    if (select.required) input.setAttribute('aria-required', 'true');
    wrap.appendChild(input);
    const label = document.querySelector('label[for="' + select.id + '"]');
    if (label) {
      if (!label.id) label.id = input.id + 'Label';
      label.htmlFor = input.id;
      select.setAttribute('aria-labelledby', label.id);
    }

    const sync = () => {
      const opt = select.options[select.selectedIndex];
      input.value = opt && opt.value ? opt.text : '';
      input.disabled = select.disabled;
    };
    // Validation marks the select (FinanceForm); show the mark on the field the user sees.
    const mirror = () => {
      input.classList.toggle('is-invalid', select.classList.contains('is-invalid'));
      ['aria-invalid', 'aria-describedby'].forEach((name) => {
        const v = select.getAttribute(name);
        if (v === null) input.removeAttribute(name); else input.setAttribute(name, v);
      });
    };
    Object.defineProperty(select, 'value', {
      configurable: true,
      get() { return valueDesc.get.call(this); },
      set(v) { valueDesc.set.call(this, v); close(); sync(); },
    });
    select.addEventListener('change', sync);
    select.addEventListener('focus', () => input.focus());
    new MutationObserver(() => {
      if (isOpen(input)) open(select, input, sync, openState.query);
      else sync();
    }).observe(select, { childList: true, attributes: true, attributeFilter: ['disabled', 'data-hv-state'] });
    new MutationObserver(mirror).observe(select, { attributes: true, attributeFilter: ['class', 'aria-invalid', 'aria-describedby'] });
    sync();

    input.addEventListener('input', () => open(select, input, sync, input.value));
    input.addEventListener('click', () => { if (!isOpen(input)) { input.select(); open(select, input, sync, ''); } });
    input.addEventListener('keydown', (e) => onKey(e, select, input, sync));
    // Leaving the field keeps the last choice; emptying it clears the choice.
    input.addEventListener('blur', () => {
      close();
      const typed = fold(input.value).trim();
      const exact = Array.from(select.options).filter((o) => o.value && !o.dataset.unlisted && fold(o.text).trim() === typed);
      if (!typed && select.value) commit(select, '');
      else if (exact.length === 1 && exact[0].value !== select.value) commit(select, exact[0].value);
      else sync();
    });
  }

  const isOpen = (input) => !!openState && openState.input === input;

  function open(select, input, sync, query) {
    close();
    const list = div('hv-dd__list hv-ss__list');
    list.id = 'hvsslist' + (++uid);
    list.setAttribute('role', 'listbox');
    const { recent, other } = results(select, query);
    const items = [];
    [[recent, select.dataset.hvRecentLabel], [other, recent.length ? select.dataset.hvOtherLabel : '']].forEach(([options, heading]) => {
      if (!options.length) return;
      if (heading) list.appendChild(div('hv-ss__group', heading));
      options.forEach((opt) => {
        const item = div('hv-dd__item hv-ss__item');
        item.id = list.id + '-' + items.length;
        item.setAttribute('role', 'option');
        item.setAttribute('aria-selected', String(opt.value === select.value));
        item.dataset.value = opt.value;
        const text = div('hv-ss__text');
        text.appendChild(marked('hv-ss__name', opt.text, query));
        if (opt.dataset.sub) text.appendChild(marked('hv-ss__sub', opt.dataset.sub, query));
        item.appendChild(text);
        if (opt.dataset.meta) item.appendChild(div('hv-ss__meta', opt.dataset.meta));
        items.push(item);
        list.appendChild(item);
      });
    });
    if (!items.length) {
      const state = select.dataset.hvState;
      const message = state === 'loading' ? 'Loading…'
        : state === 'error' ? 'The list could not be loaded. Close the form and open it again.'
          : select.dataset.hvEmpty || 'No matches';
      const empty = div('hv-ss__empty', message);
      empty.setAttribute('role', 'status');
      list.appendChild(empty);
    }
    document.body.appendChild(list);
    input.setAttribute('aria-expanded', 'true');
    input.setAttribute('aria-controls', list.id);
    openState = { select, input, sync, list, items, query, moved: false, active: -1 };
    place();
    const chosen = query ? -1 : items.findIndex((n) => n.getAttribute('aria-selected') === 'true');
    setActive(Math.max(0, chosen));

    list.addEventListener('pointerdown', (e) => e.preventDefault()); // focus stays in the field
    list.addEventListener('click', (e) => {
      const item = e.target.closest('.hv-ss__item');
      if (item) choose(items.indexOf(item));
    });
    list.addEventListener('pointermove', (e) => {
      const item = e.target.closest('.hv-ss__item');
      if (item) setActive(items.indexOf(item), false);
    });
  }

  function setActive(index, scroll = true) {
    const { items, input } = openState;
    if (!items.length) return;
    if (openState.active >= 0) items[openState.active].classList.remove('is-active');
    openState.active = index;
    items[index].classList.add('is-active');
    input.setAttribute('aria-activedescendant', items[index].id);
    if (scroll) items[index].scrollIntoView({ block: 'nearest' });
  }

  function place() {
    const { input, list } = openState;
    const r = input.getBoundingClientRect();
    const below = window.innerHeight - r.bottom;
    const flip = below < 260 && r.top > below;
    list.style.left = r.left + 'px';
    list.style.width = r.width + 'px';
    list.style.maxHeight = Math.max(120, Math.min(320, (flip ? r.top : below) - 12)) + 'px';
    list.style.top = (flip ? Math.max(8, r.top - list.offsetHeight - 4) : r.bottom + 4) + 'px';
  }

  function commit(select, value) {
    valueDesc.set.call(select, value);
    select.dispatchEvent(new Event('input', { bubbles: true }));
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function choose(index, advance = true) {
    const { select, items, sync } = openState;
    const value = items[index].dataset.value;
    close();
    if (value !== select.value) commit(select, value);
    else sync();
    const next = document.getElementById(select.dataset.hvNext || '');
    if (advance && next) next.focus();
  }

  function close() {
    if (!openState) return;
    const { input, list } = openState;
    openState = null;
    list.remove();
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-controls');
    input.removeAttribute('aria-activedescendant');
  }

  function onKey(e, select, input, sync) {
    if (e.isComposing) return; // Enter belongs to the input method
    const k = e.key;
    if (k === 'ArrowDown' || k === 'ArrowUp') {
      e.preventDefault();
      if (!isOpen(input)) { input.select(); open(select, input, sync, ''); return; }
      const n = openState.items.length;
      openState.moved = true;
      if (n) setActive((openState.active + (k === 'ArrowDown' ? 1 : n - 1)) % n);
    } else if (k === 'Enter' && isOpen(input)) {
      e.preventDefault();
      if (openState.items.length) choose(openState.active);
    } else if (k === 'Tab' && isOpen(input)) {
      // Tab takes the highlighted row if the user searched or moved to it; focus moves on as usual
      if (openState.items.length && (openState.query.trim() || openState.moved)) choose(openState.active, false);
      else close();
    }
  }

  function init(root) {
    (root || document).querySelectorAll('select[data-hv-search]').forEach(enhance);
  }

  // Capture phase on window; this file loads before ui.js, so Escape closes only the list, not the dialog behind it.
  window.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !openState) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    const { sync } = openState;
    close();
    sync();
  }, true);
  // A phone's keyboard resizes the window: move the list, do not close it
  window.addEventListener('resize', () => { if (openState) place(); });
  document.addEventListener('scroll', (e) => {
    if (openState && !openState.list.contains(e.target)) place();
  }, true);

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => init());
  else init();

  return { init, enhance, close, fold };
})();
window.HvSearchSelect = HvSearchSelect;
