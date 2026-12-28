'use strict';
/* 全站悬浮提示：统一读取 data-tooltip，自动避让视口边缘，不使用浏览器原生 title 黑框。 */
(function initZuelTooltip(){
  var tip = document.getElementById('zuelTooltip');
  if(!tip){
    tip = document.createElement('div');
    tip.id = 'zuelTooltip';
    tip.className = 'zuel-tooltip';
    tip.setAttribute('role', 'tooltip');
    tip.setAttribute('aria-hidden', 'true');
    document.body.appendChild(tip);
  }
  var active = null;
  var GAP = 8, EDGE = 8;

  function message(el){
    return el && el.getAttribute ? String(el.getAttribute('data-tooltip') || '').trim() : '';
  }
  function hide(){
    active = null;
    tip.classList.remove('show');
  }
  function place(el){
    var rect = el.getBoundingClientRect();
    var width = tip.offsetWidth, height = tip.offsetHeight;
    var viewportW = document.documentElement.clientWidth || window.innerWidth || 0;
    var viewportH = window.innerHeight || document.documentElement.clientHeight || 0;
    var left = rect.left + rect.width / 2 - width / 2;
    left = Math.max(EDGE, Math.min(left, viewportW - EDGE - width));
    var top = rect.bottom + GAP;
    if(top + height > viewportH - EDGE && rect.top - GAP - height >= EDGE){
      top = rect.top - GAP - height;
    }
    top = Math.max(EDGE, Math.min(top, viewportH - EDGE - height));
    tip.style.left = Math.round(left) + 'px';
    tip.style.top = Math.round(top) + 'px';
  }
  function show(el){
    var text = message(el);
    if(!text){ hide(); return; }
    active = el;
    tip.textContent = text;
    tip.style.left = '0px';
    tip.style.top = '0px';
    tip.classList.add('show');
    place(el);
  }
  function targetOf(event){
    var target = event.target;
    return target && target.closest ? target.closest('[data-tooltip]') : null;
  }

  document.addEventListener('mouseover', function(event){
    var el = targetOf(event);
    if(!el || !message(el)){ hide(); return; }
    if(el !== active || !tip.classList.contains('show')) show(el);
  });
  document.addEventListener('mouseout', function(event){
    if(!active) return;
    var el = targetOf(event);
    if(el !== active) return;
    var to = event.relatedTarget;
    if(to && active.contains && active.contains(to)) return;
    hide();
  });
  document.addEventListener('focusin', function(event){
    var el = targetOf(event);
    if(!el || !message(el)) return;
    try{
      if(el.matches && el.matches(':focus-visible')) show(el);
    }catch(e){ /* 旧浏览器不支持 :focus-visible 时仅保留鼠标提示 */ }
  });
  document.addEventListener('focusout', function(event){
    if(active && targetOf(event) === active) hide();
  });
  document.addEventListener('keydown', function(event){
    if(event.key === 'Escape') hide();
  });
  window.addEventListener('scroll', hide, true);
  window.addEventListener('resize', hide);
})();
