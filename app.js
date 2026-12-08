'use strict';

const $ = (selector, root = document) => root.querySelector(selector);
const contentRoot = $('#content');
const modalRoot = $('#modalRoot');
let board = null;
let activePage = 'overview';
let calendarDate = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
let studioOutput = null;
let studioContext = null;
let modalTrigger = null;

const pageNames = {
  overview: 'Overview', campaigns: 'Campaigns', planner: 'Campaign planner',
  studio: 'Content studio', products: 'Products & services',
  audiences: 'Audience ideas', analytics: 'Analytics',
  'business-plan': 'Business plan', settings: 'Business profile'
};

function escapeHtml(value = '') {
  return String(value).replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[char]);
}
function number(value) { return new Intl.NumberFormat('en-US').format(Number(value) || 0); }
function dollars(value, decimals = 0) {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: board?.business?.currency || 'USD', maximumFractionDigits: decimals, minimumFractionDigits: decimals }).format(Number(value) || 0);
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
async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) }
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'The request could not be completed.');
  return data;
}
async function refreshBoard() {
  board = await request('/api/board');
  const name = board.business?.name || 'Your business';
  $('#sidebarBusiness').textContent = name;
  $('#businessAvatar').textContent = name.trim().charAt(0).toUpperCase() || 'B';
  const indicator = $('#aiIndicator');
  indicator.innerHTML = `<i></i> ${board.aiConfigured ? 'Gemini AI' : 'Starter AI'}`;
  render();
}
function navigate(page) {
  activePage = pageNames[page] ? page : 'overview';
  document.querySelectorAll('.nav [data-page]').forEach(button => button.classList.toggle('active', button.dataset.page === activePage));
  $('#breadcrumbTitle').textContent = pageNames[activePage];
  $('#sidebar').classList.remove('is-open');
  $('.mobile-menu')?.setAttribute('aria-expanded', 'false');
  render();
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
function overviewPage() {
  const active = board.campaigns.filter(c => ['active', 'planned'].includes(c.status));
  const reach = sum('reach');
  const goal = Number(board.business.monthly_goal) || 5000;
  const progress = Math.min(100, Math.round((reach / goal) * 100));
  const measured = board.campaigns.filter(c => c.reach > 0);
  const best = measured.slice().sort((a, b) => b.clicks / Math.max(b.reach, 1) - a.clicks / Math.max(a.reach, 1))[0];
  const greeting = (board.business.name || 'there').split(/[ &]/)[0];
  return `${pageHead(new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' }), `Good morning, ${escapeHtml(greeting)}.`, 'Your small-business marketing, all in one place.', '<button class="button button-primary" data-action="new-campaign"><span class="plus">+</span> Plan a campaign</button>')}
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
        <section class="insight-card"><div class="insight-label"><span class="spark">${icon('spark')}</span> A useful signal</div><h3>${best ? 'Build on what is working' : 'Start with one clear campaign'}</h3><p>${best ? `${escapeHtml(best.name)} has the highest recorded click-through rate (${(100 * best.clicks / Math.max(1, best.reach)).toFixed(1)}%). Try a similar message in your next campaign.` : 'Choose one product and one outcome. After your campaign, record results to get a grounded next-step suggestion.'}</p></section>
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
    <section class="panel studio-results"><h2>Your draft</h2><p>${output ? `Generated with ${output.source === 'gemini' ? 'Gemini AI' : 'starter templates'}. Review and edit before publishing.` : 'Generated copy will appear here, ready for your review.'}</p>${output ? `<div class="result-copy" id="mainDraft" contenteditable="true" role="textbox" aria-label="Editable caption draft">${escapeHtml(output.text || '')}</div>${(output.variants || []).filter(v => v !== output.text).length ? `<div class="variant-list">${output.variants.filter(v => v !== output.text).map((v, i) => `<button class="variant text-link" data-action="use-variant" data-index="${i}">${escapeHtml(v)}</button>`).join('')}</div>` : ''}<div class="studio-meta"><div class="tag-list">${(output.hashtags || []).map(tag => `<span class="tag">${escapeHtml(tag)}</span>`).join('')}</div><span class="field-hint">${output.source === 'gemini' ? 'AI generated; verify claims.' : 'Local starter suggestion.'}</span></div>${output.warning ? `<p class="notice-box">${escapeHtml(output.warning)}</p>` : ''}<div class="result-actions"><button class="button button-secondary" data-action="copy-draft">Copy text</button><button class="button button-soft" data-action="save-draft-campaign">Use in a campaign</button></div>` : '<div class="empty"><strong>Ready when you are</strong>Choose a product and generate a starting draft.</div>'}</section></div>`;
}
function audiencePage() {
  const stored = studioOutput?.mode === 'audiences' ? studioOutput : null;
  const segments = stored?.segments || [
    { name: 'Nearby first-timers', description: `People close to ${board.business.location || 'your business'} who may be looking for a convenient ${board.business.category || 'local business'} option.`, message: 'Introduce one popular product with a clear reason to try it.' },
    { name: 'Returning regulars', description: 'Existing customers who may respond to a new item, seasonal reminder, or loyalty reward.', message: 'Thank customers and give them a simple reason to come back.' },
    { name: 'Occasion-led shoppers', description: 'People planning a treat, gift, gathering, or seasonal purchase.', message: 'Show the product, price, ordering details, and timing.' }
  ];
  const offers = studioOutput?.mode === 'offers' ? studioOutput.offers : null;
  return `${pageHead('Ideas to test, not customer records', 'Audience ideas', 'Explore likely customer groups, message angles, and promotion options.', `<button class="button button-primary" data-action="generate-audiences">${icon('spark')} Refresh ideas</button><button class="button button-secondary" data-action="generate-offers">${icon('spark')} Suggest offers</button>`)}<div class="notice-box">These are potential audience hypotheses based on your business details. They are not verified demographic data or identified customers.</div><div class="grid audience-grid">${segments.map((s, i) => `<article class="panel audience-card"><div class="audience-icon">${['↗', '⌂', '✦'][i % 3]}</div><h3>${escapeHtml(s.name)}</h3><p>${escapeHtml(s.description)}</p><small>MESSAGE ANGLE · ${escapeHtml(s.message)}</small></article>`).join('')}</div>${offers ? `<section class="panel" style="margin-top:14px"><div class="panel-head"><div><h2>Offer ideas</h2><p>Review margins and terms before use</p></div></div><div class="grid card-grid" style="padding:14px">${offers.map(offer => `<article class="panel feature-card"><h3>${escapeHtml(offer.name)}</h3><p>${escapeHtml(offer.details)}</p><small class="field-hint">${escapeHtml(offer.marginNote)}</small></article>`).join('')}</div></section>` : ''}${stored ? `<p class="notice">Suggestion source: ${stored.source === 'gemini' ? 'Gemini AI' : 'starter templates'}.</p>` : ''}`;
}
function recommendations() {
  const measured = board.campaigns.filter(c => Number(c.reach) > 0);
  if (measured.length < 2) return 'Record results for at least two campaigns to compare performance. Treat early patterns as directional, not proof of cause.';
  const ranked = measured.slice().sort((a, b) => b.clicks / Math.max(1, b.reach) - a.clicks / Math.max(1, a.reach));
  const best = ranked[0], low = ranked.at(-1);
  return `<strong>${escapeHtml(best.name)}</strong> has the higher recorded click-through rate (${(100 * best.clicks / Math.max(1, best.reach)).toFixed(1)}%) than <strong>${escapeHtml(low.name)}</strong> (${(100 * low.clicks / Math.max(1, low.reach)).toFixed(1)}%). Consider testing a similar call to action in one new campaign. This comparison is directional, not proof of cause.`;
}
function analyticsPage() {
  const reach = sum('reach'), clicks = sum('clicks'), orders = sum('orders'), spend = sum('spend');
  const ctr = reach ? 100 * clicks / reach : 0, conversion = clicks ? 100 * orders / clicks : 0, cpo = orders ? spend / orders : 0;
  const measured = board.campaigns.filter(c => c.reach > 0).slice(-6), maxReach = Math.max(1, ...measured.map(c => c.reach));
  const points = measured.map((c, i) => `${30 + i * (540 / Math.max(measured.length - 1, 1))},${175 - c.reach / maxReach * 135}`).join(' ');
  const area = measured.length ? `M 30 180 L ${points} L ${30 + (measured.length - 1) * (540 / Math.max(measured.length - 1, 1))} 180 Z` : '';
  return `${pageHead('Learn from the numbers', 'Analytics', 'A transparent view of results entered for your campaigns.', '<button class="button button-secondary" data-action="export">' + icon('download') + ' Export data</button>')}
    <div class="notice-box">Metrics below are manually entered or seeded demo data. No social accounts are connected, and these figures are not platform-verified.</div>
    <div class="grid kpis">${kpi('Reach', number(reach), 'Recorded across campaigns')}${kpi('Click-through rate', `${ctr.toFixed(1)}%`, `${number(clicks)} clicks ÷ reach`, 'coral')}${kpi('Order conversion', `${conversion.toFixed(1)}%`, `${number(orders)} orders ÷ clicks`, 'gold')}${kpi('Cost per order', orders ? dollars(cpo, 2) : '—', orders ? `${dollars(spend)} entered spend` : 'Record orders and spend', 'blue')}</div>
    <div class="grid analytics-grid"><section class="panel"><div class="panel-head"><div><h2>Campaign reach</h2><p>Recorded reach by campaign</p></div></div><div class="chart-wrap"><svg class="chart-svg" viewBox="0 0 600 205" preserveAspectRatio="none" role="img" aria-label="Campaign reach chart"><defs><linearGradient id="areaFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#6caa7d" stop-opacity=".25"/><stop offset="1" stop-color="#6caa7d" stop-opacity="0"/></linearGradient></defs><path d="M30 180H580M30 135H580M30 90H580M30 45H580" stroke="#edf0ed"/>${measured.length ? `<path d="${area}" class="chart-area"/><polyline points="${points}" class="chart-line"/>${measured.map((c, i) => `<circle cx="${30 + i * (540 / Math.max(measured.length - 1, 1))}" cy="${175 - c.reach / maxReach * 135}" r="4" class="chart-dot"/><text x="${30 + i * (540 / Math.max(measured.length - 1, 1))}" y="198" text-anchor="middle" class="chart-label">${escapeHtml(c.name.slice(0, 10))}</text>`).join('')}` : '<text x="300" y="105" text-anchor="middle" class="chart-label">Results appear after you record them</text>'}</svg></div></section>
    <section class="panel"><div class="panel-head"><div><h2>Performance summary</h2><p>Across campaigns with results</p></div></div><div class="metric-list"><div class="metric-line"><span>People reached</span><strong>${number(reach)}</strong></div><div class="metric-line"><span>Clicks or inquiries</span><strong>${number(clicks)}</strong></div><div class="metric-line"><span>Orders</span><strong>${number(orders)}</strong></div><div class="metric-line"><span>Spend entered</span><strong>${dollars(spend)}</strong></div><div class="metric-line"><span>Campaigns with results</span><strong>${measured.length}</strong></div></div></section></div>
    <section class="panel" style="margin-top:14px"><div class="panel-head"><div><h2>What to try next</h2><p>Suggestion grounded in the results currently recorded</p></div><button class="text-link" data-action="refresh-insight">Ask AI to review</button></div><div class="recommendation" id="recommendationText">${recommendations()}</div></section>`;
}
function businessPlanPage() {
  return `${pageHead('The product behind the planner', 'Business plan', 'A concise business case for MarketMate AI, aligned to the hackathon brief.', '')}
    <section class="panel business-hero"><div><div class="eyebrow" style="color:var(--lime)">MarketMate AI</div><h2>Marketing help, within reach.</h2><p>Affordable, practical campaign support for local businesses that do not have a marketing team. Turn business context into a testable plan, useful content, and a way to learn from results.</p></div><div class="hero-stats"><div class="hero-stat"><strong>1–10</strong><small>person teams</small></div><div class="hero-stat"><strong>Local</strong><small>first market</small></div></div></section>
    <div class="grid business-grid" style="margin-top:14px">
      <article class="panel feature-card"><h3>Who it serves</h3><p>Owner-operated cafes and restaurants, neighborhood retail, salons and studios, home-based sellers, and independent service providers. The first customer is an owner who markets on social channels but has limited time, budget, or marketing confidence.</p></article>
      <article class="panel feature-card"><h3>Customer benefit</h3><p>One guided workspace for deciding what to promote, writing a first draft, planning a campaign, entering results, and choosing a next test. It reduces setup friction; it does not promise guaranteed sales.</p></article>
      <section class="panel feature-card"><h3>How it can earn revenue</h3><div class="steps"><div class="step"><span class="step-num">1</span><div><strong>Free starter</strong><p>Profile, a small number of saved campaigns, and limited content generations to let owners experience the workflow.</p></div></div><div class="step"><span class="step-num">2</span><div><strong>Affordable monthly plan</strong><p>Higher generation limits, campaign history, saved brand voice, and richer reports for active businesses.</p></div></div><div class="step"><span class="step-num">3</span><div><strong>Growth plan</strong><p>Multiple locations, team seats, channel integrations, shared reporting, and optional onboarding.</p></div></div></div></section>
      <section class="panel feature-card"><h3>How it compares</h3><div class="table-wrap"><table class="comparison"><thead><tr><th>Alternative</th><th>Strength</th><th>MarketMate focus</th></tr></thead><tbody><tr><td>Social schedulers</td><td>Publishing and scheduling posts</td><td>Help decide what to promote and what to say before publishing</td></tr><tr><td>General AI chat</td><td>Flexible writing from prompts</td><td>Business profile, reusable product context, campaign organization, and result tracking</td></tr><tr><td>Marketing agencies</td><td>Expert strategy and hands-on service</td><td>Lower-cost self-serve support; less bespoke than an agency</td></tr></tbody></table></div><p class="field-hint" style="margin-top:9px">Category-level comparison. Validate named competitor features and pricing before external presentation.</p></section>
      <section class="panel feature-card"><h3>Expansion path</h3><div class="steps"><div class="step"><span class="step-num">1</span><div><strong>Prove the core workflow</strong><p>Test with one local-business segment. Learn which suggestions owners actually use.</p></div></div><div class="step"><span class="step-num">2</span><div><strong>Connect channels and data</strong><p>Add opt-in social publishing and analytics integrations; improve suggestions with consented business data.</p></div></div><div class="step"><span class="step-num">3</span><div><strong>Serve more businesses</strong><p>Add language and industry templates, multi-location support, teams, partner onboarding, and scalable account controls.</p></div></div></div></section>
      <section class="panel feature-card"><h3>Prototype scope and trust</h3><p>This build uses a local SQLite database. Gemini generation is optional and server-side; starter templates keep the demo usable without a key. Audience groups are hypotheses, analytics are manually entered, and owners should check offer margins and generated claims before use.</p></section>
    </div>`;
}
function settingsPage() {
  const b = board.business;
  return `${pageHead('Workspace details', 'Business profile', 'Keep your context current so the planner can make more relevant suggestions.', '')}<form id="businessForm" class="grid settings-grid"><section class="panel settings-panel"><h2>Business details</h2><p>Basic information used throughout your workspace.</p><div class="field"><label for="businessName">Business name *</label><input id="businessName" name="name" required value="${escapeHtml(b.name)}"></div><div class="field"><label for="businessCategory">Business type</label><input id="businessCategory" name="category" value="${escapeHtml(b.category)}"></div><div class="field"><label for="businessLocation">Location</label><input id="businessLocation" name="location" value="${escapeHtml(b.location)}"></div><div class="field"><label for="businessDescription">What do you offer?</label><textarea id="businessDescription" name="description">${escapeHtml(b.description)}</textarea></div></section><section class="panel settings-panel"><h2>Marketing preferences</h2><p>Set a practical goal, voice, and channel mix.</p><div class="field"><label for="businessGoal">Current priority</label><input id="businessGoal" name="goal" value="${escapeHtml(b.goal)}"></div><div class="field"><label for="businessChannels">Channels</label><input id="businessChannels" name="channels" value="${escapeHtml(b.channels)}"></div><div class="field"><label for="businessVoice">Brand voice</label><input id="businessVoice" name="voice" value="${escapeHtml(b.voice)}"></div><div class="field-grid"><div class="field"><label for="monthlyGoal">Monthly reach target</label><input id="monthlyGoal" name="monthly_goal" type="number" min="1" value="${Number(b.monthly_goal) || 5000}"></div><div class="field"><label for="currency">Currency code</label><select id="currency" name="currency">${['USD', 'CAD', 'GBP', 'EUR', 'AUD', 'INR'].map(c => `<option ${b.currency === c ? 'selected' : ''}>${c}</option>`).join('')}</select></div></div><button class="button button-primary" type="submit">Save profile</button></section></form><p class="notice">This is a local hackathon prototype with no sign-in. Do not enter sensitive customer data.</p>`;
}
function render() {
  if (!board) return;
  const views = { overview: overviewPage, campaigns: campaignsPage, planner: plannerPage, studio: studioPage, products: productsPage, audiences: audiencePage, analytics: analyticsPage, 'business-plan': businessPlanPage, settings: settingsPage };
  contentRoot.innerHTML = (views[activePage] || overviewPage)();
  bindPageInputs();
}
function bindPageInputs() {
  const search = $('#campaignSearch');
  if (search) search.addEventListener('input', () => { const selection = search.selectionStart; render(); const next = $('#campaignSearch'); next.focus(); next.setSelectionRange(selection, selection); });
  const filter = $('#campaignFilter');
  if (filter) filter.addEventListener('change', () => render());
}
function openModal(title, subtitle, body, footer = '', wide = false) {
  modalTrigger = document.activeElement;
  modalRoot.innerHTML = `<div class="modal-backdrop" data-action="modal-backdrop"><section class="modal ${wide ? 'wide' : ''}" role="dialog" aria-modal="true" aria-labelledby="modal-title"><div class="modal-head"><div><h2 id="modal-title" tabindex="-1">${escapeHtml(title)}</h2><p>${escapeHtml(subtitle)}</p></div><button class="close-button" data-action="close-modal" aria-label="Close">${icon('close')}</button></div>${body}${footer}</section></div>`;
  setTimeout(() => $('#modal-title')?.focus(), 0);
}
function closeModal() {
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
  const body = `<form id="campaignForm" data-id="${id || ''}"><div class="modal-body"><div class="field-grid"><div class="field"><label for="campaignName">Campaign name *</label><input id="campaignName" name="name" required value="${escapeHtml(defaults.name)}" placeholder="e.g. Friday pastry special"></div><div class="field"><label for="campaignProduct">Product or service</label><select id="campaignProduct" name="product_id"><option value="">Choose a product</option>${productOptions(defaults.product_id)}</select></div><div class="field"><label for="campaignGoal">Campaign goal</label><select id="campaignGoal" name="goal">${['Drive in-store visits', 'Promote a new product', 'Increase online orders', 'Grow repeat purchases', 'Build awareness', 'Collect inquiries'].map(x => `<option ${defaults.goal === x ? 'selected' : ''}>${x}</option>`).join('')}</select></div><div class="field"><label for="campaignChannel">Channel</label><select id="campaignChannel" name="channel">${['Instagram', 'Facebook', 'WhatsApp', 'Email', 'In store'].map(x => `<option ${defaults.channel === x ? 'selected' : ''}>${x}</option>`).join('')}</select></div><div class="field"><label for="campaignStart">Start date *</label><input id="campaignStart" type="date" name="start_date" required value="${escapeHtml(defaults.start_date)}"></div><div class="field"><label for="campaignEnd">End date *</label><input id="campaignEnd" type="date" name="end_date" required value="${escapeHtml(defaults.end_date)}"></div><div class="field"><label for="campaignAudience">Potential audience</label><input id="campaignAudience" name="audience" value="${escapeHtml(defaults.audience)}" placeholder="e.g. nearby office workers"></div><div class="field"><label for="campaignBudget">Planned budget</label><input id="campaignBudget" name="budget" type="number" min="0" step="0.01" value="${Number(defaults.budget) || 0}"></div><div class="field full"><label for="campaignOffer">Offer or promotion</label><input id="campaignOffer" name="offer" value="${escapeHtml(defaults.offer)}" placeholder="A bundle, benefit, or discount"></div><div class="field full"><label for="campaignContent">Campaign content</label><textarea id="campaignContent" name="content" placeholder="Write your content or use AI to draft it.">${escapeHtml(defaults.content)}</textarea></div><div class="field full"><label for="campaignNotes">Planning notes</label><textarea id="campaignNotes" name="notes" placeholder="What will you test or remember?">${escapeHtml(defaults.notes)}</textarea></div><div class="field full"><button class="button button-soft" type="button" data-action="draft-campaign-ai">${icon('spark')} Suggest campaign idea and copy</button><span class="field-hint">Suggestions are starting points; review claims, timing, and offer margins.</span></div></div></div><div class="modal-foot"><span class="field-hint">Saved to the local project database.</span><div class="modal-foot-right"><button class="button button-secondary" type="button" data-action="close-modal">Cancel</button><button class="button button-primary" type="submit">${id ? 'Save changes' : 'Save campaign'}</button></div></div></form>`;
  openModal(id ? 'Edit campaign' : 'Plan a campaign', `Build a practical promotion for ${board.business.name}.`, body, '', true);
}
function productModal(id = null) {
  const product = board.products.find(p => String(p.id) === String(id));
  const defaults = product || { name: '', category: '', price: 0, cost: 0, differentiator: '', description: '' };
  const body = `<form id="productForm" data-id="${id || ''}"><div class="modal-body"><div class="field"><label for="productName">Product or service name *</label><input id="productName" name="name" required placeholder="e.g. Seasonal lunch box" value="${escapeHtml(defaults.name)}"></div><div class="field-grid"><div class="field"><label for="productCategory">Category</label><input id="productCategory" name="category" placeholder="Food, retail, service" value="${escapeHtml(defaults.category)}"></div><div class="field"><label for="productPrice">Selling price</label><input id="productPrice" name="price" type="number" min="0" step="0.01" value="${Number(defaults.price) || 0}"></div><div class="field"><label for="productCost">Unit cost (optional)</label><input id="productCost" name="cost" type="number" min="0" step="0.01" value="${Number(defaults.cost) || 0}"></div><div class="field"><label for="productDifferentiator">What makes it special?</label><input id="productDifferentiator" name="differentiator" placeholder="Locally sourced, made to order..." value="${escapeHtml(defaults.differentiator)}"></div></div><div class="field"><label for="productDescription">Description</label><textarea id="productDescription" name="description" placeholder="What's included? Who is it for?">${escapeHtml(defaults.description)}</textarea></div></div><div class="modal-foot"><span class="field-hint">Cost is used only for a basic margin estimate.</span><div class="modal-foot-right"><button class="button button-secondary" type="button" data-action="close-modal">Cancel</button><button class="button button-primary" type="submit">${id ? 'Save changes' : 'Save product'}</button></div></div></form>`;
  openModal('Add a product or service', 'Build a useful, reusable catalog for campaign planning.', body);
}
function campaignDetail(id) {
  const c = board.campaigns.find(item => String(item.id) === String(id));
  if (!c) return;
  const body = `<div class="modal-body"><div class="detail-grid"><section class="detail-box"><h3>Campaign content</h3><p>${escapeHtml(c.content || 'No content draft yet.')}</p></section><section class="detail-box"><h3>Plan details</h3><div class="detail-meta"><div><span>Status</span><strong>${statusTag(c.status)}</strong></div><div><span>Goal</span><strong>${escapeHtml(c.goal)}</strong></div><div><span>Product</span><strong>${escapeHtml(c.product_name || 'Not selected')}</strong></div><div><span>Channel</span><strong>${escapeHtml(c.channel)}</strong></div><div><span>Audience</span><strong>${escapeHtml(c.audience || 'Not specified')}</strong></div><div><span>Budget</span><strong>${dollars(c.budget)}</strong></div><div><span>Offer</span><strong>${escapeHtml(c.offer || 'None')}</strong></div><div><span>Dates</span><strong>${localDate(c.start_date)} – ${localDate(c.end_date)}</strong></div></div></section></div><section class="detail-box" style="margin-top:12px"><h3>Record campaign results <span class="field-hint">(manual entry)</span></h3><form id="resultsForm" data-id="${c.id}"><div class="field-grid"><div class="field"><label>Reach</label><input name="reach" type="number" min="0" value="${Number(c.reach) || 0}"></div><div class="field"><label>Clicks or inquiries</label><input name="clicks" type="number" min="0" value="${Number(c.clicks) || 0}"></div><div class="field"><label>Orders</label><input name="orders" type="number" min="0" value="${Number(c.orders) || 0}"></div><div class="field"><label>Actual spend</label><input name="spend" type="number" min="0" step="0.01" value="${Number(c.spend) || 0}"></div></div><button class="button button-soft" type="submit">Save results</button></form></section><p class="notice">Metrics are manually entered; no social accounts are connected.</p></div>`;
  const nextStatus = c.status === 'completed' ? 'active' : 'completed';
  const footer = `<div class="modal-foot"><button class="button button-danger" data-action="delete-campaign" data-id="${c.id}">Delete</button><div class="modal-foot-right"><button class="button button-secondary" data-action="toggle-status" data-id="${c.id}" data-status="${nextStatus}">Mark ${nextStatus}</button><button class="button button-primary" data-action="edit-campaign" data-id="${c.id}">Edit campaign</button></div></div>`;
  openModal(c.name, `${c.channel} · ${localDate(c.start_date)} – ${localDate(c.end_date)}`, body, footer, true);
}
async function generate(mode, data) {
  return request('/api/generate', { method: 'POST', body: JSON.stringify({ mode, business: board.business, ...data }) });
}
function exportCampaigns() {
  const headers = ['Campaign', 'Product', 'Goal', 'Channel', 'Start', 'End', 'Status', 'Audience', 'Offer', 'Reach', 'Clicks', 'Orders', 'Spend'];
  const rows = board.campaigns.map(c => [c.name, c.product_name, c.goal, c.channel, c.start_date, c.end_date, c.status, c.audience, c.offer, c.reach, c.clicks, c.orders, c.spend]);
  const csv = [headers, ...rows].map(row => row.map(value => `"${String(value ?? '').replaceAll('"', '""')}"`).join(',')).join('\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
  const link = document.createElement('a'); link.href = url; link.download = 'marketmate-campaigns.csv'; link.click(); URL.revokeObjectURL(url);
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
      button.setAttribute('aria-expanded', String(open));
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
      const form = $('#campaignForm'), data = formObject(form), product = productById(data.product_id);
      button.disabled = true; button.textContent = 'Creating suggestion…';
      const result = await generate('campaign', { product: product || { name: data.product_name || '' }, goal: data.goal, channel: data.channel, audience: data.audience, offer: data.offer });
      $('#campaignName').value ||= result.idea || 'New campaign idea';
      $('#campaignAudience').value ||= result.audience || '';
      $('#campaignOffer').value ||= result.offer || '';
      $('#campaignContent').value = result.content || '';
      button.disabled = false; button.innerHTML = `${icon('spark')} Suggest campaign idea and copy`;
      showToast(result.warning || `Campaign idea drafted with ${result.source === 'gemini' ? 'Gemini' : 'starter templates'}.`); return;
    }
    if (action === 'generate-offers') {
      button.disabled = true; button.textContent = 'Generating…';
      const product = board.products[0] || {};
      try {
        studioOutput = { ...(await generate('offers', { product, productName: product.name })), mode: 'offers' };
      } finally {
        button.disabled = false;
        button.innerHTML = `${icon('spark')} Suggest offers`;
      }
      navigate('audiences'); return;
    }
    if (action === 'generate-audiences') {
      button.disabled = true; button.textContent = 'Generating…';
      const product = board.products[0] || {};
      studioOutput = { ...(await generate('audiences', { product, productName: product.name })), mode: 'audiences' };
      navigate('audiences'); return;
    }
    if (action === 'refresh-insight') {
      const output = await generate('insights', { campaigns: board.campaigns.map(({ name, reach, clicks, orders, spend, goal }) => ({ name, reach, clicks, orders, spend, goal })) });
      $('#recommendationText').textContent = output.text || 'Record results to build a useful comparison.';
      if (output.warning) showToast(output.warning); else showToast(`Review based on ${output.source === 'gemini' ? 'Gemini' : 'recorded'} data.`); return;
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
    if (action === 'export') { exportCampaigns(); return; }
  } catch (error) {
    showToast(error.message || 'Something went wrong.', true);
    const draftButton = $('[data-action="draft-campaign-ai"]');
    if (draftButton) { draftButton.disabled = false; draftButton.innerHTML = `${icon('spark')} Suggest campaign idea and copy`; }
  }
});

document.addEventListener('submit', async event => {
  const form = event.target;
  try {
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
    if (form.id === 'studioForm') {
      event.preventDefault(); studioContext = formObject(form);
      const product = productById(studioContext.product_id);
      const button = form.querySelector('[type="submit"]'); button.disabled = true; button.textContent = 'Writing a draft…';
      studioOutput = { ...(await generate('content', { ...studioContext, product: product || {}, productName: product?.name || '' })), mode: 'content' };
      render(); if (studioOutput.warning) showToast(studioOutput.warning); return;
    }
  } catch (error) { showToast(error.message || 'Could not save your changes.', true); }
});

document.addEventListener('keydown', event => { if (event.key === 'Escape') closeModal(); });

(async function init() {
  try { await refreshBoard(); }
  catch (error) {
    contentRoot.innerHTML = `<div class="panel empty"><strong>Could not connect to MarketMate</strong>${escapeHtml(error.message)}<p>Start the app with <code>python3 server.py</code> and reload this page.</p></div>`;
  }
})();
