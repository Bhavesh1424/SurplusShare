(function () {
  'use strict';

  var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var mainEl = document.querySelector('main');
  if (!mainEl) return;

  function revealPage() {
    mainEl.classList.remove('is-leaving');
    mainEl.classList.add('is-entered');
  }

  // Handle initial load & browser back/forward cache restore cleanly
  if (reducedMotion) {
    revealPage();
    return;
  }

  requestAnimationFrame(revealPage);
  window.addEventListener('pageshow', function (event) {
    if (event.persisted) {
      revealPage();
    }
  });

  // Dissolve transition when clicking navbar / internal section links
  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) {
      return;
    }

    var link = e.target.closest('header.site-header a, nav.footer-nav a');
    if (!link) return;

    var href = link.getAttribute('href');
    if (!href || href.startsWith('mailto:') || href.startsWith('tel:') || link.target === '_blank') {
      return;
    }

    var targetUrl;
    try {
      targetUrl = new URL(link.href, window.location.href);
    } catch (err) {
      return;
    }

    if (targetUrl.origin !== window.location.origin) {
      return;
    }

    // Same page: smooth dissolve scroll to top or hash target
    if (targetUrl.pathname === window.location.pathname && targetUrl.search === window.location.search) {
      if (targetUrl.hash) {
        var targetEl = document.querySelector(targetUrl.hash);
        if (targetEl) {
          e.preventDefault();
          mainEl.classList.add('is-leaving');
          setTimeout(function () {
            targetEl.scrollIntoView({ behavior: 'smooth' });
            revealPage();
          }, 150);
        }
      }
      return;
    }

    // Navigating to another page/section: dissolve out, then navigate
    e.preventDefault();
    mainEl.classList.add('is-leaving');

    var navigated = false;
    function go() {
      if (navigated) return;
      navigated = true;
      window.location.assign(targetUrl.href);
    }

    setTimeout(go, 210);
  });
})();
