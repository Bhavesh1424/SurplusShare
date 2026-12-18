(function () {
  'use strict';

  function formatRemaining(seconds) {
    if (seconds <= 0) return 'Expired';
    var h = Math.floor(seconds / 3600);
    var m = Math.floor((seconds % 3600) / 60);
    var s = seconds % 60;
    var pad = function (n) { return String(n).padStart(2, '0'); };
    return pad(h) + ':' + pad(m) + ':' + pad(s) + ' left';
  }

  function updateTimers() {
    var nowMs = Date.now();
    document.querySelectorAll('[data-expiry]').forEach(function (el) {
      var raw = el.getAttribute('data-expiry');
      var targetMs = Date.parse(raw);
      if (isNaN(targetMs)) return;

      var remainingSec = Math.floor((targetMs - nowMs) / 1000);
      el.textContent = formatRemaining(remainingSec);

      if (remainingSec < 1800) {
        el.classList.add('is-urgent');
      } else {
        el.classList.remove('is-urgent');
      }
    });
  }

  window.updateSurplusCountdowns = updateTimers;

  if (document.querySelectorAll('[data-expiry]').length || document.getElementById('board-grid')) {
    updateTimers();
    if (!window.__surplusCountdownInterval) {
      window.__surplusCountdownInterval = setInterval(updateTimers, 1000);
    }
  }
})();
