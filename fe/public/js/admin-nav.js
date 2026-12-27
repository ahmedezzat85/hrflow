(function () {
  'use strict';

  // Module Registry & Metadata
  const MODULES = {
    hr: {
      id: 'hr',
      title: 'HR',
      sub: 'People, leave and salary documents',
      icon: 'fa-people-group',
      groupId: 'adminHrNavGroup',
      pages: [
        'a-dashboard',
        'a-employees',
        'a-employee-detail',
        'a-requests',
        'a-salary',
        'a-invoices',
        'a-vacations',
        'a-holidays',
        'a-history-import',
        'a-insurance',
        'a-dochub',
      ],
    },
    finance: {
      id: 'finance',
      title: 'Finance',
      sub: 'Ledger, bills, banking and reports',
      icon: 'fa-coins',
      groupId: 'adminFinanceNavGroup',
      pages: [
        'a-finance-dashboard',
        'a-finance-sales',
        'a-finance-invoices',
        'a-finance-spend',
        'a-finance-bills',
        'a-finance-subscriptions',
        'a-finance-statutory',
        'a-finance-banking',
        'a-finance-accounts',
        'a-finance-transfers',
        'a-finance-cheques',
        'a-finance-statements',
        'a-finance-reports',
        'a-finance-settings',
      ],
    },
    payroll: {
      id: 'payroll',
      title: 'Payroll',
      sub: 'Payroll cycles, calculations and bank configuration',
      icon: 'fa-money-check-dollar',
      groupId: 'adminPayrollNavGroup',
      pages: [
        'a-finance-payroll',
        'a-finance-payroll-runs',
        'a-finance-payroll-settings',
      ],
    },
    analytics: {
      id: 'analytics',
      title: 'Analytics',
      sub: 'Income, cash, spend and sales reports',
      icon: 'fa-chart-column',
      groupId: 'adminAnalyticsNavGroup',
      pages: ['a-finance-analytics'],
    },
    system: {
      id: 'system',
      title: 'System',
      sub: 'Roles, permissions and user accounts',
      icon: 'fa-shield-halved',
      groupId: 'adminSystemNavGroup',
      pages: [
        'a-system-roles',
        'a-system-users',
      ],
    },
  };

  let activeModuleId = 'hr';

  // Where a rail click lands when the module has no remembered page yet.
  const DEFAULT_PAGES = {
    hr: 'a-dashboard',
    finance: 'a-finance-dashboard',
    payroll: 'a-finance-payroll-runs',
    analytics: 'a-finance-analytics',
    system: 'a-system-roles',
  };

  // Pages reached from a sidebar item but not listed in it: remember the sidebar page instead.
  const PARENT_PAGE = {
    'a-employee-detail': 'a-employees',
    'a-finance-invoices': 'a-finance-sales',
    'a-finance-bills': 'a-finance-spend',
    'a-finance-subscriptions': 'a-finance-spend',
    'a-finance-statutory': 'a-finance-spend',
    'a-finance-accounts': 'a-finance-banking',
    'a-finance-transfers': 'a-finance-banking',
    'a-finance-cheques': 'a-finance-banking',
    'a-finance-statements': 'a-finance-banking',
    'a-finance-payroll': 'a-finance-payroll-runs',
  };

  // Last sidebar page visited per module. In memory only (never persisted) so it cannot
  // outlive the session or leak between users; cleared on sign-out.
  const lastPageByModule = {};

  function isNavPage(moduleId, pageId) {
    const group = document.getElementById(MODULES[moduleId].groupId);
    return !!(group && group.querySelector('a.nav-item[data-page="' + pageId + '"]'));
  }

  function rememberPage(moduleId, pageId) {
    const navPage = PARENT_PAGE[pageId] || pageId;
    if (isNavPage(moduleId, navPage)) lastPageByModule[moduleId] = navPage;
  }

  function landingPage(moduleId) {
    const last = lastPageByModule[moduleId];
    return last && isNavPage(moduleId, last) ? last : DEFAULT_PAGES[moduleId];
  }

  function resetMemory() {
    Object.keys(lastPageByModule).forEach((k) => { delete lastPageByModule[k]; });
  }

  function moduleOf(pageId) {
    if (!pageId) return activeModuleId;
    for (const modId of Object.keys(MODULES)) {
      if (MODULES[modId].pages.includes(pageId)) {
        return modId;
      }
    }
    // Unknown or unlisted page keeps current module (C4)
    return activeModuleId;
  }

  function canSeeModule(moduleId) {
    if (typeof SessionInfo === 'undefined') return true;
    const perms = typeof SessionInfo.getPermissions === 'function' ? SessionInfo.getPermissions() : [];
    if (perms.length === 0 && !SessionInfo.isKnown()) return true;
    if (moduleId === 'hr') {
      return perms.some((p) => p.startsWith('hr.'));
    }
    if (moduleId === 'finance') {
      return perms.some((p) => p.startsWith('finance.') && !p.startsWith('finance.payroll.') && !p.startsWith('finance.payroll_tax.'));
    }
    if (moduleId === 'payroll') {
      return perms.some((p) => p.startsWith('finance.payroll.') || p.startsWith('finance.payroll_tax.'));
    }
    if (moduleId === 'analytics') {
      return perms.includes('finance.report.read') || perms.includes('finance.commission.read');
    }
    if (moduleId === 'system') {
      return perms.includes('system.roles.manage') || perms.includes('system.users.manage');
    }
    return false;
  }

  function setModule(moduleId) {
    if (!MODULES[moduleId]) return;
    activeModuleId = moduleId;

    // Update rail buttons
    document.querySelectorAll('#adminSidebar .rail-btn[data-module]').forEach((btn) => {
      const isCur = btn.dataset.module === moduleId;
      btn.classList.toggle('active', isCur);
      btn.classList.toggle('on', isCur);
      if (isCur) {
        btn.setAttribute('aria-current', 'true');
      } else {
        btn.removeAttribute('aria-current');
      }
    });

    // Update panel header
    const titleEl = document.getElementById('adminNavPanelTitle');
    const subEl = document.getElementById('adminNavPanelSub');
    if (titleEl) titleEl.textContent = MODULES[moduleId].title;
    if (subEl) subEl.textContent = MODULES[moduleId].sub;

    // Switch visible nav group in panel
    const groups = {
      hr: document.getElementById('adminHrNavGroup'),
      finance: document.getElementById('adminFinanceNavGroup'),
      payroll: document.getElementById('adminPayrollNavGroup'),
      analytics: document.getElementById('adminAnalyticsNavGroup'),
      system: document.getElementById('adminSystemNavGroup'),
    };

    Object.keys(groups).forEach((modId) => {
      const el = groups[modId];
      if (!el) return;
      if (modId === moduleId && canSeeModule(modId)) {
        el.removeAttribute('hidden');
      } else {
        el.setAttribute('hidden', 'until-found');
      }
    });
  }

  function syncFromPage(pageId) {
    const targetModule = moduleOf(pageId);
    // "Add Transaction" follows the page being viewed, not the nav panel being browsed
    const quickAddBtn = document.getElementById('adminQuickAddTxBtn');
    if (quickAddBtn) quickAddBtn.hidden = targetModule !== 'finance';
    if (targetModule && targetModule !== activeModuleId) {
      setModule(targetModule);
    }
    if (targetModule && MODULES[targetModule].pages.includes(pageId)) {
      rememberPage(targetModule, pageId);
    }
  }

  function togglePanel() {
    if (typeof window.toggleSidebarCollapse === 'function') {
      window.toggleSidebarCollapse('adminSidebar');
    }
  }

  // One navigation entry: showSection (page, payroll sub-page, hash) plus the domain loader, once.
  function go(pageId) {
    if (window.Router) {
      Router.navigate(pageId, 'admin');
    } else if (typeof window.showSection === 'function') {
      window.showSection(pageId, 'admin');
    }
  }

  function syncBadges() {
    const reqBadge = document.getElementById('reqBadge');
    const hrDot = document.getElementById('hrRailDot');
    if (reqBadge && hrDot) {
      const text = (reqBadge.textContent || '').trim();
      const count = parseInt(text, 10);
      const canAccessRequests = (function () {
        if (typeof SessionInfo === 'undefined') return true;
        const perms = typeof SessionInfo.getPermissions === 'function' ? SessionInfo.getPermissions() : [];
        if (perms.length === 0 && !SessionInfo.isKnown()) return true;
        return perms.some((p) => p === 'hr.requests.manage' || p === 'hr.requests.read' || p.startsWith('hr.'));
      })();
      if (!isNaN(count) && count > 0 && canAccessRequests) {
        hrDot.textContent = String(count);
        hrDot.style.display = 'inline-flex';
        reqBadge.style.display = '';
      } else {
        hrDot.textContent = '';
        hrDot.style.display = 'none';
        reqBadge.style.display = 'none';
      }
    }
  }

  function syncModuleVisibility() {
    const modules = ['hr', 'finance', 'payroll', 'analytics', 'system'];
    modules.forEach((modId) => {
      const btn = document.getElementById(`${modId}RailBtn`);
      if (btn) {
        btn.style.display = canSeeModule(modId) ? '' : 'none';
      }
    });

    if (!canSeeModule(activeModuleId)) {
      const firstVisible = modules.find((modId) => canSeeModule(modId));
      if (firstVisible) {
        setModule(firstVisible);
        go(DEFAULT_PAGES[firstVisible]);
      }
    }
  }

  function init() {
    // Bind click handlers to rail module buttons
    document.querySelectorAll('#adminSidebar .rail-btn[data-module]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        const modId = btn.dataset.module;
        if (!modId || !MODULES[modId]) return;
        const drawerOpen = document.getElementById('adminSidebar').classList.contains('open');
        // Same module: leave the current page alone. Phone drawer open: only swap the panel,
        // because navigating would close the drawer before a page could be picked.
        if (modId === activeModuleId || drawerOpen || !canSeeModule(modId)) {
          if (modId !== activeModuleId) setModule(modId);
          return;
        }
        setModule(modId);
        go(landingPage(modId));
      });
    });

    // Observer for reqBadge changes
    const reqBadge = document.getElementById('reqBadge');
    if (reqBadge && window.MutationObserver) {
      const observer = new MutationObserver(() => syncBadges());
      observer.observe(reqBadge, { childList: true, characterData: true, subtree: true });
    }
    syncBadges();
    syncModuleVisibility();

    // Keyboard support: Escape closes mobile drawer and focuses hamburger (AC 8)
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' || e.key === 'Esc') {
        const adminSidebar = document.getElementById('adminSidebar');
        if (adminSidebar && adminSidebar.classList.contains('open')) {
          if (typeof window.closeAllSidebars === 'function') {
            window.closeAllSidebars();
          }
          const hamb = document.querySelector('#admin-app .hamburger');
          if (hamb) hamb.focus();
        }
      }
    });

    window.addEventListener('hrflow:session-changed', (e) => {
      syncAppLinks(e.detail);
      resetMemory();
      if (window.HomePage && HomePage.holdsPortal(e.detail)) return;
      syncModuleVisibility();
    });
  }

  // SIGN-6d: Contracts and Support Desk next to HRFlow's own areas, and a way back to Home. The apps come from the
  // session (/api/auth/me apps, SIGN-6c): only apps with a safe https address get a link, so with the link off, or
  // for a person without app permissions, nothing is added and the strip and menus stay exactly as today (D-010,
  // D-015). Admin portal: buttons on the strip above HRFlow's areas, and the logo opens Home when the person has it.
  // Employee portal: links in its side menu (the owner's interim choice; that portal has no Home).
  const APP_LINKS = [
    { id: 'contracts', label: 'Contracts', icon: 'fa-file-lines' },
    { id: 'desk', label: 'Support Desk', icon: 'fa-headset' },
  ];

  function appLinksOf(session) {
    const apps = (session && Array.isArray(session.apps)) ? session.apps : [];
    return APP_LINKS.map((def) => {
      const app = apps.find((a) => a && a.id === def.id);
      const url = app && typeof app.url === 'string' && app.url.startsWith('https://') ? app.url : null;
      return url ? { ...def, url } : null;
    }).filter(Boolean);
  }

  function faIcon(name) {
    const i = document.createElement('i');
    i.className = 'fa-solid ' + name;
    i.setAttribute('aria-hidden', 'true');
    return i;
  }

  function stripButton(link) {
    const a = document.createElement('a');
    a.className = 'rail-btn rail-app';
    a.href = link.url;
    a.dataset.app = link.id;
    a.title = link.label + ' (Support)';
    const label = document.createElement('span');
    label.textContent = link.label;
    a.append(faIcon(link.icon), label);
    return a;
  }

  function menuLink(link) {
    const a = document.createElement('a');
    a.className = 'nav-item nav-app';
    a.href = link.url;
    a.dataset.app = link.id;
    a.title = link.label + ' (Support)';
    const tile = document.createElement('span');
    tile.className = 'nav-tile fv-hue-blue';
    tile.appendChild(faIcon(link.icon));
    const label = document.createElement('span');
    label.className = 'nav-label';
    label.textContent = link.label;
    a.append(tile, document.createTextNode(' '), label);
    return a;
  }

  // The admin strip's logo: a link to Home for a person who has Home, else the plain logo as today.
  function syncHomeLogo(hasHome) {
    const rail = document.querySelector('#adminSidebar .rail');
    const logo = rail && rail.querySelector('.rail-logo');
    if (!logo) return;
    const isLink = logo.tagName === 'A';
    if (hasHome === isLink) return;
    const next = document.createElement(hasHome ? 'a' : 'span');
    next.className = 'rail-logo';
    next.title = hasHome ? 'Home' : 'HRFlow';
    if (hasHome) {
      next.id = 'adminHomeLink';
      next.href = '#/home';
      next.setAttribute('aria-label', 'Home');
    }
    while (logo.firstChild) next.appendChild(logo.firstChild);
    logo.replaceWith(next);
  }

  function syncAppLinks(session) {
    document.querySelectorAll('#adminSidebar .rail-app, #empAppsNavGroup').forEach((el) => el.remove());
    const links = appLinksOf(session);
    const portal = session && session.portal;
    syncHomeLogo(portal === 'admin' && session.landing === 'home');
    if (!links.length) return;
    if (portal === 'admin') {
      const first = document.querySelector('#adminSidebar .rail .rail-btn[data-module]');
      if (first) links.forEach((link) => first.before(stripButton(link)));
    } else if (portal === 'employee') {
      const nav = document.querySelector('#empSidebar .sidebar-nav');
      if (!nav) return;
      const group = document.createElement('div');
      group.id = 'empAppsNavGroup';
      group.className = 'nav-group';
      const head = document.createElement('div');
      head.className = 'nav-section-label';
      head.textContent = 'Apps';
      group.appendChild(head);
      links.forEach((link) => group.appendChild(menuLink(link)));
      nav.appendChild(group);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  // Export single public API
  window.AdminNav = {
    moduleOf,
    canSeeModule,
    setModule,
    syncFromPage,
    togglePanel,
    go,
    syncBadges,
    syncModuleVisibility,
    syncAppLinks,
    resetMemory,
    getActiveModule: () => activeModuleId,
  };
})();
