(function () {
  'use strict';

  var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var mainEl = document.querySelector('main');
  var prefetched = Object.create(null);

  function prefetchUrl(url) {
    if (!url || prefetched[url]) return;
    prefetched[url] = true;
    var linkTag = document.createElement('link');
    linkTag.rel = 'prefetch';
    linkTag.as = 'document';
    linkTag.href = url;
    document.head.appendChild(linkTag);
  }

  function resolveInternalLink(link) {
    if (!link) return null;
    var href = link.getAttribute('href');
    if (!href || href.startsWith('mailto:') || href.startsWith('tel:') || link.target === '_blank') {
      return null;
    }
    try {
      var targetUrl = new URL(link.href, window.location.href);
      if (targetUrl.origin !== window.location.origin) return null;
      return targetUrl;
    } catch (err) {
      return null;
    }
  }

  // Warm the next section as soon as the pointer hovers or touches a navbar/footer link.
  function handlePrefetchIntent(e) {
    var link = e.target.closest('header.site-header a, nav.footer-nav a');
    var targetUrl = resolveInternalLink(link);
    if (!targetUrl) return;
    if (targetUrl.pathname === window.location.pathname && targetUrl.search === window.location.search) {
      return;
    }
    prefetchUrl(targetUrl.href);
  }

  document.addEventListener('pointerenter', handlePrefetchIntent, true);
  document.addEventListener('touchstart', handlePrefetchIntent, { passive: true, capture: true });

  if (!mainEl || reducedMotion || typeof mainEl.animate !== 'function') return;

  function dissolveIn() {
    mainEl.getAnimations().forEach(function (a) { a.cancel(); });
    mainEl.style.opacity = '';
    mainEl.animate(
      [{ opacity: 0 }, { opacity: 1 }],
      { duration: 190, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'none' }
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
    var targetUrl = resolveInternalLink(link);
    if (!targetUrl) return;

    // Same page hash scroll with quick dissolve
    if (targetUrl.pathname === window.location.pathname && targetUrl.search === window.location.search) {
      if (targetUrl.hash) {
        var targetEl = document.querySelector(targetUrl.hash);
        if (targetEl) {
          e.preventDefault();
          var outAnim = mainEl.animate(
            [{ opacity: 1 }, { opacity: 0 }],
            { duration: 110, easing: 'ease-out', fill: 'forwards' }
          );
          outAnim.onfinish = function () {
            targetEl.scrollIntoView({ behavior: 'auto' });
            dissolveIn();
          };
        }
      }
      return;
    }

    // Cross-page navigation: fast dissolve-out before loading next section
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
      { duration: 120, easing: 'ease-out', fill: 'forwards' }
    );
    leaveAnim.onfinish = go;
    setTimeout(go, 140);
  });
})();
