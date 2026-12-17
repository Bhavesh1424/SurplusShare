(function () {
  'use strict';

  var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var mainEl = document.querySelector('main');
  if (!mainEl || reducedMotion || typeof mainEl.animate !== 'function') return;

  function dissolveIn() {
    mainEl.getAnimations().forEach(function (a) { a.cancel(); });
    mainEl.style.opacity = '';
    mainEl.animate(
      [{ opacity: 0 }, { opacity: 1 }],
      { duration: 280, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'none' }
    );
  }

  dissolveIn();

  window.addEventListener('pageshow', function (event) {
    if (event.persisted) {
      dissolveIn();
    }
  });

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

    // Same page hash scroll with quick dissolve
    if (targetUrl.pathname === window.location.pathname && targetUrl.search === window.location.search) {
      if (targetUrl.hash) {
        var targetEl = document.querySelector(targetUrl.hash);
        if (targetEl) {
          e.preventDefault();
          var outAnim = mainEl.animate(
            [{ opacity: 1 }, { opacity: 0 }],
            { duration: 150, easing: 'ease-out', fill: 'forwards' }
          );
          outAnim.onfinish = function () {
            targetEl.scrollIntoView({ behavior: 'auto' });
            dissolveIn();
          };
        }
      }
      return;
    }

    // Cross-page navigation: consistent dissolve-out before loading next section
    e.preventDefault();
    var navigated = false;
    function go() {
      if (navigated) return;
      navigated = true;
      window.location.assign(targetUrl.href);
    }

    mainEl.getAnimations().forEach(function (a) { a.cancel(); });
    var leaveAnim = mainEl.animate(
      [{ opacity: 1 }, { opacity: 0 }],
      { duration: 200, easing: 'ease-out', fill: 'forwards' }
    );
    leaveAnim.onfinish = go;
    setTimeout(go, 230);
  });
})();
