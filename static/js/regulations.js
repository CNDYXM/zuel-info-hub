'use strict';
/* 规章制度馆：只展示独立典藏数据；全部使用 DOM API textContent，历史原文字段不注入 HTML。 */
const REG_CONFIG = window.ZUEL_CONFIG || {};
const REG_API = REG_CONFIG.apiBase || 'api';
const REG_META = REG_CONFIG.regulationsMeta || {};
let regItems = [];
let regSource = '';
let regQuery = '';
let regThemeBound = false;

function regSyncTheme(theme){
  const btn = document.getElementById('btnTheme');
  if(!btn) return;
  btn.textContent = theme === 'dark' ? '☀️' : '🌙';
  btn.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
  btn.setAttribute('aria-label', theme === 'dark' ? '切换为浅色模式' : '切换为深色模式');
  btn.title = theme === 'dark' ? '朝夕切换（当前深色）' : '朝夕切换（当前浅色）';
}
function toggleTheme(){
  const html = document.documentElement;
  const next = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  html.setAttribute('data-theme', next);
  try{ localStorage.setItem('zuel-theme', next); }catch(e){}
  regSyncTheme(next);
}
const toggleRegTheme = toggleTheme;
function regKind(url){
  const u = String(url || '').toLowerCase();
  if(u.indexOf('/_upload/') !== -1 && u.split('?')[0].endsWith('.pdf')) return { cls:'kind-pdf', badge:'PDF', label:'PDF 原件', go:'查看原件 →' };
  try{
    const host = new URL(u).hostname.toLowerCase();
    if(host !== 'zuel.edu.cn' && !host.endsWith('.zuel.edu.cn')) return { cls:'kind-policy', badge:'政策', label:'国家政策原文', go:'阅读原文 →' };
  }catch(e){}
  return { cls:'kind-campus', badge:'校内', label:'校内公开文件', go:'阅读原文 →' };
}
function safeExternal(url){
  try{
    const u = new URL(String(url || ''));
    return (u.protocol === 'https:' || u.protocol === 'http:') ? u.href : '';
  }catch(e){ return ''; }
}
function renderRegSourceFilter(){
  const box = document.getElementById('regSourceFilter');
  if(!box) return;
  const counts = Object.create(null);
  regItems.forEach(function(a){ const s = String(a.source || ''); counts[s] = (counts[s] || 0) + 1; });
  const frag = document.createDocumentFragment();
  function addChip(label, value, count){
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'reg-source-chip' + (regSource === value ? ' active' : '');
    b.setAttribute('aria-pressed', regSource === value ? 'true' : 'false');
    b.appendChild(document.createTextNode(label));
    const n = document.createElement('small'); n.textContent = String(count); b.appendChild(n);
    b.addEventListener('click', function(){ regSource = value; renderRegSourceFilter(); renderRegList(); });
    frag.appendChild(b);
  }
  addChip('全部', '', regItems.length);
  Object.keys(counts).sort(function(a,b){ return counts[b]-counts[a]; }).forEach(function(name){ addChip(name, name, counts[name]); });
  box.replaceChildren(frag);
}
function groupLabel(item){
  const d = String(item.date || '');
  return /^\d{4}-\d{2}-\d{2}$/.test(d) ? d.slice(0,4) : '常备常新';
}
function renderRegList(){
  const list = document.getElementById('regList');
  const empty = document.getElementById('regEmpty');
  const info = document.getElementById('regResultInfo');
  if(!list) return;
  const q = regQuery.trim().toLowerCase();
  const filtered = regItems.filter(function(a){
    if(regSource && a.source !== regSource) return false;
    if(!q) return true;
    const hay = [a.title, a.source, a.column, a.date].map(function(v){ return v == null ? '' : String(v).toLowerCase(); }).join(' ');
    return q.split(/\s+/).every(function(word){ return hay.indexOf(word) !== -1; });
  });
  if(info){
    info.replaceChildren();
    const strong = document.createElement('strong'); strong.textContent = String(filtered.length);
    info.append('当前陈列 ', strong, ' 篇', regSource ? ' · 来自 ' + regSource : '', q ? ' · 检索“' + regQuery.trim() + '”' : '');
  }
  if(empty) empty.hidden = filtered.length > 0;
  if(!filtered.length){ list.replaceChildren(); return; }
  const groups = new Map();
  filtered.forEach(function(a){ const k = groupLabel(a); if(!groups.has(k)) groups.set(k, []); groups.get(k).push(a); });
  const keys = Array.from(groups.keys()).sort(function(a,b){ if(a === '常备常新') return 1; if(b === '常备常新') return -1; return b.localeCompare(a); });
  const frag = document.createDocumentFragment();
  let cardIndex = 0;
  keys.forEach(function(year, gi){
    const items = groups.get(year);
    const section = document.createElement('section'); section.className = 'reg-year'; section.style.animationDelay = Math.min(gi * 35, 220) + 'ms';
    const head = document.createElement('div'); head.className = 'reg-year-head';
    const yr = document.createElement('strong'); yr.textContent = year;
    const cnt = document.createElement('span'); cnt.textContent = items.length + ' 篇' + (year === '常备常新' ? ' · 原文未标日期' : '馆藏');
    const rule = document.createElement('i');
    head.append(yr, cnt, rule); section.appendChild(head);
    const grid = document.createElement('div'); grid.className = 'reg-cards';
    items.forEach(function(a){
      const href = safeExternal(a.url);
      const kind = regKind(href || a.url);
      const card = document.createElement(href ? 'a' : 'article');
      card.className = 'reg-card';
      card.style.setProperty('--i', String(cardIndex++));
      if(href){ card.href = href; card.target = '_blank'; card.rel = 'noopener noreferrer'; }
      card.title = '前往来源官网查看原文';
      const badge = document.createElement('span'); badge.className = 'reg-card-kind ' + kind.cls; badge.setAttribute('aria-hidden', 'true'); badge.textContent = kind.badge;
      const body = document.createElement('span'); body.className = 'reg-card-body';
      const title = document.createElement('span'); title.className = 'reg-card-title'; title.textContent = String(a.title || ''); body.appendChild(title);
      const meta = document.createElement('span'); meta.className = 'reg-card-meta';
      const src = document.createElement('span'); src.className = 'src'; src.textContent = String(a.source || '来源官网');
      meta.appendChild(src);
      if(a.column){ const col = document.createElement('span'); col.className = 'col'; col.textContent = String(a.column); meta.appendChild(col); }
      if(a.date){ const date = document.createElement('span'); date.className = 'date'; date.textContent = String(a.date); meta.appendChild(date); }
      const format = document.createElement('span'); format.className = 'format'; format.textContent = kind.label; meta.appendChild(format);
      body.appendChild(meta);
      const go = document.createElement('span'); go.className = 'reg-card-go'; go.setAttribute('aria-hidden', 'true'); go.textContent = kind.go;
      card.append(badge, body, go); grid.appendChild(card);
    });
    section.appendChild(grid); frag.appendChild(section);
  });
  list.replaceChildren(frag);
}
function renderRegStats(){
  const set = function(id, value){ const el = document.getElementById(id); if(el) el.textContent = String(value); };
  const sources = new Set(regItems.map(function(a){ return a.source; }).filter(Boolean));
  const years = regItems.map(function(a){ return String(a.date || '').slice(0,4); }).filter(function(y){ return /^\d{4}$/.test(y); }).sort();
  set('regStatTotal', regItems.length);
  set('regStatSources', sources.size);
  set('regStatYears', years.length ? years[0] : '—');
}
async function loadRegulations(){
  const list = document.getElementById('regList');
  if(list){ const sk = document.createElement('div'); sk.className = 'reg-skeleton'; sk.setAttribute('aria-hidden','true'); sk.append(document.createElement('i'),document.createElement('i'),document.createElement('i'),document.createElement('i')); list.replaceChildren(sk); }
  try{
    const resp = await fetch(REG_API + '/regulations');
    if(!resp.ok) throw new Error('regulations request failed');
    const data = await resp.json();
    regItems = data && Array.isArray(data.regulations) ? data.regulations : [];
    renderRegStats(); renderRegSourceFilter(); renderRegList();
  }catch(e){
    if(list) list.replaceChildren();
    const info = document.getElementById('regResultInfo'); if(info) info.textContent = '馆藏暂时无法载入，请稍后再览。';
  }
}
(function initRegulations(){
  const theme = document.documentElement.getAttribute('data-theme') || 'light'; regSyncTheme(theme);
  window.addEventListener('storage', function(e){ if(e.key === 'zuel-theme' && e.newValue){ document.documentElement.setAttribute('data-theme', e.newValue); regSyncTheme(e.newValue); } });
  document.addEventListener('visibilitychange', function(){ if(!document.hidden) regSyncTheme(document.documentElement.getAttribute('data-theme') || 'light'); });
  const input = document.getElementById('regSearch');
  const clear = document.getElementById('regSearchClear');
  let timer = null;
  if(input){
    input.addEventListener('input', function(){
      regQuery = input.value || '';
      if(clear) clear.hidden = !regQuery;
      clearTimeout(timer); timer = setTimeout(renderRegList, 120);
    });
  }
  if(clear && input){ clear.addEventListener('click', function(){ input.value = ''; regQuery = ''; clear.hidden = true; renderRegList(); input.focus(); }); }
  loadRegulations();
})();
