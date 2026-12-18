(function () {
  'use strict';

  var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var mainEl = document.querySelector('main');
  if (!mainEl) return;

  var PUBLIC_PREFETCH_PATHS = ['/', '/how-it-works', '/impact', '/contact'];
  var CACHE_TTL_MS = 45000;
  var htmlCache = Object.create(null);
  var inflightFetches = Object.create(null);
  var savedHomeFragment = null;
  var currentUrl = window.location.href;
  var activeNavToken = 0;

  function isPublicCacheablePath(pathname) {
    return PUBLIC_PREFETCH_PATHS.indexOf(pathname) !== -1;
  }

  function dissolveIn(duration) {
    if (reducedMotion || typeof mainEl.animate !== 'function') {
      mainEl.style.opacity = '';
      return;
    }
    mainEl.getAnimations().forEach(function (a) { a.cancel(); });
    mainEl.style.opacity = '';
    mainEl.animate(
      [{ opacity: 0 }, { opacity: 1 }],
      { duration: duration || 240, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'none' }
    );
  }

  function dissolveOut(duration) {
    if (reducedMotion || typeof mainEl.animate !== 'function') {
      return Promise.resolve();
    }
    return new Promise(function (resolve) {
      var done = false;
      function finish() {
        if (done) return;
        done = true;
        mainEl.style.opacity = '0';
        resolve();
      }
      mainEl.getAnimations().forEach(function (a) { a.cancel(); });
      var anim = mainEl.animate(
        [{ opacity: 1 }, { opacity: 0 }],
        { duration: duration || 170, easing: 'cubic-bezier(0.4, 0, 0.2, 1)', fill: 'forwards' }
      );
      anim.onfinish = finish;
      setTimeout(finish, (duration || 170) + 30);
    });
  }

  function resolveInternalLink(link) {
    if (!link) return null;
    var href = link.getAttribute('href');
    if (
      !href ||
      href.startsWith('mailto:') ||
      href.startsWith('tel:') ||
      href.startsWith('javascript:') ||
      link.hasAttribute('download') ||
      (link.target && link.target !== '_self')
    ) {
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

  function fetchPageHtml(urlString, allowCache) {
    var parsed = new URL(urlString, window.location.href);
    var cacheKey = parsed.pathname + parsed.search;

    if (allowCache && isPublicCacheablePath(parsed.pathname)) {
      var cached = htmlCache[cacheKey];
      if (cached && Date.now() - cached.ts < CACHE_TTL_MS) {
        return Promise.resolve(cached);
      }
    }

    if (inflightFetches[cacheKey]) {
      return inflightFetches[cacheKey];
    }

    var req = fetch(parsed.href, {
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'SurplusShare-SoftNav' }
    }).then(function (resp) {
      var contentType = resp.headers.get('content-type') || '';
      if (!resp.ok || contentType.indexOf('text/html') === -1) {
        throw new Error('Non-HTML response');
      }
      return resp.text().then(function (html) {
        var entry = { html: html, finalUrl: resp.url || parsed.href, ts: Date.now() };
        if (isPublicCacheablePath(parsed.pathname) && !resp.redirected) {
          htmlCache[cacheKey] = entry;
        }
        return entry;
      });
    }).finally(function () {
      delete inflightFetches[cacheKey];
    });

    inflightFetches[cacheKey] = req;
    return req;
  }

  function updateActiveNavLinks(pathname) {
    var selectors = 'header.site-header nav.nav-links a, header.site-header nav.mobile-subnav a';
    document.querySelectorAll(selectors).forEach(function (a) {
      try {
        var linkUrl = new URL(a.href, window.location.href);
        if (linkUrl.pathname === pathname) {
          a.classList.add('is-active');
        } else {
          a.classList.remove('is-active');
        }
      } catch (err) {
        // Ignore malformed links
      }
    });
  }

  function getAuthSignature(docRoot) {
    var tag = docRoot.querySelector('header.site-header .nav-user-tag');
    var hasLogout = Boolean(docRoot.querySelector('header.site-header form[action*="logout"]'));
    return (hasLogout ? '1:' : '0:') + (tag ? tag.textContent.trim() : '');
  }

  function getScriptSrc(scriptEl) {
    return scriptEl.getAttribute('src') || '';
  }

  function runScriptsSequentially(scripts) {
    var chain = Promise.resolve();
    scripts.forEach(function (orig) {
      chain = chain.then(function () {
        var src = getScriptSrc(orig);
        if (src) {
          // Reuse already-loaded libraries so we don't re-parse three.min.js or duplicate timers.
          if (src.indexOf('three.min.js') !== -1 && typeof window.THREE !== 'undefined') {
            return Promise.resolve();
          }
          if (src.indexOf('countdown.js') !== -1 && typeof window.updateSurplusCountdowns === 'function') {
            window.updateSurplusCountdowns();
            return Promise.resolve();
          }
          return new Promise(function (resolve) {
            var s = document.createElement('script');
            s.src = src;
            s.onload = resolve;
            s.onerror = resolve;
            document.getElementById('page-scripts').appendChild(s);
          });
        }

        var inline = document.createElement('script');
        inline.textContent = orig.textContent;
        document.getElementById('page-scripts').appendChild(inline);
        return Promise.resolve();
      });
    });
    return chain;
  }

  function swapToDocument(parsedUrl, entry, pushHistory) {
    var parser = new DOMParser();
    var nextDoc = parser.parseFromString(entry.html, 'text/html');
    var nextMain = nextDoc.querySelector('main');
    if (!nextMain) {
      window.location.assign(entry.finalUrl);
      return Promise.resolve();
    }

    // If login state changed (e.g. session expired or signed in), do a full refresh of the header.
    if (getAuthSignature(document) !== getAuthSignature(nextDoc)) {
      window.location.assign(entry.finalUrl);
      return Promise.resolve();
    }

    var prevPathname = new URL(currentUrl, window.location.href).pathname;
    var nextPathname = new URL(entry.finalUrl, window.location.href).pathname;
    var nextHasFlashes = Boolean(nextMain.querySelector('.flash-stack'));
    var prevHasFlashes = Boolean(mainEl.querySelector('.flash-stack'));

    // Preserve the live WebGL Home canvas when navigating away from '/' (0ms restore on return).
    if (prevPathname === '/' && !prevHasFlashes && mainEl.querySelector('#hero-3d-stage')) {
      var frag = document.createDocumentFragment();
      while (mainEl.firstChild) {
        frag.appendChild(mainEl.firstChild);
      }
      savedHomeFragment = frag;
    } else {
      mainEl.innerHTML = '';
    }

    var restoredHome = false;
    if (nextPathname === '/' && savedHomeFragment && !nextHasFlashes) {
      mainEl.appendChild(savedHomeFragment);
      savedHomeFragment = null;
      restoredHome = true;
    } else {
      while (nextMain.firstChild) {
        mainEl.appendChild(document.adoptNode(nextMain.firstChild));
      }
    }

    if (nextDoc.title) {
      document.title = nextDoc.title;
    }

    var nextCsrf = nextDoc.querySelector('meta[name="csrf-token"]');
    var curCsrf = document.querySelector('meta[name="csrf-token"]');
    if (nextCsrf && curCsrf) {
      curCsrf.setAttribute('content', nextCsrf.getAttribute('content'));
    }

    currentUrl = entry.finalUrl;
    if (pushHistory) {
      window.history.pushState({ url: entry.finalUrl }, '', entry.finalUrl);
    }

    updateActiveNavLinks(nextPathname);

    var scriptsHost = document.getElementById('page-scripts');
    var scriptWork = Promise.resolve();
    if (scriptsHost) {
      scriptsHost.innerHTML = '';
      if (!restoredHome) {
        var nextScriptsHost = nextDoc.getElementById('page-scripts');
        if (nextScriptsHost) {
          var nextScripts = Array.prototype.slice.call(nextScriptsHost.querySelectorAll('script'));
          scriptWork = runScriptsSequentially(nextScripts);
        }
      }
    }

    return scriptWork.then(function () {
      if (parsedUrl.hash) {
        var targetEl = document.querySelector(parsedUrl.hash);
        if (targetEl) {
          targetEl.scrollIntoView({ behavior: 'auto' });
          return;
        }
      }
      window.scrollTo(0, 0);
    });
  }

  function navigateSoft(targetUrl, pushHistory) {
    var navToken = ++activeNavToken;
    var allowCache = isPublicCacheablePath(targetUrl.pathname);

    var fetchPromise = fetchPageHtml(targetUrl.href, allowCache);
    var outPromise = dissolveOut(160);

    Promise.all([fetchPromise, outPromise]).then(function (results) {
      if (navToken !== activeNavToken) return;
      return swapToDocument(targetUrl, results[0], pushHistory).then(function () {
        if (navToken !== activeNavToken) return;
        dissolveIn(230);
      });
    }).catch(function () {
      if (navToken !== activeNavToken) return;
      window.location.assign(targetUrl.href);
    });
  }

  // Hover / touch prefetch for navbar and CTA links.
  function handlePrefetchIntent(e) {
    var link = e.target.closest('header.site-header a, nav.footer-nav a, .about-actions a, .dash-header a, .login-form-card a');
    var targetUrl = resolveInternalLink(link);
    if (!targetUrl) return;
    if (targetUrl.pathname === window.location.pathname && targetUrl.search === window.location.search) {
      return;
    }
    if (isPublicCacheablePath(targetUrl.pathname)) {
      fetchPageHtml(targetUrl.href, true).catch(function () {});
    }
  }

  document.addEventListener('pointerenter', handlePrefetchIntent, true);
  document.addEventListener('touchstart', handlePrefetchIntent, { passive: true, capture: true });

  // Background pre-warm the core public navbar sections so switching is instant (0ms network wait).
  function warmPublicSections() {
    var idx = 0;
    function next() {
      if (idx >= PUBLIC_PREFETCH_PATHS.length) return;
      var path = PUBLIC_PREFETCH_PATHS[idx++];
      if (path === window.location.pathname) {
        next();
        return;
      }
      fetchPageHtml(new URL(path, window.location.origin).href, true)
        .catch(function () {})
        .finally(function () {
          setTimeout(next, 120);
        });
    }
    next();
  }

  if ('requestIdleCallback' in window) {
    requestIdleCallback(warmPublicSections, { timeout: 900 });
  } else {
    setTimeout(warmPublicSections, 450);
  }

  dissolveIn(220);

  window.addEventListener('pageshow', function (event) {
    if (event.persisted) {
      dissolveIn(220);
    }
  });

  window.addEventListener('popstate', function () {
    var dest = new URL(window.location.href);
    if (dest.pathname === new URL(currentUrl).pathname && dest.search === new URL(currentUrl).search) {
      return;
    }
    navigateSoft(dest, false);
  });

  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) {
      return;
    }

    var link = e.target.closest('header.site-header a, nav.footer-nav a, .about-actions a, .dash-header a, .login-form-card a');
    var targetUrl = resolveInternalLink(link);
    if (!targetUrl) return;

    // Same page hash scroll with quick dissolve
    if (targetUrl.pathname === window.location.pathname && targetUrl.search === window.location.search) {
      if (targetUrl.hash) {
        var targetEl = document.querySelector(targetUrl.hash);
        if (targetEl) {
          e.preventDefault();
          dissolveOut(120).then(function () {
            targetEl.scrollIntoView({ behavior: 'auto' });
            dissolveIn(200);
          });
        }
      } else {
        e.preventDefault();
        dissolveOut(100).then(function () {
          window.scrollTo(0, 0);
          dissolveIn(180);
        });
      }
      return;
    }

    e.preventDefault();
    navigateSoft(targetUrl, true);
  });
})();
