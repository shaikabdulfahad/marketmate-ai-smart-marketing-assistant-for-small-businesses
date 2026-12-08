'use strict';

const $ = (selector, root = document) => root.querySelector(selector);
const contentRoot = $('#content');
const modalRoot = $('#modalRoot');
const authRoot = $('#authRoot');
const AUTH_SESSION_KEY = 'marketmate.auth.session';
let board = null;
let apiConfig = { mode: 'local' };
let authSession = loadAuthSession();
let demoMode = false;
let activePage = 'overview';
let calendarDate = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
let studioOutput = null;
let audienceOutput = null;
let offerOutput = null;
let audienceCtx = {};
let searchTimer = null;
let studioContext = null;
let modalTrigger = null;

const pageNames = {
  overview: 'Overview', campaigns: 'Campaigns', planner: 'Campaign planner',
  studio: 'Content studio', products: 'Products & services',
  audiences: 'Audiences & offers', analytics: 'Analytics',
  'business-plan': 'Business plan', settings: 'Business profile'
};

function escapeHtml(value = '') {
  return String(value).replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[char]);
}
function number(value) { return new Intl.NumberFormat('en-US').format(Number(value) || 0); }
function dollars(value, decimals = 0) {
  const options = { style: 'currency', currency: board?.business?.currency || 'USD', maximumFractionDigits: decimals, minimumFractionDigits: decimals };
  try { return new Intl.NumberFormat('en-US', options).format(Number(value) || 0); }
  catch { return new Intl.NumberFormat('en-US', { ...options, currency: 'USD' }).format(Number(value) || 0); }
}
function localDate(value, options = { month: 'short', day: 'numeric' }) {
  if (!value) return 'Not set';
  const date = new Date(`${value}T12:00:00`);
  return Number.isNaN(date.getTime()) ? 'Not set' : date.toLocaleDateString('en-US', options);
}
function dateIso(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}
function shiftIso(days) { const date = new Date(); date.setDate(date.getDate() + days); return dateIso(date); }
function icon(id) { return `<svg aria-hidden="true"><use href="#i-${id}"/></svg>`; }
function statusTag(status = 'draft') { return `<span class="status ${escapeHtml(status)}">${escapeHtml(status[0].toUpperCase() + status.slice(1))}</span>`; }
function showToast(message, error = false) {
  const root = $('#toastRoot');
  root.innerHTML = `<div class="toast ${error ? 'error' : ''}" role="status">${escapeHtml(message)}</div>`;
  window.setTimeout(() => { root.innerHTML = ''; }, 3000);
}
function loadAuthSession() {
  const raw = sessionStorage.getItem(AUTH_SESSION_KEY);
  if (!raw) return null;
  try { return JSON.parse(raw); }
  catch { sessionStorage.removeItem(AUTH_SESSION_KEY); return null; }
}
function saveAuthSession(session) {
  authSession = session;
  sessionStorage.setItem(AUTH_SESSION_KEY, JSON.stringify(session));
}
function clearAuthSession() {
  authSession = null;
  sessionStorage.removeItem(AUTH_SESSION_KEY);
}
function authHeaders() {
  return apiConfig.mode === 'supabase' && authSession?.access_token
    ? { Authorization: `Bearer ${authSession.access_token}` }
    : {};
}
async function supabaseAuth(path, payload, accessToken = '') {
  const headers = { apikey: apiConfig.supabaseAnonKey, 'Content-Type': 'application/json' };
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  const response = await fetch(`${apiConfig.supabaseUrl}/auth/v1/${path}`, {
    method: 'POST', headers, body: JSON.stringify(payload)
  });
  const text = await response.text();
  const data = text ? JSON.parse(text) : {};
  if (!response.ok) throw new Error(data.msg || data.message || data.error_description || 'Authentication failed.');
  return data;
}
async function refreshAuthSession() {
  if (!authSession?.refresh_token) return false;
  const session = await supabaseAuth('token?grant_type=refresh_token', { refresh_token: authSession.refresh_token });
  if (!session.access_token || !session.refresh_token) return false;
  saveAuthSession(session);
  return true;
}
async function fetchApi(path, options = {}, retryAuth = true) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}), ...authHeaders() };
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401 && apiConfig.mode === 'supabase' && authSession) {
    if (retryAuth) {
      try {
        if (await refreshAuthSession()) return fetchApi(path, options, false);
      } catch (error) {
        showAuthScreen('Could not refresh your session. Check your connection and sign in again.');
        throw error;
      }
    }
    clearAuthSession();
    showAuthScreen('Your session expired. Please sign in again.');
  }
  return response;
}
async function request(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase();
  if (demoMode && method !== 'GET' && path !== '/api/demo/generate') {
    throw new Error('This sample workspace is read-only. Sign in to save your own changes.');
  }
  const response = await fetchApi(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'The request could not be completed.');
  return data;
}
async function refreshBoard() {
  board = await request(demoMode ? '/api/demo/board' : '/api/board');
  $('#app').classList.remove('hidden');
  authRoot.classList.add('hidden');
  document.body.classList.remove('auth-mode');
  document.querySelector('.skip-link').hidden = false;
  document.body.classList.toggle('onboarding', !board.business && apiConfig.mode === 'supabase');
  const accountButton = $('#logoutButton');
  accountButton.classList.toggle('hidden', apiConfig.mode !== 'supabase');
  accountButton.textContent = demoMode ? 'Sign in to save' : 'Sign out';
  audienceOutput = null; offerOutput = null;
  const name = board.business?.name || 'Your business';
  $('#sidebarBusiness').textContent = name;
  $('#businessAvatar').textContent = name.trim().charAt(0).toUpperCase() || 'B';
  const indicator = $('#aiIndicator');
  indicator.innerHTML = `<i></i> ${board.aiConfigured ? 'Gemini + rules' : 'Smart rules'}`;
  render();
}
function showAuthScreen(message = '') {
  document.body.classList.remove('onboarding');
  document.body.classList.add('auth-mode');
  document.querySelector('.skip-link').hidden = true;
  $('#app').classList.add('hidden');
  authRoot.classList.remove('hidden');
  authRoot.innerHTML = `<main class="panel auth-card"><div class="brand-mark">M</div><p class="eyebrow">MarketMate AI</p><h1>Your marketing workspace</h1><p>Sign in or create an account to keep your business data private to you.</p><form id="authForm"><div class="field"><label for="authEmail">Email</label><input id="authEmail" name="email" type="email" autocomplete="email" required></div><div class="field"><label for="authPassword">Password</label><input id="authPassword" name="password" type="password" autocomplete="current-password" minlength="8" required></div><div class="auth-actions"><button class="button button-primary" type="submit" name="mode" value="signin">Sign in</button><button class="button button-secondary" type="submit" name="mode" value="signup">Create account</button></div><p class="notice-box" id="authMessage" role="status" ${message ? '' : 'hidden'}>${escapeHtml(message)}</p></form>${demoMode ? '<button class="button button-secondary auth-back" type="button" data-action="back-to-demo">Back to sample workspace</button>' : ''}<p class="field-hint">Use a unique password. Supabase handles account credentials; MarketMate never stores your password.</p></main>`;
  const heading = $('#authRoot h1');
  heading.tabIndex = -1;
  heading.focus();
}
function showSupabaseSetupScreen() {
  document.body.classList.add('auth-mode');
  document.querySelector('.skip-link').hidden = true;
  $('#app').classList.add('hidden');
  authRoot.classList.remove('hidden');
  authRoot.innerHTML = `<main class="panel auth-card"><div class="brand-mark">M</div><p class="eyebrow">Deployment setup</p><h1>Account storage is not configured</h1><p>This deployment requires Supabase Auth and Postgres. Add <code>SUPABASE_URL</code> and <code>SUPABASE_PUBLISHABLE_KEY</code> (or legacy <code>SUPABASE_ANON_KEY</code>) to the Vercel environment, apply the database migration, then redeploy.</p></main>`;
  const heading = $('#authRoot h1');
  heading.tabIndex = -1;
  heading.focus();
}
function consumeAuthRedirect() {
  const params = new URLSearchParams(window.location.hash.slice(1));
  const accessToken = params.get('access_token');
  const refreshToken = params.get('refresh_token');
  if (!accessToken || !refreshToken) return;
  saveAuthSession({
    access_token: accessToken,
    refresh_token: refreshToken,
    expires_in: Number(params.get('expires_in')) || 3600,
    token_type: params.get('token_type') || 'bearer'
  });
  history.replaceState(null, document.title, `${location.pathname}${location.search}`);
}
function onboardingPage() {
  return `${pageHead('A fresh start', 'Set up your business', 'Your account is private to you. Add the details that will shape your marketing suggestions.')}
    <section class="panel form-panel"><form id="onboardingForm"><div class="field"><label for="onboardingName">Business name *</label><input id="onboardingName" name="name" required maxlength="80" autocomplete="organization"></div><div class="field-grid"><div class="field"><label for="onboardingCategory">Business type</label><input id="onboardingCategory" name="category" maxlength="80" placeholder="Cafe, retail, services"></div><div class="field"><label for="onboardingLocation">Location</label><input id="onboardingLocation" name="location" maxlength="80" placeholder="City or neighborhood"></div><div class="field full"><label for="onboardingDescription">What do you offer?</label><textarea id="onboardingDescription" name="description" maxlength="500"></textarea></div><div class="field full"><label for="onboardingGoal">Current marketing priority</label><select id="onboardingGoal" name="goal">${['Drive in-store visits', 'Promote a new product', 'Increase online orders', 'Grow repeat purchases', 'Build awareness', 'Collect inquiries'].map(goal => `<option>${goal}</option>`).join('')}</select></div><div class="field"><label for="onboardingChannels">Main channels</label><input id="onboardingChannels" name="channels" maxlength="120" placeholder="Instagram, email"></div><div class="field"><label for="onboardingVoice">Brand voice</label><input id="onboardingVoice" name="voice" maxlength="80" placeholder="Warm and friendly"></div><div class="field"><label for="onboardingMonthlyGoal">Monthly reach target</label><input id="onboardingMonthlyGoal" name="monthly_goal" type="number" min="1" value="5000"></div><div class="field"><label for="onboardingCurrency">Currency</label><select id="onboardingCurrency" name="currency">${['USD', 'CAD', 'GBP', 'EUR', 'AUD', 'INR'].map(currency => `<option>${currency}</option>`).join('')}</select></div></div><button class="button button-primary" type="submit">Create my workspace</button></form></section>`;
}
function closeMobileNav() {
  $('#sidebar').classList.remove('is-open');
  $('.nav-backdrop').classList.add('hidden');
  $('.mobile-menu')?.setAttribute('aria-expanded', 'false');
}
function navigate(page) {
  activePage = pageNames[page] ? page : 'overview';
  document.querySelectorAll('.nav [data-page]').forEach(button => {
    const current = button.dataset.page === activePage;
    button.classList.toggle('active', current);
    if (current) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current');
  });
  $('#breadcrumbTitle').textContent = pageNames[activePage];
  closeMobileNav();
  render();
  const heading = $('#content h1');
  if (heading) { heading.tabIndex = -1; heading.focus({ preventScroll: true }); }
}
function kpi(label, value, foot, tint = '') {
  return `<article class="panel kpi ${tint}"><div class="kpi-label">${label}</div><div class="kpi-value">${value}</div><div class="kpi-foot">${foot}</div></article>`;
}
function pageHead(eyebrow, title, description, action = '') {
  return `<div class="page-head"><div><div class="eyebrow">${eyebrow}</div><h1>${title}</h1><p>${description}</p></div>${action}</div>`;
}
function campaignRows(campaigns) {
  if (!campaigns.length) return `<tr><td colspan="5"><div class="empty"><strong>No campaigns match this view</strong>Plan a campaign to put your next idea in motion.</div></td></tr>`;
  return campaigns.map(c => `<tr>
    <td><button class="text-link campaign-name" data-action="view-campaign" data-id="${c.id}">${escapeHtml(c.name)}</button><div class="subline">${escapeHtml(c.channel)} · ${escapeHtml(c.product_name || 'No product')}</div></td>
    <td>${localDate(c.start_date)} – ${localDate(c.end_date)}</td><td>${statusTag(c.status)}</td>
    <td>${c.reach ? number(c.reach) : '—'}</td><td><button class="small-action" data-action="view-campaign" data-id="${c.id}" aria-label="Open ${escapeHtml(c.name)}">•••</button></td>
  </tr>`).join('');
}
function sum(key) { return board.campaigns.reduce((total, campaign) => total + (Number(campaign[key]) || 0), 0); }
function greetingWord() {
  const hour = new Date().getHours();
  return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
}
function overviewPage() {
  const active = board.campaigns.filter(c => ['active', 'planned'].includes(c.status));
  const reach = sum('reach');
  const goal = Number(board.business.monthly_goal) || 5000;
  const progress = Math.min(100, Math.round((reach / goal) * 100));
  const measured = board.campaigns.filter(c => c.reach > 0);
  const best = measured.slice().sort((a, b) => b.clicks / Math.max(b.reach, 1) - a.clicks / Math.max(a.reach, 1))[0];
  const signal = board.insights.findings[0] || { title: 'Start with one clear campaign', detail: 'Choose one product and one outcome.', action: 'After your campaign, record results to get a grounded next step.' };
  const greeting = (board.business.name || 'there').split(/[ &]/)[0];
  return `${pageHead(new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' }), `${greetingWord()}, ${escapeHtml(greeting)}.`, 'Your small-business marketing, all in one place.', '<button class="button button-primary" data-action="new-campaign"><span class="plus">+</span> Plan a campaign</button>')}
    <div class="grid kpis">
      ${kpi('People reached', number(reach), '<em>Across recorded campaigns</em>')}
      ${kpi('Customer actions', number(sum('orders')), '<em>Orders entered</em>', 'coral')}
      ${kpi('Campaigns in motion', active.length, `${board.campaigns.filter(c => c.status === 'active').length} active · ${board.campaigns.filter(c => c.status === 'planned').length} upcoming`, 'gold')}
      ${kpi('Recorded spend', dollars(sum('spend')), 'Manually entered results', 'blue')}
    </div>
    <div class="grid dashboard-grid">
      <section class="panel"><div class="panel-head"><div><h2>Campaigns in motion</h2><p>Active and upcoming promotions</p></div><button class="text-link" data-page="campaigns">All campaigns →</button></div><div class="table-wrap"><table class="campaign-table"><thead><tr><th>Campaign</th><th>Dates</th><th>Status</th><th>Reach</th><th></th></tr></thead><tbody>${campaignRows(active.slice(0, 5))}</tbody></table></div></section>
      <div class="side-stack">
        <section class="panel goal-card"><div class="goal-top"><div><h2>Monthly reach goal</h2><p>Keep one clear target in view.</p></div><button class="text-link" data-page="settings">Edit</button></div><div class="progress-track"><div class="progress-fill" style="width:${progress}%"></div></div><div class="goal-meta"><span>${number(reach)} reached</span><strong>${progress}%</strong></div><div class="goal-row"><span>Monthly target</span><strong>${number(goal)}</strong></div><button class="button button-secondary" data-page="analytics">Review results</button></section>
        <section class="insight-card"><div class="insight-label"><span class="spark">${icon('spark')}</span> A useful signal</div><h3>${escapeHtml(signal.title)}</h3><p>${escapeHtml(signal.detail)} ${escapeHtml(signal.action)}</p></section>
      </div>
    </div><p class="notice">Results are manually entered. Audience and campaign suggestions are hypotheses, not guarantees.</p>`;
}
function campaignsPage() {
  const search = ($('#campaignSearch')?.value || '').toLowerCase();
  const filter = $('#campaignFilter')?.value || 'all';
  const campaigns = board.campaigns.filter(c => (filter === 'all' || c.status === filter) && (!search || `${c.name} ${c.product_name} ${c.channel}`.toLowerCase().includes(search)));
  return `${pageHead('Plan, review, repeat', 'Campaigns', 'Organize every promotion from the first idea to the final result.', '<button class="button button-primary" data-action="new-campaign"><span class="plus">+</span> New campaign</button>')}
    <div class="toolbar"><input class="search" id="campaignSearch" type="search" placeholder="Search campaigns or products" aria-label="Search campaigns" value="${escapeHtml(search)}"><select class="select" id="campaignFilter" aria-label="Filter campaigns"><option value="all" ${filter === 'all' ? 'selected' : ''}>All statuses</option>${['draft', 'planned', 'active', 'completed'].map(status => `<option value="${status}" ${filter === status ? 'selected' : ''}>${status[0].toUpperCase() + status.slice(1)}</option>`).join('')}</select><span class="toolbar-spacer"></span><button class="button button-secondary" data-action="export">${icon('download')} Export CSV</button></div>
    <section class="panel"><div class="table-wrap"><table class="campaign-table"><thead><tr><th>Campaign</th><th>Dates</th><th>Status</th><th>Reach</th><th></th></tr></thead><tbody>${campaignRows(campaigns)}</tbody></table></div></section><p class="notice">${campaigns.length} campaign${campaigns.length === 1 ? '' : 's'} saved in your local project database.</p>`;
}
function plannerPage() {
  const year = calendarDate.getFullYear(), month = calendarDate.getMonth();
  const first = new Date(year, month, 1), start = new Date(year, month, 1 - first.getDay());
  let days = '';
  for (let i = 0; i < 42; i++) {
    const day = new Date(start); day.setDate(start.getDate() + i);
    const iso = dateIso(day), inside = day.getMonth() === month;
    const events = board.campaigns.filter(c => c.start_date <= iso && c.end_date >= iso);
    days += `<div class="day ${inside ? '' : 'muted-day'} ${iso === dateIso(new Date()) ? 'today' : ''}"><div class="day-num">${day.getDate()}</div>${events.slice(0, 2).map(c => `<button class="cal-event ${escapeHtml(c.status)}" data-action="view-campaign" data-id="${c.id}" title="${escapeHtml(c.name)}">${escapeHtml(c.name)}</button>`).join('')}${events.length > 2 ? `<small>+${events.length - 2} more</small>` : ''}</div>`;
  }
  return `${pageHead('Campaign schedule', 'Planner', 'See what is coming up and make room for the right moments.', '<button class="button button-primary" data-action="new-campaign"><span class="plus">+</span> Plan a campaign</button>')}
    <section class="panel calendar-panel"><div class="calendar-top"><strong class="month-label">${calendarDate.toLocaleDateString('en-US', { month: 'long', year: 'numeric' })}</strong><div class="calendar-controls"><button class="icon-button" data-action="month-back" aria-label="Previous month">‹</button><button class="button button-secondary" data-action="month-today">Today</button><button class="icon-button" data-action="month-forward" aria-label="Next month">›</button></div></div><div class="calendar-grid">${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map(d => `<div class="weekday">${d}</div>`).join('')}${days}</div><div class="calendar-legend"><span><i class="legend-dot"></i>Active</span><span><i class="legend-dot planned"></i>Planned</span><span><i class="legend-dot completed"></i>Completed</span></div></section>`;
}
function productsPage() {
  const products = board.products;
  const cards = products.length ? products.map(p => {
    const margin = Number(p.price) - Number(p.cost);
    return `<article class="panel product-card"><div class="product-top"><div><h3>${escapeHtml(p.name)}</h3><p>${escapeHtml(p.description || 'Add a description to help tailor content.')}</p></div><div class="card-actions"><span class="product-category">${escapeHtml(p.category || 'Product')}</span><button class="small-action" data-action="edit-product" data-id="${p.id}" aria-label="Edit ${escapeHtml(p.name)}">Edit</button><button class="small-action" data-action="delete-product" data-id="${p.id}" aria-label="Delete ${escapeHtml(p.name)}">×</button></div></div><div class="product-price"><strong>${dollars(p.price, 2)}</strong><span class="product-margin">${Number(p.cost) ? `${dollars(margin, 2)} estimated unit margin` : 'Add cost to estimate margin'}</span></div>${p.differentiator ? `<div class="subline">${escapeHtml(p.differentiator)}</div>` : ''}</article>`;
  }).join('') : '<div class="panel empty"><strong>No products yet</strong>Add a product or service to use it in campaigns.</div>';
  return `${pageHead('Your offer, clearly described', 'Products & services', 'Manage the details that make content and campaign suggestions useful.', '<button class="button button-primary" data-action="new-product"><span class="plus">+</span> Add product</button>')}<div class="card-grid">${cards}</div><p class="notice">Costs and margin estimates are private business inputs. Review every offer idea against your real costs.</p>`;
}
function studioPage() {
  const output = studioOutput;
  return `${pageHead('Make your next post easier', 'Content studio', 'Generate editable copy using your business, product, audience, and channel context.', '')}
    <div class="studio-layout"><form class="panel form-panel" id="studioForm"><h2>Set the context</h2><p>Give the assistant a few useful details.</p><div class="field"><label for="studioProduct">Product or service</label><select name="product_id" id="studioProduct" required>${board.products.map(p => `<option value="${p.id}" ${studioContext?.product_id == p.id ? 'selected' : ''}>${escapeHtml(p.name)}</option>`).join('')}</select></div><div class="field"><label for="studioChannel">Channel</label><select name="channel" id="studioChannel">${['Instagram', 'Facebook', 'WhatsApp', 'Email', 'In store'].map(x => `<option ${studioContext?.channel === x ? 'selected' : ''}>${x}</option>`).join('')}</select></div><div class="field"><label for="studioGoal">Goal</label><select name="goal" id="studioGoal">${['Drive in-store visits', 'Promote a new product', 'Increase online orders', 'Grow repeat purchases', 'Build awareness'].map(x => `<option ${studioContext?.goal === x ? 'selected' : ''}>${x}</option>`).join('')}</select></div><div class="field"><label for="studioAudience">Potential audience</label><input id="studioAudience" name="audience" value="${escapeHtml(studioContext?.audience || 'nearby customers')}" placeholder="e.g. nearby families"></div><div class="field"><label for="studioOffer">Offer (optional)</label><input id="studioOffer" name="offer" value="${escapeHtml(studioContext?.offer || '')}" placeholder="e.g. free delivery over $30"></div><button class="button button-primary" type="submit">${icon('spark')} Generate content</button></form>
    <section class="panel studio-results"><h2>Your draft</h2><p>${output ? `Generated with ${output.source === 'gemini' ? 'Gemini AI' : 'rule-based engine'}. Review and edit before publishing.` : 'Generated copy will appear here, ready for your review.'}</p>${output ? `<div class="result-copy" id="mainDraft" contenteditable="true" role="textbox" aria-multiline="true" aria-label="Editable caption draft">${escapeHtml(output.text || '')}</div>${(output.variants || []).filter(v => v !== output.text).length ? `<div class="variant-list">${output.variants.filter(v => v !== output.text).map((v, i) => `<button class="variant text-link" data-action="use-variant" data-index="${i}">${escapeHtml(v)}</button>`).join('')}</div>` : ''}<div class="studio-meta"><div class="tag-list">${(output.hashtags || []).map(tag => `<span class="tag">${escapeHtml(tag)}</span>`).join('')}</div><span class="field-hint">${output.source === 'gemini' ? 'AI generated; verify claims.' : 'Rule-based suggestion from your data.'}</span></div>${output.subject ? `<p class="field-hint"><strong>Email subject:</strong> ${escapeHtml(output.subject)}</p>` : ''}${output.bestTime ? `<p class="field-hint"><strong>Timing:</strong> ${escapeHtml(output.bestTime)}</p>` : ''}${output.warning ? `<p class="notice-box">${escapeHtml(output.warning)}</p>` : ''}<div class="result-actions"><button class="button button-secondary" data-action="copy-draft">Copy text</button><button class="button button-soft" data-action="save-draft-campaign">Use in a campaign</button></div>` : '<div class="empty"><strong>Ready when you are</strong>Choose a product and generate a starting draft.</div>'}</section></div>`;
}
function riskTag(risk) {
  const label = { low: 'Low margin risk', medium: 'Medium margin risk', high: 'High margin risk', unknown: 'Needs cost data' }[risk] || 'Review margin';
  return `<span class="risk ${escapeHtml(risk)}">${label}</span>`;
}
function audiencePage() {
  const defaults = board.defaults || {};
  const product = productById(audienceCtx.product_id || defaults.productId) || board.products[0] || null;
  const goal = audienceCtx.goal || defaults.goal || 'Drive in-store visits';
  const segmentData = audienceOutput || defaults.audiences || { segments: [] };
  const offerData = offerOutput || defaults.offers || { offers: [] };
  const goals = ['Drive in-store visits', 'Promote a new product', 'Increase online orders', 'Grow repeat purchases', 'Build awareness', 'Collect inquiries'];
  const controls = product ? `<form class="panel form-panel inline-form" id="audienceForm"><div class="field"><label for="audProduct">Product or service</label><select id="audProduct">${board.products.map(p => `<option value="${p.id}" ${String(p.id) === String(product.id) ? 'selected' : ''}>${escapeHtml(p.name)}</option>`).join('')}</select></div><div class="field"><label for="audGoal">Goal</label><select id="audGoal">${goals.map(g => `<option ${g === goal ? 'selected' : ''}>${g}</option>`).join('')}</select></div><button class="button button-primary" type="submit">${icon('spark')} Update ideas</button></form>` : '<div class="panel empty"><strong>Add a product first</strong>Audience and offer ideas are built around your products.</div>';
  const segments = (segmentData.segments || []).map(s => `<article class="panel audience-card"><div class="audience-top"><h3>${escapeHtml(s.name)}</h3><span class="tag">Hypothesis</span></div><div class="score-row"><span>Fit score</span><strong>${Number(s.score) || 0}/100</strong></div><div class="meter" role="img" aria-label="Fit score ${Number(s.score) || 0} out of 100"><span style="width:${Math.min(100, Number(s.score) || 0)}%"></span></div><p>${escapeHtml(s.description || '')}</p><ul class="why-list">${(s.why || []).map(w => `<li>${escapeHtml(w)}</li>`).join('')}</ul><dl class="seg-facts"><div><dt>Best channel</dt><dd>${escapeHtml(s.channel || '')}</dd></div><div><dt>Message angle</dt><dd>${escapeHtml(s.message || '')}</dd></div><div><dt>How to check it</dt><dd>${escapeHtml(s.validate || '')}</dd></div></dl></article>`).join('');
  const offers = (offerData.offers || []).map(o => `<article class="panel feature-card offer-card ${o.recommended ? 'recommended' : ''}"><div class="audience-top"><h3>${escapeHtml(o.name)}</h3>${o.recommended ? '<span class="tag rec">Recommended</span>' : ''}</div><p>${escapeHtml(o.details)}</p>${riskTag(o.risk)}<small class="field-hint">${escapeHtml(o.marginNote || '')}</small></article>`).join('');
  const calc = product && Number(product.price) > 0 && Number(product.cost) > 0 ? `<section class="panel calc"><div class="panel-head"><div><h2>Discount safety check</h2><p>Try a discount on ${escapeHtml(product.name)} and see what is left.</p></div></div><div class="calc-body"><label for="discountRange">Discount: <output id="discountOut">10%</output></label><input type="range" id="discountRange" min="0" max="50" step="1" value="10" data-price="${Number(product.price)}" data-cost="${Number(product.cost)}" data-cap="${Number(offerData.maxSafeDiscount) || 0}" aria-describedby="calcResult"><p id="calcResult" class="calc-result" role="status"></p></div></section>` : '';
  return `${pageHead('Ideas to test, not customer records', 'Audiences & offers', 'Rule-based customer groups and margin-checked offers, built from your own business details and results.', '')}${controls}
    <div class="notice-box">Audience groups are hypotheses scored from your business details and past campaigns. They are not verified demographic data or identified customers.</div>
    <h2 class="section-title" id="audResults" tabindex="-1">Likely customer groups</h2><div class="grid audience-grid">${segments}</div>
    <h2 class="section-title">Promotional offers</h2><div class="grid card-grid">${offers}</div>${calc}
    <p class="notice">Suggestion source: ${(audienceOutput?.source || 'local-rules') === 'gemini' ? 'Rule-based scoring with Gemini wording' : 'rule-based engine'}. Offer maths always comes from your price and cost.</p>`;
}
function recommendations() {
  const findings = (board.insights.findings || []).slice(0, 4);
  if (!findings.length) return '<p>Plan and record a campaign to get a grounded next step.</p>';
  return `<ul class="findings">${findings.map(f => `<li class="finding ${escapeHtml(f.level)}"><strong>${escapeHtml(f.title)}</strong><span>${escapeHtml(f.detail)}</span><em>Next step: ${escapeHtml(f.action)}</em></li>`).join('')}</ul><p class="field-hint">${escapeHtml(board.insights.note)}</p>`;
}
function analyticsPage() {
  const ins = board.insights, t = ins.totals;
  const measured = ins.campaigns.filter(c => c.reach > 0).slice(-6);
  const maxReach = Math.max(1, ...measured.map(c => c.reach));
  const slot = 540 / Math.max(measured.length, 1), barWidth = Math.min(64, slot * 0.6);
  const bars = measured.map((c, i) => { const h = c.reach / maxReach * 135, x = 30 + i * slot + (slot - barWidth) / 2; return `<rect x="${x}" y="${175 - h}" width="${barWidth}" height="${h}" rx="4" class="chart-bar"/><text x="${x + barWidth / 2}" y="198" text-anchor="middle" class="chart-label">${escapeHtml(c.name.slice(0, 12))}</text>`; }).join('');
  const rows = measured.map(c => `<tr><th scope="row">${escapeHtml(c.name)}${c.reliable ? '' : ' <span class="tag">Small sample</span>'}</th><td>${escapeHtml(c.channel)}</td><td>${number(c.reach)}</td><td>${c.ctr.toFixed(1)}%</td><td>${number(c.orders)}</td><td>${c.conversion.toFixed(1)}%</td><td>${c.cpo === null ? '—' : dollars(c.cpo, 2)}</td></tr>`).join('');
  const channelRows = ins.channels.map(c => `<tr><th scope="row">${escapeHtml(c.channel)}</th><td>${c.campaigns}</td><td>${number(c.reach)}</td><td>${c.ctr.toFixed(1)}%</td><td>${c.cpo === null ? '—' : dollars(c.cpo, 2)}</td></tr>`).join('');
  return `${pageHead('Learn from the numbers', 'Analytics', 'A transparent view of results entered for your campaigns.', '<button class="button button-secondary" data-action="export">' + icon('download') + ' Export data</button>')}
    <div class="notice-box">Metrics are manually entered or seeded demo data. No social accounts are connected, so these figures are not platform-verified.</div>
    <div class="grid kpis">${kpi('Reach', number(t.reach), 'Recorded across campaigns')}${kpi('Click-through rate', `${t.ctr.toFixed(1)}%`, `${number(t.clicks)} clicks ÷ reach`, 'coral')}${kpi('Order conversion', `${t.conversion.toFixed(1)}%`, `${number(t.orders)} orders ÷ clicks`, 'gold')}${kpi('Cost per order', t.cpo === null ? '—' : dollars(t.cpo, 2), t.cpo === null ? 'Record orders and spend' : `${dollars(t.spend)} entered spend`, 'blue')}</div>
    <div class="grid analytics-grid"><section class="panel"><div class="panel-head"><div><h2>Campaign reach</h2><p>Recorded reach by campaign (values are in the table below)</p></div></div><div class="chart-wrap"><svg class="chart-svg" viewBox="0 0 600 205" role="img" aria-label="Bar chart of recorded reach for ${measured.length} campaigns. Exact values are in the table below."><path d="M30 180H580M30 135H580M30 90H580M30 45H580" stroke="#dfe5e1"/>${measured.length ? bars : '<text x="300" y="105" text-anchor="middle" class="chart-label">Results appear after you record them</text>'}</svg></div></section>
    <section class="panel"><div class="panel-head"><div><h2>Reach goal</h2><p>Against your monthly target</p></div></div><div class="metric-list"><div class="metric-line"><span>People reached</span><strong>${number(t.reach)}</strong></div><div class="metric-line"><span>Monthly target</span><strong>${number(ins.monthlyGoal)}</strong></div><div class="metric-line"><span>Progress</span><strong>${ins.reachProgress}%</strong></div><div class="metric-line"><span>Spend entered</span><strong>${dollars(t.spend)}</strong></div><div class="metric-line"><span>Campaigns with results</span><strong>${measured.length}</strong></div></div></section></div>
    <section class="panel" style="margin-top:14px"><div class="panel-head"><div><h2>Campaign comparison</h2><p>Click rate, conversion and cost per order</p></div></div><div class="table-wrap"><table class="campaign-table"><caption class="sr-only">Results by campaign</caption><thead><tr><th scope="col">Campaign</th><th scope="col">Channel</th><th scope="col">Reach</th><th scope="col">Click rate</th><th scope="col">Orders</th><th scope="col">Conversion</th><th scope="col">Cost / order</th></tr></thead><tbody>${rows || '<tr><td colspan="7"><div class="empty">No results recorded yet.</div></td></tr>'}</tbody></table></div></section>
    ${ins.channels.length ? `<section class="panel" style="margin-top:14px"><div class="panel-head"><div><h2>Channel breakdown</h2><p>Where your results come from</p></div></div><div class="table-wrap"><table class="campaign-table"><caption class="sr-only">Results by channel</caption><thead><tr><th scope="col">Channel</th><th scope="col">Campaigns</th><th scope="col">Reach</th><th scope="col">Click rate</th><th scope="col">Cost / order</th></tr></thead><tbody>${channelRows}</tbody></table></div></section>` : ''}
    <section class="panel" style="margin-top:14px"><div class="panel-head"><div><h2>What to try next</h2><p>Suggestions computed from the results recorded</p></div><button class="text-link" data-action="refresh-insight">Ask AI to summarise</button></div><div class="recommendation" id="recommendationText">${recommendations()}</div><p id="aiSummary" class="notice-box" role="status" hidden></p></section>`;
}
function businessPlanPage() {
  return `${pageHead('The product behind the planner', 'Business plan', 'A concise business case for MarketMate AI, aligned to the hackathon brief.', '')}
    <section class="panel business-hero"><div><div class="eyebrow" style="color:var(--lime)">MarketMate AI</div><h2>Marketing help, within reach.</h2><p>Affordable, practical campaign support for local businesses that do not have a marketing team. Turn business context into a testable plan, useful content, and a way to learn from results.</p></div><div class="hero-stats"><div class="hero-stat"><strong>1–10</strong><small>person teams</small></div><div class="hero-stat"><strong>Local</strong><small>first market</small></div></div></section>
    <div class="grid business-grid" style="margin-top:14px">
      <article class="panel feature-card"><h3>Who it serves</h3><p>Owner-operated cafes and restaurants, neighborhood retail, salons and studios, home-based sellers, and independent service providers. The first customer is an owner who markets on social channels but has limited time, budget, or marketing confidence.</p></article>
      <article class="panel feature-card"><h3>Customer benefit</h3><p>One guided workspace for deciding what to promote, writing a first draft, planning a campaign, entering results, and choosing a next test. It reduces setup friction; it does not promise guaranteed sales.</p></article>
      <section class="panel feature-card"><h3>How it can earn revenue</h3><div class="steps"><div class="step"><span class="step-num">1</span><div><strong>Free starter</strong><p>Profile, a small number of saved campaigns, and limited content generations to let owners experience the workflow.</p></div></div><div class="step"><span class="step-num">2</span><div><strong>Starter plan (illustrative $9-15/month)</strong><p>Higher generation limits, campaign history, saved brand voice, and richer reports for active businesses.</p></div></div><div class="step"><span class="step-num">3</span><div><strong>Growth plan (illustrative $29-49/month)</strong><p>Multiple locations, team seats, channel integrations, shared reporting, and optional onboarding.</p></div></div></div></section>
      <section class="panel feature-card"><h3>How it compares</h3><div class="table-wrap"><table class="comparison"><thead><tr><th>Alternative</th><th>Strength</th><th>MarketMate focus</th></tr></thead><tbody><tr><td>Social schedulers (e.g. Buffer, Hootsuite)</td><td>Publishing and scheduling posts</td><td>Help decide what to promote and what to say before publishing</td></tr><tr><td>Design and email tools (e.g. Canva, Mailchimp)</td><td>Templates, graphics and email sending</td><td>Decide what to promote and measure it, then hand off to those tools</td></tr><tr><td>General AI chat (e.g. ChatGPT, Gemini)</td><td>Flexible writing from prompts</td><td>Business profile, reusable product context, campaign organization, and result tracking</td></tr><tr><td>Marketing agencies</td><td>Expert strategy and hands-on service</td><td>Lower-cost self-serve support; less bespoke than an agency</td></tr></tbody></table></div><p class="field-hint" style="margin-top:9px">Qualitative comparison of what each category is built for. Prices and features change; verify before external presentation. Illustrative unit economics: 1,000 paying shops at $12 a month is about $144k in annual recurring revenue.</p></section>
      <section class="panel feature-card"><h3>Expansion path</h3><div class="steps"><div class="step"><span class="step-num">1</span><div><strong>Prove the core workflow</strong><p>Test with one local-business segment. Learn which suggestions owners actually use.</p></div></div><div class="step"><span class="step-num">2</span><div><strong>Connect channels and data</strong><p>Add opt-in social publishing and analytics integrations; improve suggestions with consented business data.</p></div></div><div class="step"><span class="step-num">3</span><div><strong>Serve more businesses</strong><p>Add language and industry templates, multi-location support, teams, partner onboarding, and scalable account controls.</p></div></div></div></section>
      <section class="panel feature-card"><h3>Prototype scope and trust</h3><p>Local development uses SQLite; configured deployments use Supabase Auth and user-scoped Postgres storage. The rule-based engine prices offers from real margins, scores audience fit and analyses results with no AI key; Gemini wording is optional and server-side. Audience groups are hypotheses, analytics are manually entered, and owners should check offer margins and generated claims before use.</p></section>
    </div>`;
}
function settingsPage() {
  const b = board.business;
  return `${pageHead('Workspace details', 'Business profile', 'Keep your context current so the planner can make more relevant suggestions.', '')}<form id="businessForm" class="grid settings-grid"><section class="panel settings-panel"><h2>Business details</h2><p>Basic information used throughout your workspace.</p><div class="field"><label for="businessName">Business name *</label><input id="businessName" name="name" required value="${escapeHtml(b.name)}"></div><div class="field"><label for="businessCategory">Business type</label><input id="businessCategory" name="category" value="${escapeHtml(b.category)}"></div><div class="field"><label for="businessLocation">Location</label><input id="businessLocation" name="location" value="${escapeHtml(b.location)}"></div><div class="field"><label for="businessDescription">What do you offer?</label><textarea id="businessDescription" name="description">${escapeHtml(b.description)}</textarea></div></section><section class="panel settings-panel"><h2>Marketing preferences</h2><p>Set a practical goal, voice, and channel mix.</p><div class="field"><label for="businessGoal">Current priority</label><input id="businessGoal" name="goal" value="${escapeHtml(b.goal)}"></div><div class="field"><label for="businessChannels">Channels</label><input id="businessChannels" name="channels" value="${escapeHtml(b.channels)}"></div><div class="field"><label for="businessVoice">Brand voice</label><input id="businessVoice" name="voice" value="${escapeHtml(b.voice)}"></div><div class="field-grid"><div class="field"><label for="monthlyGoal">Monthly reach target</label><input id="monthlyGoal" name="monthly_goal" type="number" min="1" value="${Number(b.monthly_goal) || 5000}"></div><div class="field"><label for="currency">Currency code</label><select id="currency" name="currency">${['USD', 'CAD', 'GBP', 'EUR', 'AUD', 'INR'].map(c => `<option ${b.currency === c ? 'selected' : ''}>${c}</option>`).join('')}</select></div></div><button class="button button-primary" type="submit">Save profile</button></section></form><p class="notice">${apiConfig.mode === 'supabase' ? 'Your business data is scoped to your signed-in account.' : 'Local development uses a demo SQLite database.'}</p>`;
}
function render() {
  if (!board) return;
  if (!board.business && apiConfig.mode === 'supabase') {
    document.body.classList.add('onboarding');
    $('#sidebar').classList.remove('is-open');
    contentRoot.innerHTML = onboardingPage();
    const heading = $('#content h1');
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    return;
  }
  document.body.classList.remove('onboarding');
  const views = { overview: overviewPage, campaigns: campaignsPage, planner: plannerPage, studio: studioPage, products: productsPage, audiences: audiencePage, analytics: analyticsPage, 'business-plan': businessPlanPage, settings: settingsPage };
  const demoNotice = demoMode ? '<div class="notice-box demo-notice" role="status">Sample workspace · read only. Changes are not saved. <button class="text-link" type="button" data-action="logout">Sign in to save your own workspace</button></div>' : '';
  contentRoot.innerHTML = demoNotice + (views[activePage] || overviewPage)();
  bindPageInputs();
}
function updateDiscountCheck() {
  const range = $('#discountRange');
  if (!range) return;
  const price = Number(range.dataset.price), cost = Number(range.dataset.cost), cap = Number(range.dataset.cap), pct = Number(range.value);
  const after = price * (1 - pct / 100), margin = after - cost;
  $('#discountOut').textContent = `${pct}%`;
  const verdict = margin <= 0 ? 'You would lose money on every sale.' : pct > cap ? `Above the safe limit of ${cap}%: you would keep less than half of your usual margin.` : `Within the safe limit of ${cap}%.`;
  const box = $('#calcResult');
  box.textContent = `New price ${dollars(after, 2)}. Margin per sale ${dollars(margin, 2)}${after > 0 ? ` (${(100 * margin / after).toFixed(0)}% of the price)` : ''}. ${verdict}`;
  box.className = `calc-result ${margin <= 0 ? 'bad' : pct > cap ? 'warn' : 'ok'}`;
}
function bindPageInputs() {
  const search = $('#campaignSearch');
  if (search) search.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { const selection = search.selectionStart; render(); const next = $('#campaignSearch'); next.focus(); next.setSelectionRange(selection, selection); }, 150);
  });
  updateDiscountCheck();
  const filter = $('#campaignFilter');
  if (filter) filter.addEventListener('change', () => render());
}
function openModal(title, subtitle, body, footer = '', wide = false) {
  modalTrigger = document.activeElement;
  $('#app').inert = true;
  modalRoot.innerHTML = `<div class="modal-backdrop" data-action="modal-backdrop"><section class="modal ${wide ? 'wide' : ''}" role="dialog" aria-modal="true" aria-labelledby="modal-title"><div class="modal-head"><div><h2 id="modal-title" tabindex="-1">${escapeHtml(title)}</h2><p>${escapeHtml(subtitle)}</p></div><button class="close-button" data-action="close-modal" aria-label="Close">${icon('close')}</button></div>${body}${footer}</section></div>`;
  setTimeout(() => $('#modal-title')?.focus(), 0);
}
function closeModal() {
  $('#app').inert = false;
  modalRoot.innerHTML = '';
  if (modalTrigger?.isConnected) modalTrigger.focus();
  modalTrigger = null;
}
function productOptions(selected = '') {
  return board.products.map(p => `<option value="${p.id}" ${String(selected) === String(p.id) ? 'selected' : ''}>${escapeHtml(p.name)} · ${dollars(p.price, 2)}</option>`).join('');
}
function campaignModal(id = null, prefill = {}) {
  const campaign = board.campaigns.find(c => String(c.id) === String(id)) || {};
  const defaults = { name: '', product_id: board.products[0]?.id || '', goal: 'Drive in-store visits', channel: 'Instagram', start_date: shiftIso(1), end_date: shiftIso(7), audience: '', offer: '', budget: 0, status: 'planned', content: '', notes: '', ...campaign, ...prefill };
  const savedTo = apiConfig.mode === 'supabase' ? 'Saved to your private workspace.' : 'Saved to the local project database.';
  const body = `<form id="campaignForm" data-id="${id || ''}"><div class="modal-body"><div class="field-grid"><div class="field"><label for="campaignName">Campaign name *</label><input id="campaignName" name="name" required value="${escapeHtml(defaults.name)}" placeholder="e.g. Friday pastry special"></div><div class="field"><label for="campaignProduct">Product or service</label><select id="campaignProduct" name="product_id"><option value="">Choose a product</option>${productOptions(defaults.product_id)}</select></div><div class="field"><label for="campaignGoal">Campaign goal</label><select id="campaignGoal" name="goal">${['Drive in-store visits', 'Promote a new product', 'Increase online orders', 'Grow repeat purchases', 'Build awareness', 'Collect inquiries'].map(x => `<option ${defaults.goal === x ? 'selected' : ''}>${x}</option>`).join('')}</select></div><div class="field"><label for="campaignChannel">Channel</label><select id="campaignChannel" name="channel">${['Instagram', 'Facebook', 'WhatsApp', 'Email', 'In store'].map(x => `<option ${defaults.channel === x ? 'selected' : ''}>${x}</option>`).join('')}</select></div><div class="field"><label for="campaignStart">Start date *</label><input id="campaignStart" type="date" name="start_date" required value="${escapeHtml(defaults.start_date)}"></div><div class="field"><label for="campaignEnd">End date *</label><input id="campaignEnd" type="date" name="end_date" required value="${escapeHtml(defaults.end_date)}"></div><div class="field"><label for="campaignAudience">Potential audience</label><input id="campaignAudience" name="audience" value="${escapeHtml(defaults.audience)}" placeholder="e.g. nearby office workers"></div><div class="field"><label for="campaignBudget">Planned budget</label><input id="campaignBudget" name="budget" type="number" min="0" step="0.01" value="${Number(defaults.budget) || 0}"></div><div class="field full"><label for="campaignOffer">Offer or promotion</label><input id="campaignOffer" name="offer" value="${escapeHtml(defaults.offer)}" placeholder="A bundle, benefit, or discount"></div><div class="field full"><label for="campaignContent">Campaign content</label><textarea id="campaignContent" name="content" placeholder="Write your content or use AI to draft it.">${escapeHtml(defaults.content)}</textarea></div><div class="field full"><label for="campaignNotes">Planning notes</label><textarea id="campaignNotes" name="notes" placeholder="What will you test or remember?">${escapeHtml(defaults.notes)}</textarea></div><div class="field full"><button class="button button-soft" type="button" data-action="draft-campaign-ai">${icon('spark')} Suggest campaign idea and copy</button><span class="field-hint">Suggestions are starting points; review claims, timing, and offer margins.</span></div></div></div><div class="modal-foot"><span class="field-hint">${savedTo}</span><div class="modal-foot-right"><button class="button button-secondary" type="button" data-action="close-modal">Cancel</button><button class="button button-primary" type="submit">${id ? 'Save changes' : 'Save campaign'}</button></div></div></form>`;
  openModal(id ? 'Edit campaign' : 'Plan a campaign', `Build a practical promotion for ${board.business.name}.`, body, '', true);
}
function productModal(id = null) {
  const product = board.products.find(p => String(p.id) === String(id));
  const defaults = product || { name: '', category: '', price: 0, cost: 0, differentiator: '', description: '' };
  const body = `<form id="productForm" data-id="${id || ''}"><div class="modal-body"><div class="field"><label for="productName">Product or service name *</label><input id="productName" name="name" required placeholder="e.g. Seasonal lunch box" value="${escapeHtml(defaults.name)}"></div><div class="field-grid"><div class="field"><label for="productCategory">Category</label><input id="productCategory" name="category" placeholder="Food, retail, service" value="${escapeHtml(defaults.category)}"></div><div class="field"><label for="productPrice">Selling price</label><input id="productPrice" name="price" type="number" min="0" step="0.01" value="${Number(defaults.price) || 0}"></div><div class="field"><label for="productCost">Unit cost (optional)</label><input id="productCost" name="cost" type="number" min="0" step="0.01" value="${Number(defaults.cost) || 0}"></div><div class="field"><label for="productDifferentiator">What makes it special?</label><input id="productDifferentiator" name="differentiator" placeholder="Locally sourced, made to order..." value="${escapeHtml(defaults.differentiator)}"></div></div><div class="field"><label for="productDescription">Description</label><textarea id="productDescription" name="description" placeholder="What's included? Who is it for?">${escapeHtml(defaults.description)}</textarea></div></div><div class="modal-foot"><span class="field-hint">Cost is used only for a basic margin estimate.</span><div class="modal-foot-right"><button class="button button-secondary" type="button" data-action="close-modal">Cancel</button><button class="button button-primary" type="submit">${id ? 'Save changes' : 'Save product'}</button></div></div></form>`;
  openModal(id ? 'Edit product or service' : 'Add a product or service', 'Build a useful, reusable catalog for campaign planning.', body);
}
function campaignDetail(id) {
  const c = board.campaigns.find(item => String(item.id) === String(id));
  if (!c) return;
  const body = `<div class="modal-body"><div class="detail-grid"><section class="detail-box"><h3>Campaign content</h3><p>${escapeHtml(c.content || 'No content draft yet.')}</p></section><section class="detail-box"><h3>Plan details</h3><div class="detail-meta"><div><span>Status</span><strong>${statusTag(c.status)}</strong></div><div><span>Goal</span><strong>${escapeHtml(c.goal)}</strong></div><div><span>Product</span><strong>${escapeHtml(c.product_name || 'Not selected')}</strong></div><div><span>Channel</span><strong>${escapeHtml(c.channel)}</strong></div><div><span>Audience</span><strong>${escapeHtml(c.audience || 'Not specified')}</strong></div><div><span>Budget</span><strong>${dollars(c.budget)}</strong></div><div><span>Offer</span><strong>${escapeHtml(c.offer || 'None')}</strong></div><div><span>Dates</span><strong>${localDate(c.start_date)} – ${localDate(c.end_date)}</strong></div></div></section></div><section class="detail-box" style="margin-top:12px"><h3>Record campaign results <span class="field-hint">(manual entry)</span></h3><form id="resultsForm" data-id="${c.id}"><div class="field-grid"><div class="field"><label for="res-reach">Reach</label><input id="res-reach" name="reach" type="number" min="0" value="${Number(c.reach) || 0}"></div><div class="field"><label for="res-clicks">Clicks or inquiries</label><input id="res-clicks" name="clicks" type="number" min="0" value="${Number(c.clicks) || 0}"></div><div class="field"><label for="res-orders">Orders</label><input id="res-orders" name="orders" type="number" min="0" value="${Number(c.orders) || 0}"></div><div class="field"><label for="res-spend">Actual spend</label><input id="res-spend" name="spend" type="number" min="0" step="0.01" value="${Number(c.spend) || 0}"></div></div><button class="button button-soft" type="submit">Save results</button></form></section><p class="notice">Metrics are manually entered; no social accounts are connected.</p></div>`;
  const nextStatus = c.status === 'completed' ? 'active' : 'completed';
  const footer = `<div class="modal-foot"><button class="button button-danger" data-action="delete-campaign" data-id="${c.id}">Delete</button><div class="modal-foot-right"><button class="button button-secondary" data-action="toggle-status" data-id="${c.id}" data-status="${nextStatus}">Mark ${nextStatus}</button><button class="button button-primary" data-action="edit-campaign" data-id="${c.id}">Edit campaign</button></div></div>`;
  openModal(c.name, `${c.channel} · ${localDate(c.start_date)} – ${localDate(c.end_date)}`, body, footer, true);
}
async function generate(mode, data = {}) {
  return request(demoMode ? '/api/demo/generate' : '/api/generate', { method: 'POST', body: JSON.stringify({ mode, ...data }) });
}
async function exportCampaigns() {
  const response = await fetchApi(demoMode ? '/api/demo/export.csv' : '/api/export.csv', { headers: { Accept: 'text/csv' } });
  if (!response.ok) {
    const data = await response.json();
    throw new Error(data.error || 'Campaign data could not be exported.');
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url; link.download = 'marketmate-campaigns.csv';
  document.body.append(link); link.click(); link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  showToast('Campaign data exported.');
}
function formObject(form) { return Object.fromEntries(new FormData(form)); }
function productById(id) { return board.products.find(p => String(p.id) === String(id)); }

// Navigation and action buttons use delegation because page content is rendered dynamically.
document.addEventListener('click', async event => {
  const pageButton = event.target.closest('[data-page]');
  if (pageButton) { navigate(pageButton.dataset.page); return; }
  const button = event.target.closest('[data-action]');
  if (!button) return;
  const action = button.dataset.action;
  try {
    if (action === 'toggle-menu') {
      const sidebar = $('#sidebar');
      const open = sidebar.classList.toggle('is-open');
      $('.nav-backdrop').classList.toggle('hidden', !open);
      button.setAttribute('aria-expanded', String(open));
      return;
    }
    if (action === 'close-menu') { closeMobileNav(); return; }
    if (action === 'logout') {
      if (demoMode) { showAuthScreen(); return; }
      try {
        if (authSession?.access_token) await supabaseAuth('logout', {}, authSession.access_token);
      } finally {
        clearAuthSession();
        demoMode = apiConfig.mode === 'supabase';
        if (demoMode) await refreshBoard();
        else showAuthScreen();
      }
      return;
    }
    if (action === 'back-to-demo') {
      demoMode = true;
      await refreshBoard();
      return;
    }
    if (action === 'new-campaign') { campaignModal(); return; }
    if (action === 'new-product') { productModal(); return; }
    if (action === 'edit-product') { productModal(button.dataset.id); return; }
    if (action === 'view-campaign') { campaignDetail(button.dataset.id); return; }
    if (action === 'edit-campaign') { const id = button.dataset.id; closeModal(); campaignModal(id); return; }
    if (action === 'close-modal') { closeModal(); return; }
    if (action === 'modal-backdrop' && event.target === button) { closeModal(); return; }
    if (action === 'delete-product') {
      if (!window.confirm('Delete this product? Campaign history will remain.')) return;
      await request(`/api/products/${button.dataset.id}`, { method: 'DELETE' }); await refreshBoard(); showToast('Product removed.'); return;
    }
    if (action === 'delete-campaign') {
      if (!window.confirm('Delete this campaign and its results?')) return;
      await request(`/api/campaigns/${button.dataset.id}`, { method: 'DELETE' }); closeModal(); await refreshBoard(); showToast('Campaign deleted.'); return;
    }
    if (action === 'toggle-status') {
      const campaign = board.campaigns.find(c => String(c.id) === button.dataset.id);
      await request(`/api/campaigns/${campaign.id}`, { method: 'PUT', body: JSON.stringify({ ...campaign, status: button.dataset.status }) });
      closeModal(); await refreshBoard(); showToast(`Campaign marked ${button.dataset.status}.`); return;
    }
    if (action === 'draft-campaign-ai') {
      const form = $('#campaignForm'), data = formObject(form);
      button.disabled = true; button.textContent = 'Creating suggestion…';
      const result = await generate('campaign', { product_id: data.product_id, goal: data.goal, channel: data.channel, audience: data.audience, offer: data.offer });
      $('#campaignName').value ||= (result.idea || 'New campaign idea').slice(0, 100);
      $('#campaignAudience').value ||= result.audience || '';
      $('#campaignOffer').value ||= result.offer || '';
      $('#campaignContent').value = result.content || '';
      if (!form.dataset.id && result.suggestedStart) { $('#campaignStart').value = result.suggestedStart; $('#campaignEnd').value = result.suggestedEnd; }
      const reasons = Array.isArray(result.reasoning) ? result.reasoning.join(' ') : String(result.reasoning || '');
      if (reasons) $('#campaignNotes').value ||= reasons.slice(0, 500);
      button.disabled = false; button.innerHTML = `${icon('spark')} Suggest campaign idea and copy`;
      showToast(result.warning || `Campaign idea drafted with ${result.source === 'gemini' ? 'Gemini wording' : 'the rule-based engine'}.`); return;
    }
    if (action === 'refresh-insight') {
      button.disabled = true;
      const output = await generate('insights');
      const box = $('#aiSummary');
      box.textContent = output.text || 'Record results to build a useful comparison.'; box.hidden = false;
      button.disabled = false;
      showToast(output.warning || 'Summary updated.'); return;
    }
    if (action === 'use-variant') {
      const other = studioOutput?.variants?.filter(v => v !== studioOutput.text) || [];
      const draft = other[Number(button.dataset.index)];
      if (draft) { studioOutput.text = draft; render(); }
      return;
    }
    if (action === 'copy-draft') {
      await navigator.clipboard.writeText($('#mainDraft').innerText); showToast('Draft copied.'); return;
    }
    if (action === 'save-draft-campaign') {
      const productId = studioContext?.product_id || board.products[0]?.id;
      const product = productById(productId);
      closeModal(); campaignModal(null, { product_id: productId, product_name: product?.name || '', goal: studioContext?.goal || 'Build awareness', channel: studioContext?.channel || 'Instagram', audience: studioContext?.audience || '', offer: studioContext?.offer || '', content: $('#mainDraft')?.innerText || studioOutput?.text || '' }); return;
    }
    if (action === 'month-back' || action === 'month-forward') { calendarDate.setMonth(calendarDate.getMonth() + (action === 'month-forward' ? 1 : -1)); render(); return; }
    if (action === 'month-today') { calendarDate = new Date(new Date().getFullYear(), new Date().getMonth(), 1); render(); return; }
    if (action === 'export') { await exportCampaigns(); return; }
  } catch (error) {
    showToast(error.message || 'Something went wrong.', true);
    const draftButton = $('[data-action="draft-campaign-ai"]');
    if (draftButton) { draftButton.disabled = false; draftButton.innerHTML = `${icon('spark')} Suggest campaign idea and copy`; }
  }
});

document.addEventListener('submit', async event => {
  const form = event.target;
  try {
    if (form.id === 'authForm') {
      event.preventDefault();
      const email = form.elements.email.value.trim();
      const password = form.elements.password.value;
      const mode = event.submitter?.value;
      const buttons = [...form.querySelectorAll('button[type="submit"]')];
      form.setAttribute('aria-busy', 'true');
      const authMessage = $('#authMessage');
      authMessage.hidden = true;
      authMessage.classList.remove('auth-error');
      buttons.forEach(button => {
        button.disabled = true;
        if (button.value === mode) button.textContent = mode === 'signup' ? 'Creating account…' : 'Signing in…';
      });
      if (mode === 'signup') {
        const redirectTo = encodeURIComponent(window.location.origin);
        const result = await supabaseAuth(`signup?redirect_to=${redirectTo}`, { email, password });
        const session = result.access_token ? result : result.session;
        if (!session?.access_token) {
          showAuthScreen('Account created. Check your email to confirm it, then sign in.');
          return;
        }
        saveAuthSession(session);
      } else {
        const session = await supabaseAuth('token?grant_type=password', { email, password });
        if (!session.access_token || !session.refresh_token) throw new Error('Supabase did not return a valid sign-in session.');
        saveAuthSession(session);
      }
      demoMode = false;
      await refreshBoard();
      return;
    }
    if (form.id === 'onboardingForm') {
      event.preventDefault();
      await request('/api/business', { method: 'POST', body: JSON.stringify(formObject(form)) });
      await refreshBoard();
      showToast('Business profile created. Add your first product to get started.');
      return;
    }
    if (form.id === 'campaignForm') {
      event.preventDefault();
      const data = formObject(form), product = productById(data.product_id);
      if (data.end_date < data.start_date) { showToast('End date must be on or after the start date.', true); return; }
      data.product_name = product?.name || '';
      const id = form.dataset.id;
      if (id) await request(`/api/campaigns/${id}`, { method: 'PUT', body: JSON.stringify(data) });
      else await request('/api/campaigns', { method: 'POST', body: JSON.stringify(data) });
      closeModal(); await refreshBoard(); showToast(id ? 'Campaign updated.' : 'Campaign saved.'); return;
    }
    if (form.id === 'productForm') {
      event.preventDefault();
      const data = formObject(form), id = form.dataset.id;
      if (id) await request(`/api/products/${id}`, { method: 'PUT', body: JSON.stringify(data) });
      else await request('/api/products', { method: 'POST', body: JSON.stringify(data) });
      closeModal(); await refreshBoard(); showToast(id ? 'Product updated.' : 'Product saved.'); return;
    }
    if (form.id === 'resultsForm') {
      event.preventDefault(); await request(`/api/results/${form.dataset.id}`, { method: 'POST', body: JSON.stringify(formObject(form)) });
      const id = form.dataset.id; await refreshBoard(); campaignDetail(id); showToast('Campaign results saved.'); return;
    }
    if (form.id === 'businessForm') {
      event.preventDefault(); const data = formObject(form);
      await request('/api/business', { method: 'POST', body: JSON.stringify(data) }); await refreshBoard(); showToast('Business profile saved.'); return;
    }
    if (form.id === 'audienceForm') {
      event.preventDefault();
      audienceCtx = { product_id: $('#audProduct').value, goal: $('#audGoal').value };
      const submit = form.querySelector('[type="submit"]'); submit.disabled = true; submit.textContent = 'Updating…';
      [audienceOutput, offerOutput] = await Promise.all([generate('audiences', audienceCtx), generate('offers', audienceCtx)]);
      render(); $('#audResults')?.focus(); return;
    }
    if (form.id === 'studioForm') {
      event.preventDefault(); studioContext = formObject(form);
      const product = productById(studioContext.product_id);
      const button = form.querySelector('[type="submit"]'); button.disabled = true; button.textContent = 'Writing a draft…';
      studioOutput = { ...(await generate('content', studioContext)), mode: 'content' };
      render(); if (studioOutput.warning) showToast(studioOutput.warning); return;
    }
  } catch (error) {
    if (form.id === 'authForm') {
      const message = $('#authMessage');
      if (message) {
        message.textContent = error.message || 'Could not complete authentication. Please try again.';
        message.hidden = false;
        message.classList.add('auth-error');
      }
      const currentForm = $('#authForm');
      currentForm?.removeAttribute('aria-busy');
      currentForm?.querySelectorAll('button[type="submit"]').forEach(button => {
        button.disabled = false;
        button.textContent = button.value === 'signup' ? 'Create account' : 'Sign in';
      });
      return;
    }
    showToast(error.message || 'Could not save your changes.', true);
    if (['studioForm', 'audienceForm'].includes(form.id)) render();
  }
});

document.addEventListener('input', event => { if (event.target.id === 'discountRange') updateDiscountCheck(); });

document.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    if ($('.modal')) closeModal();
    else if ($('#sidebar').classList.contains('is-open')) closeMobileNav();
    return;
  }
  if (event.key !== 'Tab') return;
  const modal = $('.modal');
  if (!modal) return;
  const focusable = [...modal.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')].filter(el => !el.disabled && el.offsetParent !== null);
  if (!focusable.length) return;
  const first = focusable[0], last = focusable.at(-1);
  if (event.shiftKey && (document.activeElement === first || document.activeElement === $('#modal-title'))) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
});

(async function init() {
  try {
    apiConfig = await request('/api/public-config');
    if (apiConfig.mode === 'unconfigured') {
      showSupabaseSetupScreen();
      return;
    }
    if (apiConfig.mode === 'supabase') {
      consumeAuthRedirect();
      if (!authSession) {
        demoMode = true;
      }
    }
    await refreshBoard();
  }
  catch (error) {
    if (apiConfig.mode === 'supabase') {
      showAuthScreen(error.message);
      return;
    }
    contentRoot.innerHTML = `<div class="panel empty"><strong>Could not connect to MarketMate</strong>${escapeHtml(error.message)}<p>Start the app with <code>python3 server.py</code> and reload this page.</p></div>`;
  }
})();
