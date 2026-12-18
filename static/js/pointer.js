(function () {
  'use strict';

  var supportsFinePointer =
    window.matchMedia('(any-pointer: fine)').matches ||
    window.matchMedia('(pointer: fine)').matches ||
    !('ontouchstart' in window);
  if (!supportsFinePointer) return;

  var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var pointerEl = document.createElement('div');
  pointerEl.id = 'ss-custom-pointer';
  pointerEl.className = 'ss-pointer';
  pointerEl.setAttribute('aria-hidden', 'true');
  // Apply critical fixed positioning inline so the pointer never enters document flow.
  pointerEl.style.position = 'fixed';
  pointerEl.style.top = '0';
  pointerEl.style.left = '0';
  pointerEl.style.width = '24px';
  pointerEl.style.height = '24px';
  pointerEl.style.pointerEvents = 'none';
  pointerEl.style.zIndex = '2147483647';
  pointerEl.style.opacity = '0';
  pointerEl.innerHTML =
    '<svg class="ss-pointer__svg" width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">' +
    '<path d="M3.5 2.5L20.5 10.2L12.6 12.7L9.8 20.6L3.5 2.5Z" fill="#0B0B0B" stroke="#F5F1E7" stroke-width="1.35" stroke-linejoin="round"/>' +
    '</svg>';

  document.body.appendChild(pointerEl);

  var visible = false;
  var rafPending = false;
  var targetX = -100;
  var targetY = -100;
  var INTERACTIVE_SELECTOR =
    'a, button, input, select, textarea, label, [role="button"], .ss-fancy-btn, .step-card, .role-card';

  function showPointer() {
    if (!visible) {
      visible = true;
      document.documentElement.classList.add('has-custom-pointer');
      pointerEl.classList.add('is-visible');
      pointerEl.style.opacity = '1';
    }
  }

  function hidePointer() {
    if (visible) {
      visible = false;
      pointerEl.classList.remove('is-visible', 'is-hovering', 'is-pressed');
      pointerEl.style.opacity = '0';
    }
  }

  function renderPosition() {
    rafPending = false;
    pointerEl.style.transform = 'translate3d(' + (targetX - 3.5) + 'px, ' + (targetY - 2.5) + 'px, 0)';
  }

  function updateInteractiveState(target) {
    if (reducedMotion || !target || !target.closest) return;
    if (target.closest(INTERACTIVE_SELECTOR)) {
      pointerEl.classList.add('is-hovering');
    } else {
      pointerEl.classList.remove('is-hovering');
    }
  }

  function handleMove(e) {
    if (e.pointerType === 'touch') {
      hidePointer();
      return;
    }
    targetX = e.clientX;
    targetY = e.clientY;
    showPointer();
    updateInteractiveState(e.target);
    if (!rafPending) {
      rafPending = true;
      requestAnimationFrame(renderPosition);
    }
  }

  document.addEventListener('pointermove', handleMove, { passive: true });
  document.addEventListener('mousemove', handleMove, { passive: true });

  document.addEventListener(
    'pointerdown',
    function (e) {
      if (e.pointerType === 'touch') return;
      targetX = e.clientX;
      targetY = e.clientY;
      showPointer();
      if (!reducedMotion) {
        pointerEl.classList.add('is-pressed');
      }
      if (!rafPending) {
        rafPending = true;
        requestAnimationFrame(renderPosition);
      }
    },
    { passive: true }
  );

  document.addEventListener(
    'pointerup',
    function () {
      pointerEl.classList.remove('is-pressed');
    },
    { passive: true }
  );

  document.addEventListener('mouseleave', hidePointer);
  window.addEventListener('blur', hidePointer);
})();
