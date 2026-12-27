const MOCK_PERMISSIONS_HR = [
  "hr.employee.read", "hr.employee.write",
  "hr.employee_personal.read", "hr.employee_personal.write", "hr.employee_personal.reveal",
  "hr.salary.read", "hr.salary.write",
  "hr.employee_bank_account.read", "hr.employee_bank_account.write", "hr.employee_bank_account.reveal",
  "hr.employee_document.read", "hr.employee_document.write",
  "hr.company_document.read", "hr.company_document.write",
  "hr.salary_payment_doc.read", "hr.salary_payment_doc.write",
  "hr.vacation.read", "hr.vacation.write",
  "hr.request.read", "hr.request.write",
  "hr.insurance.read", "hr.insurance.write",
  "hr.export.run",
];

const MOCK_PERMISSIONS_FINANCE = [
  "finance.customer.read", "finance.customer.write",
  "finance.invoice.read", "finance.invoice.write",
  "finance.vendor.read", "finance.vendor.write",
  "finance.vendor_payment.manage", "finance.vendor_payment.verify", "finance.vendor_payment.reveal",
  "finance.bill.read", "finance.bill.write",
  "finance.subscription.read", "finance.subscription.write",
  "finance.statutory.read", "finance.statutory.write",
  "finance.account.read", "finance.account.write",
  "finance.bank_account.reveal", "finance.adjustment.manage",
  "finance.report.read",
  "finance.commission.read", "finance.commission.write",
  "finance.settings.read", "finance.settings.write",
  "finance.payroll.read", "finance.payroll.approve", "finance.payroll.pay",
  "finance.payroll_tax.read", "finance.payroll_tax.write",
];

const MOCK_PERMISSIONS_PAYROLL = [
  "finance.payroll.read",
  "finance.payroll.prepare",
];

const MOCK_PERMISSIONS_EMPLOYEE = [
  "self.profile.read",
  "self.payslip.read",
  "self.requests.read", "self.requests.write",
  "self.salary.read",
  "self.vacation.read", "self.vacation.write",
  "self.claim.read", "self.claim.write",
  "self.bank_account.read",
  "self.document.read", "self.document.write",
  "hr.company_document.read",
];

// Contracts and Support Desk keys (SIGN-1a); mirrors the app keys in be/core/permission_catalog.py.
const MOCK_PERMISSIONS_APPS = [
  "contracts.client.read", "contracts.client.write",
  "contracts.agreement.read", "contracts.agreement.write",
  "contracts.billing.request", "contracts.cover.release", "contracts.trusted_client.manage",
  "contracts.unpaid.read", "contracts.sla.manage",
  "desk.ticket.read", "desk.ticket.write", "desk.charge.price", "desk.release.manage",
  "desk.connection.read", "desk.charge.waive", "desk.file.purge",
];

const MOCK_PERMISSIONS_ALL = [
  "system.users.manage", "system.roles.manage", "system.audit.read",
  "hr.history_import.read", "hr.history_import.write", "hr.history_import.review",
  ...MOCK_PERMISSIONS_HR,
  ...MOCK_PERMISSIONS_EMPLOYEE.filter(k => !MOCK_PERMISSIONS_HR.includes(k)),
  ...MOCK_PERMISSIONS_FINANCE,
  "finance.payroll.prepare",
  "finance.bill.approve", "finance.bill.pay",
  ...MOCK_PERMISSIONS_APPS,
];

// A person whose only permissions are for the Contracts or Support Desk apps and who has no employee record (SIGN-1a)
// would land in an employee portal that cannot load. Since SIGN-6c they open their one app or the home page instead.
const APP_KEY_PREFIXES = ['contracts.', 'desk.'];

function isAppsOnlySession(data){
  if (!data || (data.portal || 'employee') !== 'employee') return false;
  if (data.employee_id !== null && data.employee_id !== undefined) return false;
  const perms = Array.isArray(data.permissions) ? data.permissions : [];
  return perms.some(p => typeof p === 'string' && APP_KEY_PREFIXES.some(prefix => p.startsWith(prefix)));
}

// SIGN-6c: hands the session to the home page, then sends an app-only person to their one app, or shows the home
// page (no cards while the link is off). Returns true when the portals are not loaded.
function openAppsOnlyLanding(data){
  if (window.HomePage) HomePage.setSession(data);
  if (!isAppsOnlySession(data)) return false;
  const app = window.HomePage ? HomePage.directApp() : null;
  if (app) {
    showAppLoader('Opening ' + app.name, 'Taking you to your app...');
    window.location.assign(app.url);
    return true;
  }
  hideAppLoader();
  if (window.HomePage) HomePage.show({ appsOnly: true });
  return true;
}

// SIGN-6c: the admin portal and its data, loaded once, when a person who signed in to Home first opens an HRFlow
// page. Until then Home has asked the server for nothing but the session. The HR data (employees, requests, claims)
// loads only for a person who may read the employee list (the rule of GET /api/employees); a Finance-only person's
// pages load their own data.
function mayReadHrData(){
  return SessionInfo.hasPermission('hr.employee.read') || SessionInfo.hasPermission('self.profile.read');
}

async function loadAdminPortalFromHome(){
  showAppLoader('Opening HRFlow', 'Loading your workspace...');
  try{
    currentPortal = 'admin';
    document.getElementById('admin-app').classList.add('active');
    if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
    if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
    if (mayReadHrData()) await loadAdminData();
    else {
      fillAccountIdentity('admin', { name: SessionInfo.getName() || '', role: '' });
      // SIGN-6e: a person who may act on requests but not read the employee list (Home's "requests to approve")
      // gets the request list alone.
      if (SessionInfo.hasPermission('hr.request.read')) await loadRequestsOnly();
    }
  } catch(err){
    toast(err.message, 'fa-solid fa-triangle-exclamation');
  } finally {
    try { initCharts(); } catch(chartErr){ console.error('Chart init failed:', chartErr); }
    hideAppLoader();
  }
}

// SIGN-6c: an admin-portal person whose landing is Home and who opened no saved link sees Home at once; the portal
// loads when they open an HRFlow page (router.js). Returns true when Home is shown.
function openHomeFirst(data){
  if (!window.HomePage || !window.Router || !HomePage.available() || !HomePage.holdsPortal(data)) return false;
  hideAppLoader();
  HomePage.deferPortal(loadAdminPortalFromHome);
  Router.boot();
  return true;
}

async function handleLoginSuccess(data){
  document.getElementById('login-screen').style.display = 'none';
  document.getElementById('loginThemeToggle').style.display = 'none';
  document.getElementById('loginErr').style.display = 'none';
  if (openAppsOnlyLanding(data) || openHomeFirst(data)) return;
  showAppLoader('Signing you in', 'Loading your HR workspace...');
  try{
    const portal = data.portal || 'employee';
    if(portal === 'admin'){
      currentPortal = 'admin';
      document.getElementById('admin-app').classList.add('active');
      if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
      if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
      await loadAdminData();
    } else {
      currentPortal = 'employee';
      document.getElementById('employee-app').classList.add('active');
      if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
      if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
      await loadEmployeeData();
    }
  } catch(err){
    toast(err.message, 'fa-solid fa-triangle-exclamation');
  } finally {
    try { initCharts(); } catch(chartErr){ console.error('Chart init failed:', chartErr); }
    hideAppLoader();
    if (window.Router) Router.boot();
  }
}

function handleLoginError(err){
  hideAppLoader();
  const errBox = document.getElementById('loginErr');
  if(errBox){
    errBox.style.display = 'flex';
    const span = errBox.querySelector('span');
    if(span) span.textContent = err.message || 'Sign-in failed. Please try again.';
  }
}

function initMockAdminData(){
  const today = new Date();
  const getPastDate = (monthsAgo, day = 15) => {
    const d = new Date(today.getFullYear(), today.getMonth() - monthsAgo, day);
    return d.toISOString().slice(0, 10);
  };
  const getFutureDate = (daysAhead) => {
    const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() + daysAhead);
    return d.toISOString().slice(0, 10);
  };

  employees = [
    { id: 'EMP001', name: 'Sarah Connor', email: 'sarah@voyance.com', role: 'Engineering Lead', department: 'Engineering', dept: 'Engineering', status: 'Active', hireDate: '2023-01-15', salary: 12500, internalSalaryUsd: 5000, externalSalaryUsd: 7500, vacTotal: 21, vacUsed: 8, join: '2023-01-15', phone: '+1 555-0101', nextRaise: getFutureDate(45), salaryHistory: [{ date: '2023-01-15', salary: 11000, newInternal: 4500, newExternal: 6500, prevInternal: 0, prevExternal: 0, reason: 'Hire package' }, { date: '2024-01-15', salary: 12500, pct: '+13.6%', newInternal: 5000, newExternal: 7500, prevInternal: 4500, prevExternal: 6500, reason: 'Annual performance raise' }] },
    { id: 'EMP002', name: 'John Doe', email: 'john@voyance.com', role: 'Product Designer', department: 'Design', dept: 'Design', status: 'Active', hireDate: '2023-04-10', salary: 9000, internalSalaryUsd: 3000, externalSalaryUsd: 6000, vacTotal: 21, vacUsed: 2, join: '2023-04-10', phone: '+1 555-0102', nextRaise: getFutureDate(75), salaryHistory: [] },
    { id: 'EMP003', name: 'Alex Rivera', email: 'alex@voyance.com', role: 'QA Analyst', department: 'Engineering', dept: 'Engineering', status: 'Active', hireDate: '2023-08-01', salary: 8000, internalSalaryUsd: 2500, externalSalaryUsd: 5500, vacTotal: 21, vacUsed: 2, join: '2023-08-01', phone: '+1 555-0103', nextRaise: getFutureDate(110), salaryHistory: [] },
    { id: 'EMP004', name: 'Elena Rostova', email: 'elena@voyance.com', role: 'Operations Manager', department: 'Operations', dept: 'Operations', status: 'Active', hireDate: '2022-11-20', salary: 10500, internalSalaryUsd: 3500, externalSalaryUsd: 7000, vacTotal: 21, vacUsed: 0, join: '2022-11-20', phone: '+1 555-0104', salaryHistory: [] },
    { id: 'EMP005', name: 'Marcus Vance', email: 'marcus@voyance.com', role: 'Frontend Engineer', department: 'Engineering', dept: 'Engineering', status: 'On Leave', hireDate: '2024-02-01', salary: 11000, internalSalaryUsd: 3500, externalSalaryUsd: 7500, vacTotal: 21, vacUsed: 0, join: '2024-02-01', phone: '+1 555-0105', salaryHistory: [] }
  ];

  requests = [
    { id: 'REQ-101', employee_id: 'EMP001', employee_name: 'Sarah Connor', type: 'Vacation', status: 'Approved', date: getPastDate(0, 5), startDate: getPastDate(0, 2), endDate: getPastDate(0, 6), days: 5 },
    { id: 'REQ-102', employee_id: 'EMP002', employee_name: 'John Doe', type: 'Work From Home', status: 'Pending', date: getPastDate(0, 8), startDate: getPastDate(0, 8), endDate: getPastDate(0, 8), days: 1 },
    { id: 'REQ-103', employee_id: 'EMP003', employee_name: 'Alex Rivera', type: 'Vacation', status: 'Pending', date: getPastDate(0, 10), startDate: getPastDate(0, 10), endDate: getPastDate(0, 14), days: 5 },
    { id: 'REQ-104', employee_id: 'EMP004', employee_name: 'Elena Rostova', type: 'WFH', status: 'Approved', date: getPastDate(1, 12), days: 1 },
    { id: 'REQ-105', employee_id: 'EMP001', employee_name: 'Sarah Connor', type: 'Vacation', status: 'Approved', date: getPastDate(2, 14), days: 3 },
    { id: 'REQ-106', employee_id: 'EMP002', employee_name: 'John Doe', type: 'Vacation', status: 'Approved', date: getPastDate(3, 20), days: 4 },
    { id: 'REQ-107', employee_id: 'EMP005', employee_name: 'Marcus Vance', type: 'WFH', status: 'Approved', date: getPastDate(4, 18), days: 2 },
    { id: 'REQ-108', employee_id: 'EMP003', employee_name: 'Alex Rivera', type: 'Vacation', status: 'Approved', date: getPastDate(5, 22), days: 2 }
  ];
  // Mock data only: requests without explicit dates cover `days` days starting on the submitted date
  requests.forEach(r => {
    if (r.startDate) return;
    const [y, m, day] = r.date.split('-').map(Number);
    const end = new Date(y, m - 1, day + Math.max(0, (r.days || 1) - 1));
    r.startDate = r.date;
    r.endDate = `${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, '0')}-${String(end.getDate()).padStart(2, '0')}`;
  });

  // Mock consumption is per calendar year, so early in a year the relative dates must not fall into the previous one.
  const claimDate = (monthsAgo, day) => [getPastDate(monthsAgo, day), `${today.getFullYear()}-01-01`].sort()[1];

  insuranceClaims = [
    { id: 'CLM-201', employee_id: 'EMP001', employee_name: 'Sarah Connor', service: 'Dental Routine Checkup', category: 'Dental', amount: 180, status: 'Pending', date: claimDate(0, 7) },
    { id: 'CLM-202', employee_id: 'EMP004', employee_name: 'Elena Rostova', service: 'Optical Exam & Glasses', category: 'Optical', amount: 350, status: 'Approved', date: claimDate(1, 15) },
    { id: 'CLM-203', employee_id: 'EMP002', employee_name: 'John Doe', service: 'Physiotherapy', category: 'Physical therapy', amount: 240, status: 'Approved', date: claimDate(3, 10) }
  ];

  insuranceCategories = [
    { id: 1, name: 'Dental', annual_limit: 2000 },
    { id: 2, name: 'Optical', annual_limit: 1500 },
    { id: 3, name: 'Physical therapy', annual_limit: 3000 }
  ];

  insuranceConsumption = [
    {
      employee_id: 'EMP001',
      total_consumed: 180,
      total_limit: 2000,
      categories: [
        { category: 'Dental', consumed: 180, limit: 2000 }
      ]
    },
    {
      employee_id: 'EMP004',
      total_consumed: 350,
      total_limit: 1500,
      categories: [
        { category: 'Optical', consumed: 350, limit: 1500 }
      ]
    },
    {
      employee_id: 'EMP002',
      total_consumed: 240,
      total_limit: 3000,
      categories: [
        { category: 'Physical therapy', consumed: 240, limit: 3000 }
      ]
    }
  ];

  companyDocuments = [
    { id: 1, name: 'Leave and Remote Work Policy', category: 'Policy', file_type: 'pdf', uploaded_at: getPastDate(2, 10), drive_file_id: 'mock-doc-1' },
    { id: 2, name: 'Employee Handbook 2026', category: 'Handbook', file_type: 'pdf', uploaded_at: getPastDate(1, 15), drive_file_id: 'mock-doc-2' },
    { id: 3, name: 'Medical Insurance Claim Form', category: 'Form', file_type: 'pdf', uploaded_at: getPastDate(0, 1), drive_file_id: 'mock-doc-3' },
    { id: 4, name: 'Office Access Guidelines', category: 'General', file_type: 'pdf', uploaded_at: getPastDate(0, 12), drive_file_id: 'mock-doc-4' }
  ];

  const adminUser = employees[0];
  fillAccountIdentity('admin', { name: adminUser.name, role: adminUser.role });

  renderAdminPortal();
  if (typeof renderCompanyDocumentsAdmin === 'function') renderCompanyDocumentsAdmin();
  initCharts();
}

function initMockEmployeeData(){
  const today = new Date();
  const getPastDate = (monthsAgo, day = 15) => {
    const d = new Date(today.getFullYear(), today.getMonth() - monthsAgo, day);
    return d.toISOString().slice(0, 10);
  };
  const getFutureDate = (daysAhead) => {
    const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() + daysAhead);
    return d.toISOString().slice(0, 10);
  };

  currentLoggedInEmployee = {
    id: 'EMP001',
    name: 'Sarah Connor',
    email: 'sarah@voyance.com',
    role: 'Engineering Lead',
    department: 'Engineering',
    status: 'Active',
    hireDate: '2023-01-15',
    salary: 12500,
    internalSalaryUsd: 5000,
    externalSalaryUsd: 7500,
    vacTotal: 21,
    vacUsed: 8,
    nextRaise: getFutureDate(45),
    phone: '+1 555-0101',
    annualLeaveBalance: 13,
    annualLeaveTotal: 21,
    salaryHistory: [
      { date: '2023-01-15', salary: 11000, newInternal: 4500, newExternal: 6500, prevInternal: 0, prevExternal: 0, reason: 'Hire package' },
      { date: '2024-01-15', salary: 12500, pct: '+13.6%', newInternal: 5000, newExternal: 7500, prevInternal: 4500, prevExternal: 6500, reason: 'Annual performance raise' }
    ]
  };
  window.LOGGED_IN_EMPLOYEE_ID = currentLoggedInEmployee.id;

  empVacationHistory = [
    { id: 'REQ-101', type: 'Vacation', status: 'Approved', startDate: getPastDate(0, 2), endDate: getPastDate(0, 6), days: 5 },
    { id: 'REQ-105', type: 'Vacation', status: 'Approved', startDate: getPastDate(2, 14), endDate: getPastDate(2, 16), days: 3 }
  ];

  insuranceCategories = [
    { id: 1, name: 'Dental', annual_limit: 2000 },
    { id: 2, name: 'Optical', annual_limit: 1500 },
    { id: 3, name: 'Physical therapy', annual_limit: 3000 }
  ];
  insuranceConsumption = [{
    employee_id: 'EMP001',
    total_consumed: 180,
    total_limit: 6500,
    categories: [
      { category: 'Dental', consumed: 180, limit: 2000 },
      { category: 'Optical', consumed: 0, limit: 1500 },
      { category: 'Physical therapy', consumed: 0, limit: 3000 }
    ]
  }];

  empInsuranceHistory = [
    { id: 'CLM-201', category: 'Dental', service: 'Dental Routine Checkup', amount: 180, status: 'Pending', date: getPastDate(0, 7) }
  ];

  companyDocuments = [
    { id: 1, name: 'Leave and Remote Work Policy', category: 'Policy', file_type: 'pdf', uploaded_at: getPastDate(2, 10), drive_file_id: 'mock-doc-1' },
    { id: 2, name: 'Employee Handbook 2026', category: 'Handbook', file_type: 'pdf', uploaded_at: getPastDate(1, 15), drive_file_id: 'mock-doc-2' },
    { id: 3, name: 'Medical Insurance Claim Form', category: 'Form', file_type: 'pdf', uploaded_at: getPastDate(0, 1), drive_file_id: 'mock-doc-3' },
    { id: 4, name: 'Office Access Guidelines', category: 'General', file_type: 'pdf', uploaded_at: getPastDate(0, 12), drive_file_id: 'mock-doc-4' }
  ];

  fillAccountIdentity('emp', { name: currentLoggedInEmployee.name, role: currentLoggedInEmployee.role, department: currentLoggedInEmployee.department });

  renderEmployeePortal();
  if (typeof renderCompanyDocumentsEmployee === 'function') renderCompanyDocumentsEmployee();
  initCharts();
}

// On page load, the session itself lives only in an HttpOnly cookie set
// by the backend (see be/main.py: /api/auth/google, /api/auth/logout).
// The frontend never stores or reads the token directly - it just asks
// the backend "who am I?" via /api/auth/me, which succeeds if the
// browser's cookie is still valid and fails (401) otherwise. This
// replaces the previous localStorage + manually-mirrored-cookie flow
// (see docs/analysis/security-analysis-plan.md, Phase 1 - SEC-04).
async function bootstrapAppFromSession(){
  const urlParams = new URLSearchParams(window.location.search);
  const mockParam = (urlParams.get('mock') || '').toLowerCase();
  if (mockParam) {
    if (mockParam === 'admin' || mockParam === 'super_admin') {
      SessionInfo.set({ portal: 'admin', roles: ['Super-Admin'], employee_id: 1, name: 'Sarah Connor', permissions: MOCK_PERMISSIONS_ALL });
      hideAppLoader();
      document.getElementById('login-screen').style.display = 'none';
      document.getElementById('loginThemeToggle').style.display = 'none';
      document.getElementById('admin-app').classList.add('active');
      currentPortal = 'admin';
      initMockAdminData();
      if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
      if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
      if (window.Router) Router.boot();
      return;
    } else if (mockParam === 'hr' || mockParam === 'hr_admin') {
      SessionInfo.set({ portal: 'admin', roles: ['HR-Admin'], employee_id: 1, name: 'Sarah Connor', permissions: MOCK_PERMISSIONS_HR });
      hideAppLoader();
      document.getElementById('login-screen').style.display = 'none';
      document.getElementById('loginThemeToggle').style.display = 'none';
      document.getElementById('admin-app').classList.add('active');
      currentPortal = 'admin';
      initMockAdminData();
      if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
      if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
      if (window.Router) Router.boot();
      return;
    } else if (mockParam === 'finance' || mockParam === 'financial_admin') {
      SessionInfo.set({ portal: 'admin', roles: ['Financial-Admin'], employee_id: 1, name: 'Sarah Connor', permissions: MOCK_PERMISSIONS_FINANCE });
      hideAppLoader();
      document.getElementById('login-screen').style.display = 'none';
      document.getElementById('loginThemeToggle').style.display = 'none';
      document.getElementById('admin-app').classList.add('active');
      currentPortal = 'admin';
      initMockAdminData();
      if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
      if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
      if (window.Router) Router.boot();
      return;
    } else if (mockParam === 'payroll' || mockParam === 'payroll_maker') {
      SessionInfo.set({ portal: 'admin', roles: ['Payroll-Maker'], employee_id: 1, name: 'Sarah Connor', permissions: MOCK_PERMISSIONS_PAYROLL });
      hideAppLoader();
      document.getElementById('login-screen').style.display = 'none';
      document.getElementById('loginThemeToggle').style.display = 'none';
      document.getElementById('admin-app').classList.add('active');
      currentPortal = 'admin';
      initMockAdminData();
      if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
      if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
      if (window.Router) Router.boot();
      return;
    } else if (/^home([0-3]|3down)$/.test(mockParam)) {
      // SIGN-6c mock: the home page with 0 to 3 apps (home0: link off, no cards; home3: HRFlow with every area).
      // The mock always shows the page, also for one app, which a real sign-in opens directly.
      // SIGN-6e: home3 shows what waits on the HRFlow cards; home3down has a Payroll card that cannot be checked.
      const n = Number(mockParam.charAt(4));
      if (n === 3) {
        HomePage.setMockWaiting({
          finance: { state: 'ok', items: [] },
          payroll: mockParam === 'home3down' ? { state: 'failed', items: [] } : { state: 'ok', items: [{ id: 'payroll_runs_to_approve', count: 1 }] },
          hr: { state: 'ok', items: [{ id: 'requests_to_approve', count: 3 }] },
          system: { state: 'ok', items: [] },
        });
      }
      const apps = [
        { id: 'desk', name: 'Support Desk', url: 'https://support.demo.localhost/desk' },
        { id: 'contracts', name: 'Contracts', url: 'https://support.demo.localhost/contracts' },
      ].slice(0, n === 0 ? 0 : Math.min(n, 2)).reverse();
      hideAppLoader();
      document.getElementById('login-screen').style.display = 'none';
      document.getElementById('loginThemeToggle').style.display = 'none';
      if (n === 3) {
        const mock = { portal: 'admin', roles: ['Super-Admin'], employee_id: 1, name: 'Sarah Connor', permissions: MOCK_PERMISSIONS_ALL,
          apps: [{ id: 'hrflow', name: 'HRFlow', url: null }, ...apps], hrflow_areas: ['finance', 'hr', 'payroll', 'system'], landing: 'home' };
        SessionInfo.set(mock);
        HomePage.setSession(mock);
        document.getElementById('admin-app').classList.add('active');
        currentPortal = 'admin';
        initMockAdminData();
        if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
        if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
        if (window.Router) Router.boot();
      } else {
        const perms = n === 0 ? ['desk.ticket.read', 'contracts.agreement.read'] : MOCK_PERMISSIONS_APPS;
        const mock = { portal: 'employee', roles: [], employee_id: null, name: 'Dana Field', permissions: perms,
          apps, hrflow_areas: [], landing: 'home' };
        SessionInfo.set(mock);
        HomePage.setSession(mock);
        HomePage.show({ appsOnly: true });
      }
      return;
    } else if (mockParam === 'employee' || mockParam === 'employee_apps') {
      // SIGN-6d mock: employee_apps is the employee who also has Contracts and Support Desk (side-menu links).
      const mock = { portal: 'employee', roles: [], employee_id: 2, name: 'John Doe', permissions: MOCK_PERMISSIONS_EMPLOYEE };
      if (mockParam === 'employee_apps') {
        Object.assign(mock, { permissions: [...MOCK_PERMISSIONS_EMPLOYEE, ...MOCK_PERMISSIONS_APPS], apps: [
          { id: 'hrflow', name: 'HRFlow', url: null },
          { id: 'contracts', name: 'Contracts', url: 'https://support.demo.localhost/contracts/' },
          { id: 'desk', name: 'Support Desk', url: 'https://support.demo.localhost/desk/' },
        ], hrflow_areas: [], landing: 'portal' });
      }
      SessionInfo.set(mock);
      hideAppLoader();
      document.getElementById('login-screen').style.display = 'none';
      document.getElementById('loginThemeToggle').style.display = 'none';
      document.getElementById('employee-app').classList.add('active');
      currentPortal = 'employee';
      initMockEmployeeData();
      if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
      if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
      if (window.Router) Router.boot();
      return;
    }
  }

  showAppLoader('Reconnecting to HRFlow', 'Loading your data...');
  const session = await Api.restoreSession();
  if(!session){
    hideAppLoader();
    document.getElementById('login-screen').style.display = 'flex';
    document.getElementById('loginThemeToggle').style.display = 'flex';
    initGoogleSignIn('googleSignInButton', handleLoginSuccess, handleLoginError);
    return;
  }
  document.getElementById('login-screen').style.display = 'none';
  document.getElementById('loginThemeToggle').style.display = 'none';
  document.getElementById('loginErr').style.display = 'none';
  if (openAppsOnlyLanding(session) || openHomeFirst(session)) return;
  try{
    const portal = session.portal || 'employee';
    if(portal === 'admin'){
      currentPortal = 'admin';
      document.getElementById('admin-app').classList.add('active');
      if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
      if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
      await loadAdminData();
    } else {
      currentPortal = 'employee';
      document.getElementById('employee-app').classList.add('active');
      if (window.AdminNav && typeof window.AdminNav.syncModuleVisibility === 'function') window.AdminNav.syncModuleVisibility();
      if (typeof updateFinanceNavVisibility === 'function') updateFinanceNavVisibility();
      await loadEmployeeData();
    }
  } catch(err){
    toast(err.message, 'fa-solid fa-triangle-exclamation');
    await Api.logout();
    document.getElementById('admin-app').classList.remove('active');
    document.getElementById('employee-app').classList.remove('active');
    document.getElementById('login-screen').style.display = 'flex';
    document.getElementById('loginThemeToggle').style.display = 'flex';
    initGoogleSignIn('googleSignInButton', handleLoginSuccess, handleLoginError);
    hideAppLoader();
    return;
  }
  try { initCharts(); } catch(chartErr){ console.error('Chart init failed:', chartErr); }
  hideAppLoader();
  if (window.Router) await Router.boot();
}

window.addEventListener('DOMContentLoaded', () => { applySavedSidebarCollapse(); bootstrapAppFromSession(); });

// Quiet inline notice on the login card; shown only after an in-page session expiry.
function setLoginNotice(visible){
  const el = document.getElementById('loginNotice');
  if (el) el.hidden = !visible;
}

// SIGN-4b, with the platform link on: the signed-out screens of the round-0 mocks (SignedOutHome, SignedOutAll).
const SIGNED_OUT = {
  here: { title: 'You are signed out', text: 'You are signed out of HRFlow, Contracts and Support Desk in this browser.' },
  everywhere: { title: 'You are signed out everywhere', text: 'Every browser and every app. Your API tokens still work.' },
};

// "Sign out everywhere" shows only when the server offers it (the platform link is on).
window.addEventListener('hrflow:session-changed', () => {
  const show = typeof SessionInfo !== 'undefined' && SessionInfo.canSignOutEverywhere();
  document.querySelectorAll('[data-sign-out-everywhere]').forEach(el => { el.style.display = show ? '' : 'none'; });
});

async function logout(){
  if (!SessionInfo.canSignOutEverywhere()) {
    // The platform link is off: exactly as before SIGN-4b.
    setLoginNotice(false);
    await Api.logout();
    leaveApp();
    showLoginScreen();
    return;
  }
  await signOutLinked(() => Api.logoutLinked(), 'here', 'Sign-out did not finish. Try again.');
}

// SIGN-4b: asks first, then ends every session of the person. On failure the person stays signed in.
async function logoutEverywhere(){
  const answer = await FinanceCommand.confirmAction({
    title: 'Sign out everywhere?',
    subtitle: 'Every browser and phone, in every app.',
    consequence: 'Use this if you lost a device or used a shared computer. API tokens are not cancelled.',
    actionLabel: 'Sign out everywhere',
    icon: 'fa-solid fa-laptop',
    severity: 'warning',
  });
  if (!answer.confirmed) return;
  await signOutLinked(() => Api.logoutEverywhere(), 'everywhere', 'Sign-out everywhere did not finish. Try again.');
}

// The signed-out screen only after the server confirmed it. A session that had already ended goes to the
// session-expired login screen (the request's 401 does that); any other failure keeps the person signed in.
async function signOutLinked(request, kind, failed){
  try {
    await request();
  } catch (err) {
    if (!SessionInfo.isKnown()) return; // 401: the session-expired screen is shown
    toast(failed, 'fa-solid fa-triangle-exclamation');
    return;
  }
  leaveApp();
  showSignedOutScreen(kind);
}

function leaveApp(){
  employees = []; requests = []; requestsOnly = false; insuranceClaims = []; empVacationHistory = []; empInsuranceHistory = []; currentLoggedInEmployee = null;
  insuranceCategories = []; insuranceConsumption = [];
  if (window.AdminNav) AdminNav.resetMemory();
  document.getElementById('admin-app').classList.remove('active');
  document.getElementById('employee-app').classList.remove('active');
  if (window.HomePage) HomePage.reset();
  hideAppLoader();
}

function showLoginScreen(){
  hideSignedOutScreen();
  document.getElementById('login-screen').style.display = 'flex';
  document.getElementById('loginThemeToggle').style.display = 'flex';
  document.getElementById('loginErr').style.display = 'none';
}

function showSignedOutScreen(kind){
  const copy = SIGNED_OUT[kind];
  document.getElementById('login-screen').style.display = 'none';
  document.getElementById('loginThemeToggle').style.display = 'none';
  document.getElementById('signedOutTitle').textContent = copy.title;
  document.getElementById('signedOutText').textContent = copy.text;
  const screen = document.getElementById('signed-out-screen');
  screen.dataset.kind = kind;
  screen.hidden = false;
  document.getElementById('signedOutTitle').focus();
}

function hideSignedOutScreen(){
  const screen = document.getElementById('signed-out-screen');
  if (screen) screen.hidden = true;
}

// Listens for the 'hrflow:session-expired' event dispatched by
// forceSessionExpiredLogout() in api.js when an authenticated request
// comes back 401. Since the session lives in an HttpOnly cookie (not
// localStorage), there is nothing for this handler to clear directly -
// the backend's /api/auth/logout (called by Api.logout() elsewhere, or
// simply the expired cookie itself) is what actually invalidates the
// session. This handler's job is purely to reset in-memory state and
// return the user to the Sign-In screen without a hard reload.
window.addEventListener('hrflow:session-expired', (e) => {
  e.preventDefault();
  employees = []; requests = []; requestsOnly = false; insuranceClaims = []; empVacationHistory = []; empInsuranceHistory = []; currentLoggedInEmployee = null;
  insuranceCategories = []; insuranceConsumption = [];
  if (window.AdminNav) AdminNav.resetMemory();
  document.getElementById('admin-app').classList.remove('active');
  document.getElementById('employee-app').classList.remove('active');
  if (window.HomePage) HomePage.reset();
  hideAppLoader();
  hideSignedOutScreen();
  document.getElementById('login-screen').style.display = 'flex';
  document.getElementById('loginThemeToggle').style.display = 'flex';
  document.getElementById('loginErr').style.display = 'none';
  setLoginNotice(true);
  initGoogleSignIn('googleSignInButton', handleLoginSuccess, handleLoginError);
});
