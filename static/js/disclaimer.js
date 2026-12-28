'use strict';

// ── 主题与主页/更新日志共用 localStorage key: zuel-theme ──
function readStoredTheme(){
  try { return localStorage.getItem('zuel-theme'); } catch(e) { return null; }
}

function syncThemeButton(theme){
  const btn = document.getElementById('btnTheme');
  if(!btn) return;
  btn.textContent = theme === 'dark' ? '☀️' : '🌙';
  btn.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
  btn.setAttribute('aria-label', theme === 'dark' ? '切换为浅色模式' : '切换为深色模式');
  btn.setAttribute('data-tooltip', '朝夕切换');
}

function applyTheme(theme){
  document.documentElement.setAttribute('data-theme', theme);
  syncThemeButton(theme);
}

function toggleTheme(){
  const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  applyTheme(next);
  try { localStorage.setItem('zuel-theme', next); } catch(e) { /* 存储不可用时仅本次会话生效 */ }
  const btn = document.getElementById('btnTheme');
  if(btn){
    btn.classList.remove('theme-pop');
    void btn.offsetWidth;
    btn.classList.add('theme-pop');
  }
}

(function initTheme(){
  const saved = readStoredTheme();
  const h = new Date().getHours();
  applyTheme(document.documentElement.getAttribute('data-theme') || saved || (h >= 17 || h < 6 ? 'dark' : 'light'));
})();

// 从其他页面切回时同步主题
document.addEventListener('visibilitychange', function(){
  if(!document.hidden){
    const saved = readStoredTheme();
    if(saved) applyTheme(saved);
  }
});

// ── 目录滚动高亮 ──
(function initTocSpy(){
  const links = Array.from(document.querySelectorAll('.toc a[href^="#"]'));
  const sections = links.map(function(link){
    return document.getElementById(link.getAttribute('href').slice(1));
  }).filter(Boolean);
  if(!links.length || !sections.length) return;

  function updateActive(){
    const marker = window.scrollY + 128;
    let activeIndex = 0;
    sections.forEach(function(section, index){
      if(section.offsetTop <= marker) activeIndex = index;
    });
    if(window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2){
      activeIndex = sections.length - 1;
    }
    links.forEach(function(link, index){
      const active = index === activeIndex;
      link.classList.toggle('active', active);
      if(active) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    });
  }

  let ticking = false;
  window.addEventListener('scroll', function(){
    if(ticking) return;
    ticking = true;
    requestAnimationFrame(function(){ updateActive(); ticking = false; });
  }, { passive: true });
  window.addEventListener('resize', updateActive);
  window.addEventListener('hashchange', updateActive);
  updateActive();
})();
