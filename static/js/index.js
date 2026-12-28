'use strict';

// 运行配置由模板内联注入，静态资源本身不含模板语法，可被浏览器长期缓存
const ZUEL_CONFIG = window.ZUEL_CONFIG || {};
const STATIC_MODE = Boolean(ZUEL_CONFIG.staticMode);
const API_BASE = ZUEL_CONFIG.apiBase || 'api';
const CATEGORY_META = ZUEL_CONFIG.categoryMeta || {};
const SOURCE_GROUPS_CONFIG = Array.isArray(ZUEL_CONFIG.sourceGroups) ? ZUEL_CONFIG.sourceGroups : [];
const TIME_RANGES = Object.freeze({ 1: '今日', 3: '近3日', 5: '近5日', 7: '全部' });

// ── 全局状态：类别 × 单位 × 时间，维度内单选，维度间取交集 ──
let rawArticles = [];
let knownSources = [];
let knownSourceGroups = [];
let currentCategory = "";
let currentSource = "";
let currentTimeRange = 7;
let dailyMeta = normalizeDailyMeta({});
let regulationsTotal = 0;
let isRefreshing = false;
let refreshPollTimer = null;
let dataMeta = { last_update: '', is_stale: false, age_hours: null, data_status: '' };
let lastDataLoadedAt = 0;

// ── 深色模式 ──
function readStoredTheme(){
  try { return localStorage.getItem('zuel-theme'); } catch(e) { return null; }
}
function storeTheme(theme){
  try { localStorage.setItem('zuel-theme', theme); } catch(e) { /* 隐私模式禁用存储时仅本次会话生效 */ }
}
function syncThemeButton(theme){
  const btn = document.getElementById('btnTheme');
  if(!btn) return;
  btn.textContent = theme === 'dark' ? '☀️' : '🌙';
  btn.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
  btn.setAttribute('aria-label', theme === 'dark' ? '切换为浅色模式' : '切换为深色模式');
  btn.setAttribute('data-tooltip', '朝夕切换');
}
(function(){
  const h = new Date().getHours();
  const theme = document.documentElement.getAttribute('data-theme') || readStoredTheme() || (h >= 17 || h < 6 ? 'dark' : 'light');
  document.documentElement.setAttribute('data-theme', theme);
  syncThemeButton(theme);
})();
function toggleTheme(){
  const html = document.documentElement;
  const next = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  html.setAttribute('data-theme', next);
  storeTheme(next);
  const btn = document.getElementById('btnTheme');
  syncThemeButton(next);
  if(btn){
    btn.classList.remove('theme-pop');
    void btn.offsetWidth;
    btn.classList.add('theme-pop');
  }
}

// ── 分类元数据（由后端 config.CATEGORY_META 注入，前端不再另维护一份） ──
function getCategoryMeta(cat){
  return CATEGORY_META[cat] || { icon: '📄', tag_class: 'tag-other', tone: 'other' };
}
function getCategoryIcon(cat){ return getCategoryMeta(cat).icon; }
function getCategoryHint(cat){ return getCategoryMeta(cat).hint || ''; }
function getTagClass(cat){ return getCategoryMeta(cat).tag_class || 'tag-other'; }
function getCategoryTone(cat){
  const tone = getCategoryMeta(cat).tone;
  return /^[a-z]+$/.test(tone || '') ? tone : 'other';
}
const MAX_TITLE_CHARS = 60;
function clampTitle(raw){
  const text = raw == null ? '' : String(raw);
  const chars = Array.from(text);
  if(chars.length <= MAX_TITLE_CHARS) return text;
  return chars.slice(0, MAX_TITLE_CHARS - 1).join('').replace(/\s+$/, '') + '…';
}
function formatDate(ds){
  if(!ds) return ""; if(ds==="近日") return "近日";
  const d = String(ds).replace(/\//g,"-");
  if(/^\d{4}-\d{2}-\d{2}$/.test(d)){
    const n = new Date();
    const today = `${n.getFullYear()}-${String(n.getMonth()+1).padStart(2,'0')}-${String(n.getDate()).padStart(2,'0')}`;
    const y = new Date(n); y.setDate(y.getDate()-1);
    const ystr = `${y.getFullYear()}-${String(y.getMonth()+1).padStart(2,'0')}-${String(y.getDate()).padStart(2,'0')}`;
    if(d===today) return "今日"; if(d===ystr) return "昨日";
    var p = d.split("-");
    return p[0]+"年"+parseInt(p[1])+"月"+parseInt(p[2])+"日";
  }
  return d;
}

function getArticleCategory(article){
  return article && article.category ? String(article.category) : '未分类';
}

var _toastTimer = null;
function showToast(msg, type, duration){
  var t = document.getElementById('toast');
  if(!t) return;
  t.textContent = msg == null ? '' : String(msg);
  t.className = 'toast show' + (type ? ' ' + type : '');
  if (_toastTimer) clearTimeout(_toastTimer);
  _toastTimer = setTimeout(function(){t.classList.remove('show')}, duration || 3000);
}

// ── 原文链接校验 ──
function getSafeUrl(rawUrl){
  if(typeof rawUrl !== 'string') return null;
  const candidate = rawUrl.trim();
  if(!candidate) return null;
  try{
    const parsed = new URL(candidate, location.href);
    if(parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
    const host = parsed.hostname.toLowerCase();
    if(host !== 'zuel.edu.cn' && !host.endsWith('.zuel.edu.cn')) return null;
    return parsed.href;
  }catch(e){
    return null;
  }
}

// ── 全量加载 ──
function renderLoadingState(){
  const list = document.getElementById('articleList');
  if(list) list.innerHTML = '<div class="loading"><div class="spinner"></div>展卷中...</div>';
}

function renderLoadError(){
  const list = document.getElementById('articleList');
  if(list) list.innerHTML = '<div class="empty-state"><div class="icon">⚠️</div>残卷难展</div>';
}

function applySourceGroups(groups){
  knownSourceGroups = groups.filter(function(g){ return g && Array.isArray(g.sources) && g.sources.length; });
  knownSources = [];
  knownSourceGroups.forEach(function(g){ g.sources.forEach(function(n){ if(knownSources.indexOf(n) === -1) knownSources.push(n); }); });
  if(!knownSourceGroups.length && knownSources.length) knownSourceGroups = [{ label: '全部单位', sources: knownSources.slice() }];
}

async function loadSources(){
  if(SOURCE_GROUPS_CONFIG.length){
    applySourceGroups(SOURCE_GROUPS_CONFIG.map(function(g){ return { label: g[0], sources: g[1] }; }));
    renderSourceMenu();
    return;
  }
  try{
    const r = await fetch(`${API_BASE}/sources`);
    if(!r.ok) throw new Error('sources request failed');
    const data = await r.json();
    const groups = Array.isArray(data) ? {sources: data} : (data && typeof data === 'object' ? data : {});
    const all = new Set();
    Object.keys(groups).forEach(function(key){
      const arr = groups[key];
      if(Array.isArray(arr)) arr.forEach(function(name){ if(typeof name === 'string' && name) all.add(name); });
    });
    knownSources = Array.from(all);
    knownSourceGroups = knownSources.length ? [{ label: '全部单位', sources: knownSources.slice() }] : [];
    renderSourceMenu();
  }catch(e){
    if(!knownSources.length) renderSourceMenu();
  }
}

// 单位维度的可选数量：受“类别 + 时间”约束，但不受当前单位自身约束，便于平滑换一个单位比较。
function renderSourceMenu(){
  const menu = document.getElementById('srcMenu');
  if(!menu) return;
  const srcBtn = document.querySelector('.src-btn');
  if(srcBtn){
    srcBtn.classList.toggle('active', Boolean(currentSource));
    srcBtn.setAttribute('data-tooltip', currentSource ? '更换单位' : '筛选单位');
  }
  const scope = rawArticles.filter(function(a){
    return a && typeof a === 'object'
      && (!currentCategory || getArticleCategory(a) === currentCategory)
      && articleWithinDays(a, currentTimeRange);
  });
  const counts = Object.create(null);
  scope.forEach(function(a){ const s = String(a.source || ''); counts[s] = (counts[s] || 0) + 1; });
  const frag = document.createDocumentFragment();
  const head = document.createElement('div');
  head.className = 'src-menu-head';
  const title = document.createElement('span');
  title.textContent = '按单位筛选 · ' + knownSources.length + ' 个官网';
  head.appendChild(title);
  if(currentSource){
    const clear = document.createElement('button');
    clear.type = 'button'; clear.className = 'src-clear'; clear.textContent = '不限单位';
    clear.addEventListener('click', function(){ filterBySource(currentSource); });
    head.appendChild(clear);
  }
  frag.appendChild(head);
  knownSourceGroups.forEach(function(group){
    const sec = document.createElement('div'); sec.className = 'src-group';
    const h = document.createElement('div'); h.className = 'src-group-title';
    h.textContent = group.label + ' · ' + group.sources.length;
    sec.appendChild(h);
    const grid = document.createElement('div'); grid.className = 'src-group-list';
    group.sources.forEach(function(name){
      const cnt = counts[name] || 0;
      const active = currentSource === name;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'src-item' + (active ? ' active' : '') + (!cnt && !active ? ' is-empty' : '');
      btn.dataset.source = name;
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      btn.dataset.tooltip = name;
      const label = document.createElement('span'); label.className = 'src-name'; label.textContent = name;
      const num = document.createElement('span'); num.className = 'src-count'; num.textContent = String(cnt);
      btn.append(label, num);
      btn.addEventListener('click', function(){ filterBySource(name); });
      grid.appendChild(btn);
    });
    sec.appendChild(grid); frag.appendChild(sec);
  });
  menu.replaceChildren(frag);
}

// ── 今日潮汐：聚合与分类 / 单位 / 交叉三套细分映射，映射只接受普通对象与非负整数 ──
function toNonNegativeInt(value){
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
}
function parseDailyCountMap(raw){
  const map = Object.create(null);
  if(!raw || typeof raw !== 'object' || Array.isArray(raw)) return map;
  Object.keys(raw).forEach(function(key){
    const value = raw[key];
    if(key && typeof value === 'number' && Number.isSafeInteger(value) && value >= 0) map[key] = value;
  });
  return map;
}
function normalizeDailyMeta(raw){
  const dm = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
  const surge = toNonNegativeInt(dm.surge);
  const ebb = toNonNegativeInt(dm.ebb);
  return {
    date: dm.date == null ? '' : String(dm.date),
    surge: surge,
    ebb: ebb,
    net: surge - ebb,
    surge_by_category: parseDailyCountMap(dm.surge_by_category),
    ebb_by_category: parseDailyCountMap(dm.ebb_by_category),
    surge_by_source: parseDailyCountMap(dm.surge_by_source),
    ebb_by_source: parseDailyCountMap(dm.ebb_by_source),
    surge_by_category_source: parseDailyCountMap(dm.surge_by_category_source),
    ebb_by_category_source: parseDailyCountMap(dm.ebb_by_category_source)
  };
}
function dailyMapValue(map, key){
  if(!map || typeof map !== 'object' || typeof key !== 'string') return 0;
  if(!Object.prototype.hasOwnProperty.call(map, key)) return 0;
  const value = map[key];
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : 0;
}

async function loadAllData(){
  renderLoadingState();
  try{
    const [d] = await Promise.all([
      fetch(`${API_BASE}/articles`).then(function(r){
        if(!r.ok) throw new Error('articles request failed');
        return r.json();
      }),
      loadSources()
    ]);
    rawArticles = d && Array.isArray(d.articles) ? d.articles : [];
    dataMeta = {
      last_update: d && d.last_update ? String(d.last_update) : '',
      is_stale: Boolean(d && d.is_stale),
      age_hours: d && d.age_hours != null ? d.age_hours : null,
      data_status: d && d.data_status ? String(d.data_status) : ''
    };
    dailyMeta = normalizeDailyMeta(d && typeof d === 'object' ? d.daily : null);
    regulationsTotal = Math.max(0, Number(d && d.regulations_total) || 0);
    lastDataLoadedAt = Date.now();
    updateDataStatus();
    renderAll();
  }catch(e){
    renderLoadError();
  }
}

function formatLastUpdate(lastUpdate){
  if(!lastUpdate) return '尚未巡览';
  return String(lastUpdate).replace(/-/g,'.');
}

function updateLastUpdateText(){
  const last = document.getElementById('lastUpdate');
  if(!last) return;
  if(!dataMeta.last_update){
    last.textContent = '尚未巡览';
    last.removeAttribute('data-tooltip');
    return;
  }
  const full = formatLastUpdate(dataMeta.last_update);
  last.dataset.tooltip = '上次巡览 ' + full;
  // 320px 极窄屏只显示时分，避免与左侧品牌挤在一起；完整日期留在悬浮提示中
  if(window.innerWidth <= 350){
    const hm = String(dataMeta.last_update).split(' ')[1] || full;
    last.textContent = '巡于 ' + hm;
  }else{
    last.textContent = '巡于 ' + full;
  }
}

function updateDataStatus(){
  updateLastUpdateText();
  const banner = document.getElementById('staleBanner');
  if(!banner) return;
  if(dataMeta.is_stale){
    const staleText = document.getElementById('staleText');
    if(staleText){
      const when = '上次巡览：' + formatLastUpdate(dataMeta.last_update) + '。';
      const advice = STATIC_MODE
        ? '请稍候自动巡览，或稍后再来览潮。'
        : '可点「巡览」手动刷新，或稍候自动巡览。';
      staleText.textContent = when + '数据可能尚不完整，正在等候巡览补全；' + advice;
    }
    banner.classList.add('show');
  }else{
    banner.classList.remove('show');
  }
}

// ── 本地筛选与统计 ──
function getSearchTerm(){
  const input = document.getElementById('searchInput');
  return input && typeof input.value === 'string' ? input.value.trim().toLowerCase() : '';
}

// 时间窗口按北京时间自然日：全部比较 YYYY-MM-DD；无日期动态以 first_seen 的北京日期为准。
function beijingToday(){
  return new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
}
function shiftDayKey(day, offset){
  const d = new Date(day + 'T00:00:00Z');
  d.setUTCDate(d.getUTCDate() + offset);
  return d.toISOString().slice(0, 10);
}
function getArticleDay(a){
  const raw = a && a.date != null ? String(a.date).trim().replace(/\//g, '-') : '';
  if(/^\d{4}-\d{2}-\d{2}$/.test(raw)) return raw;
  if(raw === '近日' && a.first_seen) {
    const fs = String(a.first_seen).slice(0, 10);
    if(/^\d{4}-\d{2}-\d{2}$/.test(fs)) return fs;
  }
  return '';
}
function articleWithinDays(a, days){
  const range = TIME_RANGES[days] ? Number(days) : 7;
  const day = getArticleDay(a);
  if(!day) return false;
  const today = beijingToday();
  return day >= shiftDayKey(today, -(range - 1)) && day <= shiftDayKey(today, 1);
}
function getTimeLabel(days){ return TIME_RANGES[days] || TIME_RANGES[7]; }

function filterArticles(){
  const q = getSearchTerm();
  return rawArticles.filter(function(a){
    if(!a || typeof a !== 'object') return false;
    if(currentSource && a.source !== currentSource) return false;
    if(currentCategory && getArticleCategory(a) !== currentCategory) return false;
    if(!articleWithinDays(a, currentTimeRange)) return false;
    if(q){
      const title = a.title == null ? '' : String(a.title).toLowerCase();
      const source = a.source == null ? '' : String(a.source).toLowerCase();
      if(title.indexOf(q) === -1 && source.indexOf(q) === -1) return false;
    }
    return true;
  });
}

// 吸顶工具栏出现“当前筛选”条或换行时会变高；右栏固定位置随之同步，避免被工具栏盖住。
function syncRightPanelOffset(){
  const toolbar = document.querySelector('.sticky-toolbar');
  const panel = document.querySelector('.right-panel');
  if(!toolbar || !panel) return;
  const gap = window.innerHeight <= 710 ? 0.5 : 5.2;
  const top = Math.max(170, Math.ceil((toolbar.getBoundingClientRect().bottom + gap) * 10) / 10);
  document.documentElement.style.setProperty('--right-panel-top', top + 'px');
}

function renderAll(){
  updateActiveFilters();
  renderStats();
  renderArticles();
  requestAnimationFrame(syncRightPanelOffset);
}

// ── 分类胶囊轨道：渐隐与箭头随滚动位置显隐 ──
function updateCatRail(){
  const rail = document.getElementById('catRail');
  const scroller = document.getElementById('categoryList');
  if(!rail || !scroller) return;
  const max = Math.max(0, scroller.scrollWidth - scroller.clientWidth);
  rail.classList.toggle('show-prev', scroller.scrollLeft > 4);
  rail.classList.toggle('show-next', max - scroller.scrollLeft > 4);
}
function scrollCatRail(direction){
  const scroller = document.getElementById('categoryList');
  if(!scroller) return;
  const step = Math.max(150, Math.round(scroller.clientWidth * 0.72));
  scroller.scrollBy({ left: direction * step, behavior: 'smooth' });
}

// ── 移动端概览：日期/农历/巡潮 + 数量 + 比例条 + 可点击分类图例 ──
function renderMobileOverview(total, counts, cats, tide){
  const setText = function(id, text){ const el = document.getElementById(id); if(el) el.textContent = text; };
  setText('moTotal', String(total));
  setText('moCats', String(cats.length));
  const tideEl = document.getElementById('moTide');
  if(tideEl){
    tideEl.textContent = tide.icon + ' ' + tide.level;
    tideEl.style.color = tide.color;
  }
  const bar = document.getElementById('moBar');
  if(bar){
    const barFrag = document.createDocumentFragment();
    cats.forEach(function(cat, index){
      const seg = document.createElement('span');
      seg.className = 'mo-seg mo-tone-' + getCategoryTone(cat);
      seg.style.flexGrow = String(counts[cat]);
      seg.style.flexBasis = '0';
      seg.style.setProperty('--seg-delay', (Math.min(index, 8) * 55) + 'ms');
      barFrag.appendChild(seg);
    });
    bar.replaceChildren(barFrag);
    bar.setAttribute('aria-label', total > 0
      ? '分类占比：' + cats.map(function(cat){ return cat + ' ' + counts[cat] + ' 篇'; }).join('，')
      : '暂无分类数据');
  }
  const legend = document.getElementById('moLegend');
  if(legend){
    const frag = document.createDocumentFragment();
    if(!cats.length){
      const empty = document.createElement('span');
      empty.className = 'mo-empty';
      empty.textContent = '近期暂无分类数据';
      frag.appendChild(empty);
    }
    cats.forEach(function(cat, index){
      const active = currentCategory === cat;
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'mo-chip' + (active ? ' active' : '');
      chip.dataset.category = cat;
      chip.setAttribute('aria-pressed', active ? 'true' : 'false');
      const hint = getCategoryHint(cat);
      if(hint){ chip.dataset.tooltip = hint; chip.setAttribute('aria-label', cat + '：' + hint + '，' + counts[cat] + ' 篇'); }
      chip.style.setProperty('--chip-delay', (Math.min(index, 8) * 38) + 'ms');
      const dot = document.createElement('span');
      dot.className = 'mo-chip-dot mo-tone-' + getCategoryTone(cat);
      dot.setAttribute('aria-hidden', 'true');
      const icon = document.createElement('span');
      icon.className = 'mo-chip-icon';
      icon.setAttribute('aria-hidden', 'true');
      icon.textContent = getCategoryIcon(cat);
      const name = document.createElement('span');
      name.textContent = cat;
      const cnt = document.createElement('span');
      cnt.className = 'mo-chip-count';
      cnt.textContent = String(counts[cat]);
      chip.appendChild(dot);
      chip.appendChild(icon);
      chip.appendChild(name);
      chip.appendChild(cnt);
      chip.addEventListener('click', function(){ filterByCategory(chip, cat); });
      frag.appendChild(chip);
    });
    legend.replaceChildren(frag);
  }
}

// 潮汐口径：无筛选取聚合；只选分类取分类表；只选单位取单位表；两者皆选取“分类||单位”交叉表；缺项为 0。
// 时间窗口不参与潮汐：无论今日 / 近3日 / 近5日 / 全部，潮汐始终统计今日事件。
function getScopedDailyFlow(){
  const category = currentCategory || '';
  const source = currentSource || '';
  if(category && source){
    const key = category + '||' + source;
    return {
      surge: dailyMapValue(dailyMeta.surge_by_category_source, key),
      ebb: dailyMapValue(dailyMeta.ebb_by_category_source, key),
      scope: '分类：' + category + '，单位：' + source
    };
  }
  if(category){
    return {
      surge: dailyMapValue(dailyMeta.surge_by_category, category),
      ebb: dailyMapValue(dailyMeta.ebb_by_category, category),
      scope: '分类：' + category
    };
  }
  if(source){
    return {
      surge: dailyMapValue(dailyMeta.surge_by_source, source),
      ebb: dailyMapValue(dailyMeta.ebb_by_source, source),
      scope: '单位：' + source
    };
  }
  return {
    surge: toNonNegativeInt(dailyMeta.surge),
    ebb: toNonNegativeInt(dailyMeta.ebb),
    scope: '全部'
  };
}

function renderDailyFlow(){
  const flow = getScopedDailyFlow();
  const surge = flow.surge;
  const ebb = flow.ebb;
  const net = surge - ebb;
  const set = function(id, text){ const el = document.getElementById(id); if(el) el.textContent = text; };
  set('distSurge', '+' + surge);
  set('distEbb', '−' + ebb);
  set('moSurge', '+' + surge);
  set('moEbb', '−' + ebb);
  ['distNet', 'moNet'].forEach(function(id){
    const el = document.getElementById(id);
    if(!el) return;
    el.textContent = (net > 0 ? '+' : net < 0 ? '−' : '') + Math.abs(net);
    el.classList.toggle('positive', net > 0);
    el.classList.toggle('negative', net < 0);
  });
  const scopeLabel = '今日潮汐，当前范围：' + flow.scope + '（仅统计今日事件，不受发布时间筛选影响）';
  ['tideFlow', 'moFlow'].forEach(function(id){
    const el = document.getElementById(id);
    if(el) el.setAttribute('aria-label', scopeLabel);
  });
}

function renderStats(){
  // 分布口径 = 当前单位 × 当前时间窗口，刻意不应用“当前类别”，这样分类占比仍可作选择类别的参照。
  const distScope = rawArticles.filter(function(a){
    return a && typeof a === 'object'
      && (!currentSource || a.source === currentSource)
      && articleWithinDays(a, currentTimeRange);
  });
  const total = distScope.length;
  const counts = Object.create(null);
  distScope.forEach(function(a){
    const cat = getArticleCategory(a);
    counts[cat] = (counts[cat] || 0) + 1;
  });
  const cats = Object.keys(counts).filter(function(c){return counts[c] > 0;}).sort(function(a,b){
    if (a === '其他资讯') return 1;
    if (b === '其他资讯') return -1;
    return counts[b]-counts[a];
  });
  // 已选类别在新单位/时间下恰好为 0 时仍保留胶囊，避免“选了却看不见”的失焦。
  const pillCats = cats.slice();
  if(currentCategory && pillCats.indexOf(currentCategory) === -1){ counts[currentCategory] = 0; pillCats.push(currentCategory); }

  const categoryList = document.getElementById('categoryList');
  if(categoryList){
    const frag = document.createDocumentFragment();
    const allBtn = document.createElement('button');
    allBtn.type = 'button';
    allBtn.className = 'cat-pill' + (!currentCategory ? ' active' : '');
    allBtn.dataset.category = '';
    allBtn.setAttribute('aria-pressed', !currentCategory ? 'true' : 'false');
    allBtn.textContent = '全部';
    const allCount = document.createElement('span');
    allCount.className = 'count';
    allCount.textContent = String(total);
    allBtn.appendChild(allCount);
    allBtn.addEventListener('click', function(){ filterByCategory(allBtn, ''); });
    frag.appendChild(allBtn);

    pillCats.forEach(function(cat){
      const active = currentCategory === cat;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'cat-pill' + (active ? ' active' : '');
      btn.dataset.category = cat;
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      const hint = getCategoryHint(cat);
      if(hint){ btn.dataset.tooltip = hint; btn.setAttribute('aria-label', cat + '：' + hint + '，' + counts[cat] + ' 篇'); }
      btn.textContent = getCategoryIcon(cat) + ' ' + cat + ' ';
      const cnt = document.createElement('span');
      cnt.className = 'count';
      cnt.textContent = String(counts[cat]);
      btn.appendChild(cnt);
      btn.addEventListener('click', function(){ filterByCategory(btn, cat); });
      frag.appendChild(btn);
    });
    categoryList.replaceChildren(frag);
  }
  requestAnimationFrame(updateCatRail);

  // 时间窗口：各选项数量按“当前类别 × 当前单位”预估，方便直接比较不同窗口的规模。
  const timeBase = rawArticles.filter(function(a){
    return a && typeof a === 'object'
      && (!currentSource || a.source === currentSource)
      && (!currentCategory || getArticleCategory(a) === currentCategory);
  });
  document.querySelectorAll('.time-pill').forEach(function(btn){
    const days = Number(btn.dataset.days) || 7;
    const cnt = timeBase.filter(function(a){ return articleWithinDays(a, days); }).length;
    const count = document.createElement('span');
    count.className = 'time-count';
    count.textContent = String(cnt);
    btn.replaceChildren(document.createTextNode(getTimeLabel(days)), count);
    const active = currentTimeRange === days;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    btn.dataset.tooltip = days === 7 ? '当前全部收录' : getTimeLabel(days) + '内发布';
  });
  renderSourceMenu();

  const categoryDist = document.getElementById('categoryDist');
  if(categoryDist){
    const frag = document.createDocumentFragment();
    if(!cats.length){
      const empty = document.createElement('div'); empty.className = 'dist-empty'; empty.textContent = '当期暂无资讯入账';
      frag.appendChild(empty);
    }
    cats.forEach(function(cat){
      const cnt = counts[cat];
      const pct = total > 0 ? Math.round(cnt / total * 100) : 0;
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'stat-item dist-item' + (currentCategory === cat ? ' is-current' : '');
      row.dataset.tooltip = '按「' + cat + '」筛选';
      row.setAttribute('aria-pressed', currentCategory === cat ? 'true' : 'false');
      const label = document.createElement('span');
      label.className = 'label';
      label.textContent = getCategoryIcon(cat) + ' ' + cat;
      const value = document.createElement('span');
      value.className = 'value';
      value.textContent = cnt + ' (' + pct + '%)';
      row.appendChild(label);
      row.appendChild(value);
      row.addEventListener('click', function(){ filterByCategory(null, cat); });
      frag.appendChild(row);
    });
    categoryDist.replaceChildren(frag);
  }

  const distTotal = document.getElementById('distTotal');
  if(distTotal) distTotal.textContent = String(total);
  const distCats = document.getElementById('distCats');
  if(distCats) distCats.textContent = String(cats.length);

  // 巡潮始终观察 7 日信息量（可按单位），不因切到“今日”而把正常的一天误判为低潮。
  const tideScope = rawArticles.filter(function(a){
    return a && typeof a === 'object' && (!currentSource || a.source === currentSource);
  });
  const tide = getTide(tideScope.length);
  const statTide = document.getElementById('statTide');
  if(statTide){
    statTide.textContent = tide.icon + ' ' + tide.level;
    statTide.style.color = tide.color;
  }
  renderDailyFlow();
  const moTotalLabel = document.getElementById('moTotalLabel');
  if(moTotalLabel) moTotalLabel.textContent = currentTimeRange === 7 ? '全部今存' : getTimeLabel(currentTimeRange) + '今存';
  renderMobileOverview(total, counts, cats, tide);
}

function renderEmptyState(list){
  const stale = Boolean(dataMeta.is_stale);
  const box = document.createElement('div');
  box.className = 'empty-state' + (stale ? ' stale-empty' : '');
  const icon = document.createElement('div');
  icon.className = 'icon';
  icon.textContent = '🏮';
  const title = document.createElement('div');
  title.className = 'empty-title';
  const hint = document.createElement('div');
  hint.className = 'empty-hint';
  if(stale){
    title.textContent = '潮信未及，卷帙待全';
    hint.textContent = '数据可能尚不完整，当前筛选下暂无可见简讯，并不代表确无通知；请稍后再览。';
  }else if(rawArticles.length === 0){
    title.textContent = '简讯待巡';
    hint.textContent = '近期尚无汇总简讯，且待巡览。';
  }else{
    title.textContent = '未觅得相符简讯';
    hint.textContent = '可更换关键词，或清除筛选后再览。';
  }
  box.appendChild(icon);
  box.appendChild(title);
  box.appendChild(hint);
  list.replaceChildren(box);
}

function renderArticles(){
  const list = document.getElementById('articleList');
  if(!list) return;
  const arts = filterArticles();
  if(!arts.length){
    renderEmptyState(list);
    return;
  }
  const frag = document.createDocumentFragment();
  arts.forEach(function(a, index){
    const cat = getArticleCategory(a);
    const card = document.createElement('div');
    card.className = 'article-card';
    // 前 10 张错峰入场，之后的卡片同时收束，既丝滑又不拖慢长列表
    card.style.setProperty('--enter-delay', (Math.min(index, 9) * 28) + 'ms');

    const title = document.createElement('div');
    title.className = 'title';
    const safeUrl = getSafeUrl(a.url);
    const fullTitle = a.title == null ? '' : String(a.title);
    const titleText = clampTitle(fullTitle);
    if(safeUrl){
      // 标题即唯一可聚焦链接，::after 覆盖整卡作为点击区；不再嵌套第二个可交互元素
      const link = document.createElement('a');
      link.href = safeUrl;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = titleText;
      // 页面仍按最长 60 字用 … 收束，但数据与悬停提示保留完整标题
      if(titleText !== fullTitle) link.dataset.tooltip = fullTitle;
      title.appendChild(link);
    }else{
      title.textContent = titleText;
      if(titleText !== fullTitle) title.dataset.tooltip = fullTitle;
      card.classList.add('is-unlinked');
    }

    const meta = document.createElement('div');
    meta.className = 'meta';

    const tag = document.createElement('span');
    tag.className = 'tag ' + getTagClass(cat);
    tag.textContent = getCategoryIcon(cat) + ' ' + cat;
    meta.appendChild(tag);

    const source = document.createElement('span');
    source.className = 'source';
    source.textContent = a.source == null ? '' : String(a.source);
    meta.appendChild(source);

    const date = document.createElement('span');
    date.className = 'date';
    date.textContent = formatDate(a.date);
    meta.appendChild(date);

    if(safeUrl){
      const more = document.createElement('span');
      more.className = 'visit-link';
      more.setAttribute('aria-hidden', 'true');
      more.textContent = '展卷 →';
      meta.appendChild(more);
    }

    card.appendChild(title);
    card.appendChild(meta);
    frag.appendChild(card);
  });
  list.replaceChildren(frag);
}

function updateActiveFilters(){
  const wrap = document.getElementById('activeFilters');
  const ca = document.getElementById('chipCategory');
  const cs = document.getElementById('chipSource');
  const ct = document.getElementById('chipTime');
  if(!wrap || !ca || !cs) return;
  let show = false;
  if(currentCategory){
    const hint = getCategoryHint(currentCategory);
    ca.textContent = currentCategory;
    if(hint) ca.dataset.tooltip = hint; else ca.removeAttribute('data-tooltip');
    ca.setAttribute('aria-label', '分类：' + currentCategory + (hint ? '，' + hint : ''));
    ca.style.display = 'inline-block';
    show = true;
  }else{
    ca.style.display = 'none';
    ca.removeAttribute('data-tooltip');
    ca.removeAttribute('aria-label');
  }
  if(currentSource){
    cs.textContent = currentSource;
    cs.removeAttribute('data-tooltip');
    cs.setAttribute('aria-label', '单位：' + currentSource);
    cs.style.display = 'inline-block';
    show = true;
  }else{
    cs.style.display = 'none';
    cs.removeAttribute('data-tooltip');
    cs.removeAttribute('aria-label');
  }
  if(ct){
    if(currentTimeRange !== 7){
      const timeLabel = getTimeLabel(currentTimeRange);
      ct.textContent = timeLabel;
      ct.removeAttribute('data-tooltip');
      ct.setAttribute('aria-label', '发布时间：' + timeLabel);
      ct.style.display = 'inline-block';
      show = true;
    }else{
      ct.style.display = 'none';
      ct.removeAttribute('data-tooltip');
      ct.removeAttribute('aria-label');
    }
  }
  wrap.style.display = show ? 'flex' : 'none';
  requestAnimationFrame(syncRightPanelOffset);
}

function filterByCategory(btn, cat){
  cat = cat || '';
  if(cat === '' || currentCategory === cat) currentCategory = '';
  else currentCategory = cat;
  updateActiveFilters();
  renderStats();
  renderArticles();
}

function setSourceMenuOpen(open){
  const menu = document.getElementById('srcMenu');
  const btn = document.querySelector('.src-btn');
  if(menu) menu.classList.toggle('show', open);
  if(btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
}

function toggleSrcMenu(){
  const menu = document.getElementById('srcMenu');
  if(menu) setSourceMenuOpen(!menu.classList.contains('show'));
}

function filterBySource(source){
  if(currentSource === source) currentSource = '';
  else currentSource = source;
  setSourceMenuOpen(false);
  const srcBtn = document.querySelector('.src-btn');
  if(srcBtn) srcBtn.classList.toggle('active', Boolean(currentSource));
  document.querySelectorAll('.src-item').forEach(function(btn){
    const active = btn.dataset.source === currentSource;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
  });
  updateActiveFilters();
  renderStats();
  renderArticles();
}

function filterByTime(days){
  days = Number(days);
  if(!TIME_RANGES[days]) return;
  currentTimeRange = days;
  updateActiveFilters();
  renderStats();
  renderArticles();
}

function clearFilters(){
  currentCategory = '';
  currentSource = '';
  currentTimeRange = 7;
  const srcBtn = document.querySelector('.src-btn');
  if(srcBtn) srcBtn.classList.remove('active');
  document.querySelectorAll('.src-item').forEach(function(btn){
    btn.classList.remove('active');
    btn.setAttribute('aria-pressed', 'false');
  });
  updateActiveFilters();
  renderStats();
  renderArticles();
}

document.addEventListener('click', function(e){
  const menu = document.getElementById('srcMenu');
  if(!menu) return;
  if(!e.target || typeof e.target.closest !== 'function' || !e.target.closest('.src-dropdown')){
    setSourceMenuOpen(false);
  }
});

// ── 搜索 ──
var searchTimer;
function debounceSearch(){
  clearTimeout(searchTimer);
  searchTimer = setTimeout(function(){ renderArticles(); }, 300);
}

// ── 手动巡览（仅动态模式） ──
var _refreshStartTime = 0;
function fmtElapsed(sec) {
  if (sec < 60) return sec + '秒';
  var m = Math.floor(sec / 60), s = Math.round(sec % 60);
  return m + '分' + s + '秒';
}

function restoreRefreshUI(){
  const btn = document.getElementById('btnRefresh');
  if(btn){
    btn.disabled = false;
    btn.classList.remove('spinning');
  }
  const banner = document.getElementById('refreshBanner');
  if(banner) banner.classList.remove('show');
}

function finishRefresh(){
  if(refreshPollTimer){
    clearTimeout(refreshPollTimer);
    refreshPollTimer = null;
  }
  isRefreshing = false;
  restoreRefreshUI();
}

function buildRefreshSummaryMessage(summary, elapsed){
  const s = summary || {};
  if(s.ok === false){
    let msg = s.error || '巡览有阻，已保留上次缓存';
    if(s.total != null) msg += ' · 今存' + s.total;
    return { type: 'error', msg: msg };
  }
  let msg = '巡毕';
  if(s.added != null) msg += ' · 迎新' + s.added;
  if(s.deleted != null && s.deleted > 0) msg += ' · 除旧' + s.deleted;
  if(s.total != null) msg += ' · 今存' + s.total;
  if(elapsed) msg += ' · 耗' + elapsed;
  return { type: '', msg: msg };
}

async function refreshData(){
  if(STATIC_MODE) return;
  if(isRefreshing){ showToast('巡览中，请稍候...','warning'); return; }
  const btn = document.getElementById('btnRefresh');
  if(!btn) return;
  const banner = document.getElementById('refreshBanner');
  btn.disabled = true;
  btn.classList.add('spinning');
  if(banner) banner.classList.add('show');
  try{
    const r = await fetch(`${API_BASE}/refresh`, {method:'POST'});
    let d = null;
    try{ d = await r.json(); }catch(parseError){ d = null; }
    if(d && d.status === 'started'){
      isRefreshing = true;
      _refreshStartTime = Date.now();
      showToast('诸站巡览中，约需片刻...','warning');
      refreshPollTimer = setTimeout(pollRefreshStatus, 2000);
      return;
    }
    restoreRefreshUI();
    if(d && d.status === 'busy'){
      showToast(d.message || '巡览中，请稍候...','warning');
    }else if(d && d.status === 'cooldown'){
      showToast(d.message || '巡览正酣，请稍候再试','warning');
    }else{
      showToast((d && d.message) || '巡览有阻','error');
    }
  }catch(e){
    restoreRefreshUI();
    showToast('巡览有阻','error');
  }
}

async function pollRefreshStatus(){
  refreshPollTimer = null;
  if(!isRefreshing) return;
  let d;
  try{
    const r = await fetch(`${API_BASE}/refresh-status`);
    if(!r.ok) throw new Error('refresh-status request failed');
    d = await r.json();
    if(!d || typeof d !== 'object') throw new Error('invalid refresh status');
  }catch(e){
    if(isRefreshing){
      finishRefresh();
      showToast('巡览有阻','error');
    }
    return;
  }
  if(!isRefreshing) return;
  if(d.is_refreshing){
    refreshPollTimer = setTimeout(pollRefreshStatus, 2000);
    return;
  }
  finishRefresh();
  const elapsed = _refreshStartTime ? fmtElapsed((Date.now() - _refreshStartTime) / 1000) : '';
  const notice = buildRefreshSummaryMessage(d.summary || {}, elapsed);
  showToast(notice.msg, notice.type, 8000);
  await loadAllData();
}

// ── 节日系统 ──
var LUNAR_FESTIVALS = {
  '春节': '🏮', '元宵节': '🏮', '龙抬头': '🐉', '上巳节': '🌸',
  '端午节': '🐉', '七夕节': '❤️', '中元节': '🕯️', '中秋节': '🥮',
  '重阳节': '🌄', '腊八节': '🏮', '小年': '🏮', '除夕': '🏮', '清明': '🍃',
};
var SOLAR_FESTIVALS = {
  '元旦': '🎉', '妇女节': '👩', '植树节': '🌳',
  '劳动节': '💪', '青年节': '🌟', '护士节': '💉', '儿童节': '🧒',
  '建军节': '🎖️', '教师节': '🍎', '国庆节': '🚩',
  '记者节': '📰', '二七纪念日': '📜', '五卅纪念日': '📜',
  '七七抗战纪念日': '📜', '九三抗战胜利纪念日': '🎗️', '九一八纪念日': '📜',
  '抗日战争胜利纪念日': '🎗️', '烈士纪念日': '💐', '国家公祭日': '🕯️',
  '台湾光复纪念日': '🚩',
};

function formatFestivals(jq, jn, jieri) {
  var solarExtra = '', lunarExtra = '';
  if (!jq) jq = ''; if (!jn) jn = ''; if (!jieri || jieri == '无') jieri = '';
  var isTermDay = jq && jn && (jn == jq || jn == jq+'第一天' || jn == jq+'第1天' || jn == '节气');
  if (jieri) {
    if (SOLAR_FESTIVALS[jieri]) {
      solarExtra += ' · ' + SOLAR_FESTIVALS[jieri] + jieri;
    } else {
      var lKey = jieri;
      if (!LUNAR_FESTIVALS[lKey] && lKey.endsWith('节')) lKey = lKey.slice(0, -1);
      if (LUNAR_FESTIVALS[lKey]) {
        lunarExtra += ' · ' + LUNAR_FESTIVALS[lKey] + lKey;
      }
    }
  }
  if (isTermDay && !SOLAR_FESTIVALS[jieri]) {
    var prefix = jq == '冬至' ? '❄️' : '';
    lunarExtra += ' · ' + prefix + jq;
  }
  return { solarExtra: solarExtra, lunarExtra: lunarExtra };
}

// ── 农历与二十四节气：数据源自香港天文台官方年表，由 scripts/update_calendar.py 生成 ──
var ZUEL_CALENDAR = window.ZUEL_CALENDAR_DATA || { coverage: [1901, 2100], lunarStarts: [], lunarMonthCodes: '', solarTerms: '' };
var lunarMonths = ['正', '二', '三', '四', '五', '六', '七', '八', '九', '十', '冬', '腊'];
var lunarDays = ['初一', '初二', '初三', '初四', '初五', '初六', '初七', '初八', '初九', '初十', '十一', '十二', '十三', '十四', '十五', '十六', '十七', '十八', '十九', '二十', '廿一', '廿二', '廿三', '廿四', '廿五', '廿六', '廿七', '廿八', '廿九', '三十'];
var jieqiNames = ['小寒', '大寒', '立春', '雨水', '惊蛰', '春分', '清明', '谷雨', '立夏', '小满', '芒种', '夏至', '小暑', '大暑', '立秋', '处暑', '白露', '秋分', '寒露', '霜降', '立冬', '小雪', '大雪', '冬至'];
var CALENDAR_START_YEAR = 1901;
var CALENDAR_END_YEAR = 2100;

function getLunar(y, m, d){
  if(!Number.isInteger(y) || !Number.isInteger(m) || !Number.isInteger(d)) return '';
  if(y < CALENDAR_START_YEAR || y > CALENDAR_END_YEAR || m < 1 || m > 12 || d < 1 || d > 31) return '';
  const target = Date.UTC(y, m - 1, d), check = new Date(target);
  if(check.getUTCFullYear() !== y || check.getUTCMonth() !== m - 1 || check.getUTCDate() !== d) return '';
  const starts = ZUEL_CALENDAR.lunarStarts || [], codes = ZUEL_CALENDAR.lunarMonthCodes || '';
  if(!starts.length || codes.length !== starts.length) return '';
  const offset = Math.round((target - Date.UTC(CALENDAR_START_YEAR, 0, 1)) / 86400000);
  if(offset < starts[0]) return '';
  // 二分查找不超过目标日期的最近一个月首（2475 条只需约 12 次比较）
  let lo = 0, hi = Math.min(starts.length, codes.length) - 1;
  while(lo < hi){
    const mid = (lo + hi + 1) >> 1;
    if(starts[mid] <= offset) lo = mid; else hi = mid - 1;
  }
  const dayIndex = offset - starts[lo];
  const code = parseInt(codes.charAt(lo), 36);
  if(!(code >= 0 && code < 24) || dayIndex < 0 || dayIndex > 29) return '';
  const month = Math.floor(code / 2) + 1;
  const leap = (code & 1) === 1;
  return (leap ? '闰' : '') + lunarMonths[month - 1] + '月' + lunarDays[dayIndex];
}

function getJieqi(y, m, d){
  if(!Number.isInteger(y) || !Number.isInteger(m) || !Number.isInteger(d)) return '';
  if(y < CALENDAR_START_YEAR || y > CALENDAR_END_YEAR || m < 1 || m > 12 || d < 1 || d > 31) return '';
  const table = ZUEL_CALENDAR.solarTerms || '';
  if(table.length !== (CALENDAR_END_YEAR - CALENDAR_START_YEAR + 1) * 24) return '';
  const base = (y - CALENDAR_START_YEAR) * 24 + (m - 1) * 2;
  for(let k = 0; k < 2; k++){
    if(parseInt(table.charAt(base + k), 36) === d) return jieqiNames[(m - 1) * 2 + k];
  }
  return '';
}

function getTide(n){
  if(n>=350) return {level:'风暴潮',icon:'🌊',color:'var(--tide-storm)'};
  if(n>=200) return {level:'巨潮',icon:'🌊',color:'var(--tide-giant)'};
  if(n>=100) return {level:'大潮',icon:'🌊',color:'var(--tide-high)'};
  if(n>=50) return {level:'中潮',icon:'🌊',color:'var(--tide-mid)'};
  return {level:'小潮',icon:'🌊',color:'var(--tide-low)'};
}

// ── 本地农历与节气（香港天文台官方年表，先同步渲染保证零等待） ──
const OFFICIAL_LUNAR_API = 'https://data.weather.gov.hk/weatherAPI/opendata/lunardate.php?date=';
const OFFICIAL_LUNAR_CACHE_KEY = 'zuel-lunar-official-v1';
const OFFICIAL_LUNAR_TIMEOUT_MS = 3000;
let currentLunarTerm = '';

function renderLunarDate(lunarText, source){
  const text = lunarText + (currentLunarTerm ? ' · ' + currentLunarTerm : '');
  ['statLunar', 'moLunar'].forEach(function(id){
    const el = document.getElementById(id);
    if(!el) return;
    el.textContent = text;
    el.dataset.lunarSource = source;
    el.dataset.tooltip = source === 'official-api' ? '天文台已校准' : '天文台官方年表';
  });
}

// 官方接口返回繁体与传统月名：閏→闰、十一月→冬月、十二月→腊月；同时严格校验格式，拒绝错误页或异常内容
function normalizeOfficialLunar(payload){
  if(!payload || typeof payload !== 'object' || typeof payload.LunarDate !== 'string') return null;
  let label = payload.LunarDate.trim();
  if(label.charAt(0) === '閏') label = '闰' + label.slice(1);
  if(label.indexOf('十一月') === 0) label = '冬月' + label.slice(3);
  else if(label.indexOf('十二月') === 0) label = '腊月' + label.slice(3);
  let leap = false;
  if(label.charAt(0) === '闰'){ leap = true; label = label.slice(1); }
  const months = ['正月', '二月', '三月', '四月', '五月', '六月', '七月', '八月', '九月', '十月', '冬月', '腊月'];
  for(let i = 0; i < months.length; i++){
    const month = months[i];
    if(label.indexOf(month) === 0){
      const day = label.slice(month.length);
      if(lunarDays.indexOf(day) !== -1) return (leap ? '闰' : '') + month + day;
    }
  }
  return null;
}

function readOfficialLunarCache(dateKey){
  try{
    const raw = sessionStorage.getItem(OFFICIAL_LUNAR_CACHE_KEY);
    if(!raw) return null;
    const cached = JSON.parse(raw);
    if(!cached || cached.date !== dateKey) return null;
    return normalizeOfficialLunar({ LunarDate: cached.label });
  }catch(e){ return null; }
}

function cacheOfficialLunar(dateKey, label){
  try{ sessionStorage.setItem(OFFICIAL_LUNAR_CACHE_KEY, JSON.stringify({ date: dateKey, label: label })); }catch(e){ /* 存储不可用时不影响校准 */ }
}

async function calibrateOfficialLunar(dateKey){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(dateKey)) return;
  if(typeof fetch !== 'function' || typeof AbortController === 'undefined') return;
  const controller = new AbortController();
  const timer = setTimeout(function(){ controller.abort(); }, OFFICIAL_LUNAR_TIMEOUT_MS);
  try{
    const response = await fetch(OFFICIAL_LUNAR_API + encodeURIComponent(dateKey), {
      method: 'GET', mode: 'cors', credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer',
      headers: { Accept: 'application/json' }, signal: controller.signal
    });
    if(!response.ok) return;
    const body = await response.text();
    let payload;
    try{ payload = JSON.parse(body); }catch(e){ return; } // HKO 对超范围日期返回 HTTP 200 的纯文本 Not Available
    const label = normalizeOfficialLunar(payload);
    if(!label) return;
    cacheOfficialLunar(dateKey, label);
    renderLunarDate(label, 'official-api');
  }catch(e){
    // 超时、断网、跨域失败或接口变更时静默保留官方年表算出的本地结果
  }finally{
    clearTimeout(timer);
  }
}

function initLocalCalendar(){
  const now = new Date();
  const y = now.getFullYear(), m = now.getMonth() + 1, d = now.getDate();
  const pad = function(n){ return (n < 10 ? '0' : '') + n; };
  const dateStr = y + '.' + pad(m) + '.' + pad(d);
  const dateKey = y + '-' + pad(m) + '-' + pad(d);
  currentLunarTerm = getJieqi(y, m, d);
  const dateEl = document.getElementById('statDate');
  const moDate = document.getElementById('moDate');
  if(dateEl) dateEl.textContent = dateStr;
  if(moDate) moDate.textContent = dateStr;
  renderLunarDate(getLunar(y, m, d) || '农历待考', 'official-table');
  const cached = readOfficialLunarCache(dateKey);
  if(cached) renderLunarDate(cached, 'official-api');
  else calibrateOfficialLunar(dateKey);
}

function initCatRailControls(){
  const scroller = document.getElementById('categoryList');
  const prev = document.getElementById('catPrev');
  const next = document.getElementById('catNext');
  if(scroller) scroller.addEventListener('scroll', updateCatRail, { passive: true });
  if(prev) prev.addEventListener('click', function(){ scrollCatRail(-1); });
  if(next) next.addEventListener('click', function(){ scrollCatRail(1); });
}

// ── 悬浮快捷坞：默认一枚“潮”印，点按展开“新章 / 典藏 / 凡例”，再点或点外部收拢 ──
function initFloatDock(){
  const dock = document.getElementById('floatDock');
  const toggle = document.getElementById('floatToggle');
  const menu = document.getElementById('floatMenu');
  if(!dock || !toggle || !menu) return;
  const links = Array.from(menu.querySelectorAll('a'));
  function setOpen(open){
    dock.classList.toggle('open', open);
    toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    toggle.setAttribute('aria-label', open ? '收拢常用入口' : '展开常用入口');
    toggle.dataset.tooltip = open ? '收拢入口' : '展开入口';
    links.forEach(function(a){
      a.tabIndex = open ? 0 : -1;
      a.setAttribute('aria-hidden', open ? 'false' : 'true');
    });
  }
  setOpen(false);
  toggle.addEventListener('click', function(e){ e.stopPropagation(); setOpen(!dock.classList.contains('open')); });
  document.addEventListener('click', function(e){
    if(dock.classList.contains('open') && !dock.contains(e.target)) setOpen(false);
  });
  document.addEventListener('keydown', function(e){
    if(e.key === 'Escape' && dock.classList.contains('open')){ setOpen(false); toggle.focus(); }
  });
}

// ── 启 ──
(function initPage(){
  initLocalCalendar();
  initCatRailControls();
  initFloatDock();
  syncRightPanelOffset();
  if(window.ResizeObserver){
    const toolbar = document.querySelector('.sticky-toolbar');
    if(toolbar) new ResizeObserver(syncRightPanelOffset).observe(toolbar);
  }
  updateDataStatus();
  loadAllData();
})();
window.addEventListener('resize', function(){
  updateLastUpdateText();
  updateCatRail();
  syncRightPanelOffset();
});
document.addEventListener('visibilitychange', function(){
  // 回到标签页时若距上次成功加载不足 60 秒则复用内存数据，避免无谓重绘与闪烁
  if(!document.hidden && !isRefreshing && Date.now() - lastDataLoadedAt > 60000) loadAllData();
});
