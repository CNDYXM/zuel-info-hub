'use strict';

// 运行配置由模板内联注入，静态资源本身不含模板语法，可被浏览器长期缓存
const ZUEL_CONFIG = window.ZUEL_CONFIG || {};
const STATIC_MODE = Boolean(ZUEL_CONFIG.staticMode);
const API_BASE = ZUEL_CONFIG.apiBase || 'api';
const CATEGORY_META = ZUEL_CONFIG.categoryMeta || {};

// ── 全局状态 ──
let rawArticles = [];
let knownSources = [];
let currentCategory = "";
let currentSource = "";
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
  btn.title = theme === 'dark' ? '朝夕切换（当前深色）' : '朝夕切换（当前浅色）';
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

async function loadSources(){
  try{
    const r = await fetch(`${API_BASE}/sources`);
    if(!r.ok) throw new Error('sources request failed');
    const data = await r.json();
    const groups = Array.isArray(data) ? {sources: data} : (data && typeof data === 'object' ? data : {});
    const all = new Set();
    Object.keys(groups).forEach(function(key){
      const arr = groups[key];
      if(Array.isArray(arr)){
        arr.forEach(function(name){
          if(typeof name === 'string' && name) all.add(name);
        });
      }
    });
    knownSources = Array.from(all);
    renderSourceMenu();
  }catch(e){
    if(!knownSources.length) renderSourceMenu();
  }
}

function renderSourceMenu(){
  const menu = document.getElementById('srcMenu');
  if(!menu) return;
  const frag = document.createDocumentFragment();
  knownSources.forEach(function(name){
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'src-item' + (currentSource === name ? ' active' : '');
    btn.textContent = name;
    btn.dataset.source = name;
    btn.setAttribute('aria-pressed', currentSource === name ? 'true' : 'false');
    btn.addEventListener('click', function(){ filterBySource(name); });
    frag.appendChild(btn);
  });
  menu.replaceChildren(frag);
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
    last.removeAttribute('title');
    return;
  }
  const full = formatLastUpdate(dataMeta.last_update);
  last.title = '上次成功巡览：' + full;
  // 320px 极窄屏只显示时分，避免与左侧品牌挤在一起；完整日期留在 title 中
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

function filterArticles(){
  const q = getSearchTerm();
  return rawArticles.filter(function(a){
    if(!a || typeof a !== 'object') return false;
    if(currentSource && a.source !== currentSource) return false;
    if(currentCategory && getArticleCategory(a) !== currentCategory) return false;
    if(q){
      const title = a.title == null ? '' : String(a.title).toLowerCase();
      const source = a.source == null ? '' : String(a.source).toLowerCase();
      if(title.indexOf(q) === -1 && source.indexOf(q) === -1) return false;
    }
    return true;
  });
}

function renderAll(){
  renderStats();
  renderArticles();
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

function renderStats(){
  const scoped = rawArticles.filter(function(a){
    return a && typeof a === 'object' && (!currentSource || a.source === currentSource);
  });
  const total = scoped.length;
  const counts = Object.create(null);
  scoped.forEach(function(a){
    const cat = getArticleCategory(a);
    counts[cat] = (counts[cat] || 0) + 1;
  });
  const cats = Object.keys(counts).filter(function(c){return counts[c] > 0;}).sort(function(a,b){
    if (a === '其他资讯') return 1;
    if (b === '其他资讯') return -1;
    return counts[b]-counts[a];
  });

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

    cats.forEach(function(cat){
      const active = currentCategory === cat;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'cat-pill' + (active ? ' active' : '');
      btn.dataset.category = cat;
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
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

  const categoryDist = document.getElementById('categoryDist');
  if(categoryDist){
    const frag = document.createDocumentFragment();
    cats.forEach(function(cat){
      const cnt = counts[cat];
      const pct = total > 0 ? Math.round(cnt / total * 100) : 0;
      const row = document.createElement('div');
      row.className = 'stat-item';
      const label = document.createElement('span');
      label.className = 'label';
      label.textContent = getCategoryIcon(cat) + ' ' + cat;
      const value = document.createElement('span');
      value.className = 'value';
      value.textContent = cnt + ' (' + pct + '%)';
      row.appendChild(label);
      row.appendChild(value);
      frag.appendChild(row);
    });
    categoryDist.replaceChildren(frag);
  }

  const distTotal = document.getElementById('distTotal');
  if(distTotal) distTotal.textContent = String(total);
  const distCats = document.getElementById('distCats');
  if(distCats) distCats.textContent = String(cats.length);

  const tide = getTide(total);
  const statTide = document.getElementById('statTide');
  if(statTide){
    statTide.textContent = tide.icon + ' ' + tide.level;
    statTide.style.color = tide.color;
  }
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
    const titleText = clampTitle(a.title);
    if(safeUrl){
      // 标题即唯一可聚焦链接，::after 覆盖整卡作为点击区；不再嵌套第二个可交互元素
      const link = document.createElement('a');
      link.href = safeUrl;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = titleText;
      title.appendChild(link);
    }else{
      title.textContent = titleText;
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
  if(!wrap || !ca || !cs) return;
  let show = false;
  if(currentCategory){
    ca.textContent = getCategoryIcon(currentCategory) + ' ' + currentCategory;
    ca.style.display = 'inline-block';
    show = true;
  }else{
    ca.style.display = 'none';
  }
  if(currentSource){
    cs.textContent = '📌 ' + currentSource;
    cs.style.display = 'inline-block';
    show = true;
  }else{
    cs.style.display = 'none';
  }
  wrap.style.display = show ? 'flex' : 'none';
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

function clearFilters(){
  currentCategory = '';
  currentSource = '';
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

// ── 农历（1900-2100 查找表） ──
var lunarInfo = [0x04bd8,0x04ae0,0x0a570,0x054d5,0x0d260,0x0d950,0x16554,0x056a0,0x09ad0,0x055d2,0x04ae0,0x0a5b6,0x0a4d0,0x0d250,0x1d255,0x0b540,0x0d6a0,0x0ada2,0x095b0,0x14977,0x04970,0x0a4b0,0x0b4b5,0x06a50,0x06d40,0x1ab54,0x02b60,0x09570,0x052f2,0x04970,0x06566,0x0d4a0,0x0ea50,0x06e95,0x05ad0,0x02b60,0x186e3,0x092e0,0x1c8d7,0x0c950,0x0d4a0,0x1d8a6,0x0b550,0x056a0,0x1a5b4,0x025d0,0x092d0,0x0d2b2,0x0a950,0x0b557,0x06ca0,0x0b550,0x15355,0x04da0,0x0a5b0,0x14573,0x052b0,0x0a9a8,0x0e950,0x06aa0,0x0aea6,0x0ab50,0x04b60,0x0aae4,0x0a570,0x05260,0x0f263,0x0d950,0x05b57,0x056a0,0x096d0,0x04dd5,0x04ad0,0x0a4d0,0x0d4d4,0x0d250,0x0d558,0x0b540,0x0b6a0,0x195a6,0x095b0,0x049b0,0x0a974,0x0a4b0,0x0b27a,0x06a50,0x06d40,0x0af46,0x0ab60,0x09570,0x04af5,0x04970,0x064b0,0x074a3,0x0ea50,0x06b58,0x055c0,0x0ab60,0x096d5,0x092e0,0x0c960,0x0d954,0x0d4a0,0x0da50,0x07552,0x056a0,0x0abb7,0x025d0,0x092d0,0x0cab5,0x0a950,0x0b4a0,0x0baa4,0x0ad50,0x055d9,0x04ba0,0x0a5b0,0x15176,0x052b0,0x0a930,0x07954,0x06aa0,0x0ad50,0x05b52,0x04b60,0x0a6e6,0x0a4e0,0x0d260,0x0ea65,0x0d530,0x05aa0,0x076a3,0x096d0,0x04afb,0x04ad0,0x0a4d0,0x1d0b6,0x0d250,0x0d520,0x0dd45,0x0b5a0,0x056d0,0x055b2,0x049b0,0x0a577,0x0a4b0,0x0aa50,0x1b255,0x06d20,0x0ada0,0x14b63,0x09370,0x049f8,0x04970,0x064b0,0x168a6,0x0ea50,0x06b20,0x1a6c4,0x0aae0,0x0a2e0,0x0d2e3,0x0c960,0x0d557,0x0d4a0,0x0da50,0x05d55,0x056a0,0x0a6d0,0x055d4,0x052d0,0x0a9b8,0x0a950,0x0b4a0,0x0b6a6,0x0ad50,0x055a0,0x0aba4,0x0a5b0,0x052b0,0x0b273,0x06930,0x07337,0x06aa0,0x0ad50,0x14b55,0x04b60,0x0a570,0x054e4,0x0d160,0x0e968,0x0d520,0x0daa0,0x16aa6,0x056d0,0x04ae0,0x0a9d4,0x0a4d0,0x0d150,0x0f252,0x0d520];
var lunarMonths = ['正','二','三','四','五','六','七','八','九','十','冬','腊'];
var lunarDays = ['初一','初二','初三','初四','初五','初六','初七','初八','初九','初十','十一','十二','十三','十四','十五','十六','十七','十八','十九','二十','廿一','廿二','廿三','廿四','廿五','廿六','廿七','廿八','廿九','三十'];
function lunarYearDays(y){ var s=0,m=0x8000; for(var i=0;i<12;i++){ s+=(lunarInfo[y-1900]&m)?30:29; m>>=1; } return s+lunarLeapDays(y); }
function lunarLeapMonth(y){ var d=lunarInfo[y-1900]&0xf; return d?d:0; }
function lunarLeapDays(y){ if(lunarLeapMonth(y)) return (lunarInfo[y-1900]&0x10000)?30:29; return 0; }
function monthDays(y,m){ return (lunarInfo[y-1900]&(0x10000>>m))?30:29; }
function getLunar(y,m,d){
  if(y<1900||y>2100||m<1||m>12||d<1||d>31) return '';
  var base=Date.UTC(1900,0,31), target=Date.UTC(y,m-1,d), check=new Date(target);
  if(check.getUTCFullYear()!==y||check.getUTCMonth()!==m-1||check.getUTCDate()!==d) return '';
  var offset=Math.round((target-base)/86400000);
  if(offset<0) return '';
  var ly=1900,daysInYear=lunarYearDays(ly);
  while(ly<2100 && offset>=daysInYear){ offset-=daysInYear; ly++; daysInYear=lunarYearDays(ly); }
  if(offset>=daysInYear) return '';
  var leapM=lunarLeapMonth(ly), lm=1, ld=0, isLeap=false;
  for(lm=1;lm<=12;lm++){
    if(leapM&&lm===leapM+1&&!isLeap){
      lm--; isLeap=true; ld=lunarLeapDays(ly);
    }else{
      ld=monthDays(ly,lm); isLeap=false;
    }
    if(offset<ld) break;
    offset-=ld;
  }
  return (isLeap?'闰':'')+lunarMonths[lm-1]+'月'+lunarDays[offset];
}
// ── 节气（1900–2100 精确日期表：每年 24 个字符，按 order 小寒…冬至，字符为 base36 的日） ──
var jieqiNames = ['小寒','大寒','立春','雨水','惊蛰','春分','清明','谷雨','立夏','小满','芒种','夏至','小暑','大暑','立秋','处暑','白露','秋分','寒露','霜降','立冬','小雪','大雪','冬至'];
var JIEQI_START_YEAR = 1900;
var JIEQI_TABLE = '6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j6l6l6m7m8o8o8o9o8n8n6l5k7m6l7m7m8o9o9o9o8n8n7l5k6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j6l6l6m6m8o8o8o9o8n8n6l5k7m6l7m7m8o9o9o9o8n8n7l5k6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j6l6l6m6m8o8o8o9o8n8n6l5k7m6l7m7m8o9o9o9o8n8n7l5k6l5k6l6m7n8n8n9o8m7m6k4j6l5l6m6m8n8o8n9o8n8m6l4j6l5l6m6m8o8o8o9o8n8n6l5k6m6l6m7m8o8o9o9o8n8n6l5k6l5k6l6m7n8n8n8o8m7m6k4j6l5l6l6m8n8o8n9o8n8m6l4j6l5l6m6m8o8o8o9o8n8m6l5k6m6l6m7m8o8o9o9o8n8n6l5k6l5k6l6m7n8n8n8o8m7m6k4j6l5k6l6m8n8o8n9o8n7m6l4j6l5l6m6m8o8o8o9o8n8m6l5j6l6l6m7m8o8o9o9o8n8n6l5k6l5k6l6m7n8n8n8o8m7m6k4j6l5k6l6m8n8o8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j6l6l6m7m8o8o9o9o8n8n6l5k6l5k6l6m7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j6l6l6m7m8o8o8o9o8n8n6l5k6l5k6l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j6l6l6m6m8o8o8o9o8n8n6l5k6l5k6l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j6l6l6m6m8o8o8o9o8n8n6l5k6l5k6l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j6l6l6m6m8o8o8o9o8n8n6l5k6l5k5l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n8o8m7m6k4j6l5l6m6m8n8o8n9o8n8m6l4j6l5l6m6m8o8o8o9o8n8n6l5k5l5k5l6l7n7n8n8n7m7m5k4j6l5k6l6m7n8n8n8o8m7m6k4j6l5k6l6m8n8o8n9o8n8m6l4j6l5l6m6m8o8o8o9o8n8n6l5k5l5k5l6l7n7n8n8n7m7m5k4j6l5k6l6m7n8n8n8o8m7m6k4j6l5k6l6m8n8o8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5k5k5k5l6l7n7n8n8n7m7m5k4j6l5k6l6m7n8n8n8o8m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j5k5k5l6l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j5k5k5l6l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j5k5k5l5l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8o9o8n8m6l5j5k5k5l5l7n7n7n8n7m7m5k4j6l5k5l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j6l5l6m6m8n8o8n9o8n8m6l5j5k4k5l5l7n7n7n8n7m7m5k4j6l5k5l6l7n7n8n8n7m7m6k4j6l5k6l6m7n8n8n8o8n7m6k4j6l5l6l6m8n8o8n9o8n8m6l5j5k4k5l5l7n7n7n8n7m7m5k4j6l5k5l6l7n7n8n8n7m7m6k4j6l5k6l6m7n8n8n8o8m7m6k4j6l5k6l6m8n8o8n9o8n8m6l4j5k4k5l5l7m7n7n8n7m7m5k4j5l5k5l6l7n7n8n8n7m7m5k4j6l5k6l6m7n8n8n8o8m7m6k4j6l5k6l6m7n8o8n9o8n7m6l4j5k4k5l5l7m7n7n8n7m7l5k4j5k5k5l6l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8o8m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l6l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j6l5k5l6l7n7n8n8n7m7m6k4j6l5k6l6m7n8n8n9o8n7m6l4j5k4k5l5l7m7n7m8n7m7l5k4i5k4k5l5l7n7n7n8n7m7m5k4j6l5k5l6l7n7n8n8n7m7m6k4j6l5k6l6m7n8n8n8o8n7m6l4j5k4k5k5l7m7n7m8n7m7l5k4i5k4k5l5l7m7n7n8n7m7m5k4j6l5k5l6l7n7n8n8n7m7m6k4j6l5k6l6m7n8n8n8o8m7m6k4j5k4j5k5l7m7n7m8n7m7l5k3i5k4k5l5l7m7n7n8n7m7m5k4j5l5k5l6l7n7n8n8n7m7m5k4j6l5k6l6l7n8n8n8o8m7m6k4j5k4j5k5l6m7m7m8n7m7l5k3i5k4k5l5l7m7n7n8n7m7l5k4j5k5k5l6l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8o8m7m6k4j5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8n7m7m6k4j5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j6l5k6l6l7n8n8n8n7m7m6k4j5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j6l5k5l6l7n7n8n8n7m7m6k4j5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j6l5k5l6l7n7n8n8n7m7m6k4j5k4j5k5l6m7m7m8n7m6l5k3i5k4k5k5l7m7n7m8n7m7l5k4i5k4k5l5l7n7n7n8n7m7m5k4j6l5k5l6l7n7n8n8n7m7m6k4j5k4j5k5l6m7m7m7n7m6l5k3i5k4j5k5l7m7n7m8n7m7l5k4i5k4k5l5l7m7n7n8n7m7m5k4j6l5k5l6l7n7n8n8n7m7m6k4j5k4j5k5k6m7m7m7n7l6l5j3i5k4j5k5l6m7m7m8n7m7l5k3i5k4k5l5l7m7n7n8n7m7m5k4j5k5k5l6l7n7n7n8n7m7m5k4j5k4j5k5k6m7m7m7n7l6l5j3i5k4j5k5l6m7m7m8n7m7l5k3i5k4k5l5l7m7n7n8n7m7m5k4j5k5k5l5l7n7n7n8n7m7m5k4j5k4j5k5k6m7m7m7n7l6l5j3i5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4j5k5k5l5l7n7n7n8n7m7m5k4j5k4j5k5k6m7m7m7m6l6l5j3i5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j5k4j5k5k6m7m7m7m6l6l5j3i5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j5k4j4k5k6m6m7m7m6l6l5j3i5k4j5k5l6m7m7m8n7m6l5k3i5k4k5k5l7m7n7m8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m5k4j5k4j4k5k6m6m7m7m6l6l5j3i5k4j5k5l6m7m7m7n7m6l5k3i5k4k5k5l7m7n7m8n7m7l5k4i5k4k5l5l7m7n7n8n7m7m5k4j5k4j4k5k6m6m7m7m6l6l5j3i5k4j5k5l6m7m7m7n7m6l5k3i5k4j5k5l6m7n7m8n7m7l5k4i5k4k5l5l7m7n7n8n7m7m5k4j5k4j4k5k6m6m7m7m6l6l5j3i5k4j5k5k6m7m7m7n7l6l5k3i5k4j5k5l6m7m7m8n7m7l5k3i5k4k5l5l7m7n7n8n7m7m5k4j4j4j4k5k6m6m6m7m6l6l4j3i5k4j5k5k6m7m7m7n7l6l5j3i5k4j5k5l6m7m7m8n7m7l5k3i5k4k5l5l7m7n7n8n7m7m5k4j4j4j4k4k6m6m6m7m6l6l4j3i5k4j5k5k6m7m7m7n7l6l5j3i5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4j4j4j4k4k6m6m6m7m6l6l4j3i5k4j5k5k6m7m7m7m6l6l5j3i5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4i4j4j4k4k6m6m6m7m6l6l4j3i5k4j5k5k6m6m7m7m6l6l5j3i5k4j5k5l6m7m7m8n7m6l5k3i5k4k5l5l7m7n7n8n7m7l5k4i5k5k5l5l7n7n7n8n7m7m';
function getJieqi(y,m,d){
  const idx = y - JIEQI_START_YEAR;
  if(idx < 0 || idx >= JIEQI_TABLE.length / 24 || m < 1 || m > 12) return '';
  const base = idx * 24 + (m - 1) * 2;
  for(let k = 0; k < 2; k++){
    if(parseInt(JIEQI_TABLE.charAt(base + k), 36) === d) return jieqiNames[(m - 1) * 2 + k];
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


// ── 自定义悬浮框 ──
(function(){
  var tip = document.createElement('div');
  tip.className = 'zuel-tooltip';
  document.body.appendChild(tip);
  document.addEventListener('mouseover',function(e){
    var el = e.target && e.target.closest ? e.target.closest('[data-tooltip]') : null;
    if(!el){ tip.classList.remove('show'); return; }
    tip.textContent = el.getAttribute('data-tooltip');
    var r = el.getBoundingClientRect();
    tip.style.left = r.left + 'px';
    tip.style.top = (r.bottom + 4) + 'px';
    tip.classList.add('show');
  });
  document.addEventListener('mouseout',function(e){
    var el = e.target && e.target.closest ? e.target.closest('[data-tooltip]') : null;
    if(el) tip.classList.remove('show');
  });
})();

// ── 本地农历与节气 ──
function initLocalCalendar(){
  const now = new Date();
  const y = now.getFullYear(), m = now.getMonth() + 1, d = now.getDate();
  const dateStr = y + '.' + (m < 10 ? '0' : '') + m + '.' + (d < 10 ? '0' : '') + d;
  const lunar = getLunar(y, m, d);
  const term = getJieqi(y, m, d);
  const lunarText = (lunar || '农历待考') + (term ? ' · ' + term : '');
  const dateEl = document.getElementById('statDate');
  const lunarEl = document.getElementById('statLunar');
  if(dateEl) dateEl.textContent = dateStr;
  if(lunarEl) lunarEl.textContent = lunarText;
  const moDate = document.getElementById('moDate');
  const moLunar = document.getElementById('moLunar');
  if(moDate) moDate.textContent = dateStr;
  if(moLunar) moLunar.textContent = lunarText;
}

function initCatRailControls(){
  const scroller = document.getElementById('categoryList');
  const prev = document.getElementById('catPrev');
  const next = document.getElementById('catNext');
  if(scroller) scroller.addEventListener('scroll', updateCatRail, { passive: true });
  if(prev) prev.addEventListener('click', function(){ scrollCatRail(-1); });
  if(next) next.addEventListener('click', function(){ scrollCatRail(1); });
}

// ── 启 ──
(function initPage(){
  initLocalCalendar();
  initCatRailControls();
  updateDataStatus();
  loadAllData();
})();
window.addEventListener('resize', function(){
  updateLastUpdateText();
  updateCatRail();
});
document.addEventListener('visibilitychange', function(){
  // 回到标签页时若距上次成功加载不足 60 秒则复用内存数据，避免无谓重绘与闪烁
  if(!document.hidden && !isRefreshing && Date.now() - lastDataLoadedAt > 60000) loadAllData();
});
