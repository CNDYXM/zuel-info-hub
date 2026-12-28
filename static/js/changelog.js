'use strict';

// 运行配置由模板内联注入，静态资源本身不含模板语法，可被浏览器长期缓存
const ZUEL_CONFIG = window.ZUEL_CONFIG || {};
const STATIC_MODE = Boolean(ZUEL_CONFIG.staticMode);
const API_BASE = ZUEL_CONFIG.apiBase || 'api';

// ── 主题（与主页共用 localStorage key: zuel-theme）──
function readStoredTheme(){
  try { return localStorage.getItem('zuel-theme'); } catch(e) { return null; }
}
function syncThemeButton(theme){
  var btn = document.getElementById('btnTheme');
  if (!btn) return;
  btn.textContent = theme === 'dark' ? '☀️' : '🌙';
  btn.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
  btn.setAttribute('aria-label', theme === 'dark' ? '切换为浅色模式' : '切换为深色模式');
  btn.setAttribute('data-tooltip', '朝夕切换');
}
function applyTheme(theme){
  document.documentElement.setAttribute('data-theme', theme);
  syncThemeButton(theme);
}
// 从主页或其他标签页切回来时同步主题
document.addEventListener('visibilitychange', function(){
  if (!document.hidden) {
    var saved = readStoredTheme();
    if (saved) applyTheme(saved);
  }
});
(function(){
  var h = new Date().getHours();
  var theme = document.documentElement.getAttribute('data-theme') || readStoredTheme() || (h >= 17 || h < 6 ? 'dark' : 'light');
  applyTheme(theme);
})();
function toggleTheme(){
  var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  applyTheme(next);
  try { localStorage.setItem('zuel-theme', next); } catch(e) { /* 存储不可用时仅本次会话生效 */ }
  var btn = document.getElementById('btnTheme');
  if (btn) {
    btn.classList.remove('theme-pop');
    void btn.offsetWidth;
    btn.classList.add('theme-pop');
  }
}

fetch(API_BASE + '/changelog?ts=' + Date.now(), { cache: 'no-store' })
  .then(function(r) {
    if (!r.ok) throw new Error('changelog unavailable');
    return r.text();
  })
  .then(function(md) {
    if (typeof marked === 'undefined' || !marked || typeof marked.parse !== 'function') {
      throw new Error('marked unavailable');
    }
    // 将 Markdown 按版本 h2 分卷，渲染为与制度馆、声明页同一套纸面卷宗卡
    var raw = document.createElement('div');
    raw.innerHTML = marked.parse(md);
    var content = document.getElementById('changelogContent');
    content.replaceChildren();
    var h2s = [];
    var currentEntry = null, currentBody = null;
    Array.from(raw.childNodes).forEach(function(node) {
      if (node.nodeType === 1 && node.tagName === 'H2') {
        currentEntry = document.createElement('article');
        currentEntry.className = 'log-entry';
        var head = document.createElement('div');
        head.className = 'log-entry-head';
        var date = node.querySelector('.version-date');
        if (date) date.textContent = date.textContent.replace(/^[^\d]+/, '');
        head.appendChild(node);
        currentEntry.appendChild(head);
        currentBody = document.createElement('div');
        currentBody.className = 'log-entry-body';
        currentEntry.appendChild(currentBody);
        content.appendChild(currentEntry);
        h2s.push(node);
      } else if (currentEntry) {
        if (node.nodeType === 1 && node.tagName === 'HR') return;
        if (node.nodeType === 8) return;
        currentBody.appendChild(node);
      }
    });
    var countEl = document.getElementById('logStatCount');
    if (countEl) countEl.textContent = String(h2s.length);

    // ── 构建版本导航 ──
    var nav = document.getElementById('versionNav');
    var items = [];
    h2s.forEach(function(h2) {
      // 从 HTML 中提取版本号：取 <span 之前的部分，去掉 HTML 标签
      var navText = (h2.innerHTML || '').split('<span')[0].replace(/<[^>]*>/g, '').trim();
      if (!navText) return;
      // 版本号后可带历史代号（如 v1.0.0【启航】），拆开用于导航小字；新版本只写版本号
      var versionMatch = navText.match(/^(v[\d.]+)(.*)$/);
      var label = versionMatch ? versionMatch[1] : navText;
      var name = versionMatch ? versionMatch[2].trim() : '';
      // 用版本号做 anchor id
      var anchorId = 'ver-' + label.replace(/[.\s]/g, '-');
      h2.id = anchorId;
      var el = document.createElement('a');
      el.className = 'version-nav-item';
      el.href = '#' + anchorId;
      el.addEventListener('click', function(e) {
        e.preventDefault();
        var target = document.getElementById(anchorId);
        if (target) {
          window.scrollTo({ top: target.getBoundingClientRect().top + window.scrollY - 65, behavior: 'smooth' });
        }
      });
      el.textContent = label;
      if (name) {
        var navName = document.createElement('span');
        navName.className = 'nav-name';
        navName.textContent = name;
        el.appendChild(navName);
      }
      nav.appendChild(el);
      items.push(el);
    });

    // ── 滚动高亮 ──
    function updateActive() {
      var scrollY = window.scrollY + 100;
      var activeIdx = -1;
      h2s.forEach(function(h, i) {
        if (h.getBoundingClientRect().top + window.scrollY <= scrollY) activeIdx = i;
      });
      items.forEach(function(el, i) {
        var active = i === activeIdx;
        el.classList.toggle('active', active);
        if (active) el.setAttribute('aria-current', 'true');
        else el.removeAttribute('aria-current');
      });
    }
    window.addEventListener('scroll', updateActive);
    updateActive();
  })
  .catch(function() {
    var content = document.getElementById('changelogContent');
    if (content) content.innerHTML =
      '<div style="text-align:center;padding:40px;color:var(--ink-faint)">卷帙浩繁，暂不可展</div>';
  });
