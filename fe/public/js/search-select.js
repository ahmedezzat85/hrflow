/*
 * Searchable select. Enhances <select data-hv-search="placeholder"> into a text field plus listbox popup (BIL-8).
 * The real <select> stays in the DOM (visually hidden), so .value, change events, validation and
 * Playwright selectOption keep working.
 * Per option: text (name), data-search (more names to match), data-code (a number, matched without
 * punctuation), data-sub and data-meta (shown), data-recent (ISO date; those options come first, newest first).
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
    new MutationObserver(sync).observe(select, { childList: true, attributes: true, attributeFilter: ['disabled'] });
    new MutationObserver(mirror).observe(select, { attributes: true, attributeFilter: ['class', 'aria-invalid', 'aria-describedby'] });
    sync();

    input.addEventListener('input', () => open(select, input, sync, input.value));
    input.addEventListener('click', () => { if (!isOpen(input)) { input.select(); open(select, input, sync, ''); } });
    input.addEventListener('keydown', (e) => onKey(e, select, input, sync));
    // Leaving the field keeps the last choice; emptying it clears the choice.
    input.addEventListener('blur', () => {
      close();
      if (!input.value.trim() && select.value) commit(select, '');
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
        text.appendChild(div('hv-ss__name', opt.text));
        if (opt.dataset.sub) text.appendChild(div('hv-ss__sub', opt.dataset.sub));
        item.appendChild(text);
        if (opt.dataset.meta) item.appendChild(div('hv-ss__meta', opt.dataset.meta));
        items.push(item);
        list.appendChild(item);
      });
    });
    if (!items.length) {
      const empty = div('hv-ss__empty', select.dataset.hvEmpty || 'No matches');
      empty.setAttribute('role', 'status');
      list.appendChild(empty);
    }
    document.body.appendChild(list);
    input.setAttribute('aria-expanded', 'true');
    input.setAttribute('aria-controls', list.id);
    openState = { select, input, sync, list, items, active: -1 };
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

  function choose(index) {
    const { select, items, sync } = openState;
    const value = items[index].dataset.value;
    close();
    if (value !== select.value) commit(select, value);
    else sync();
    const next = document.getElementById(select.dataset.hvNext || '');
    if (next) next.focus();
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
    const k = e.key;
    if (k === 'ArrowDown' || k === 'ArrowUp') {
      e.preventDefault();
      if (!isOpen(input)) { input.select(); open(select, input, sync, ''); return; }
      const n = openState.items.length;
      if (n) setActive((openState.active + (k === 'ArrowDown' ? 1 : n - 1)) % n);
    } else if (k === 'Enter' && isOpen(input)) {
      e.preventDefault();
      if (openState.items.length) choose(openState.active);
    } else if (k === 'Tab') {
      close();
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
  window.addEventListener('resize', close);
  document.addEventListener('scroll', (e) => {
    if (openState && !openState.list.contains(e.target)) place();
  }, true);

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => init());
  else init();

  return { init, enhance, close, fold };
})();
window.HvSearchSelect = HvSearchSelect;
