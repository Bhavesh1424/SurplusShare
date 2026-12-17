/**
 * SurplusShare — WebGL Liquid Logo Effect
 * Renders the exact supplied brand artwork onto a Three.js shader plane
 * with subtle ambient liquid waves, mouse-responsive ripples, micro-refraction,
 * and smooth decay back to a crisp resting state.
 */
(function () {
  'use strict';

  function initLiquidLogo() {
    var container = document.getElementById('liquid-logo-stage');
    var fallbackImg = document.getElementById('hero-logo-fallback');
    if (!container || !fallbackImg) return;

    var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reducedMotion || typeof THREE === 'undefined') {
      return; // Keep crisp static <img> fallback visible
    }

    var width = container.clientWidth || 440;
    var height = container.clientHeight || 96;

    var renderer;
    try {
      renderer = new THREE.WebGLRenderer({
        alpha: true,
        antialias: true,
        premultipliedAlpha: true,
        powerPreference: 'high-performance'
      });
    } catch (e) {
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.setClearColor(0x000000, 0);

    var scene = new THREE.Scene();
    var camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 2);
    camera.position.z = 1;

    var uniforms = {
      uTexture: { value: null },
      uTime: { value: 0 },
      uMouse: { value: new THREE.Vector2(0.5, 0.5) },
      uVelocity: { value: new THREE.Vector2(0, 0) },
      uHover: { value: 0 },
      uRippleTime: { value: 99.0 },
      uRippleOrigin: { value: new THREE.Vector2(0.5, 0.5) },
      uRippleStrength: { value: 0 },
      uPadding: { value: new THREE.Vector2(0.04, 0.12) }
    };

    var vertexShader = [
      'varying vec2 vUv;',
      'void main() {',
      '  vUv = uv;',
      '  gl_Position = vec4(position.xy, 0.0, 1.0);',
      '}'
    ].join('\n');

    var fragmentShader = [
      'precision highp float;',
      'uniform sampler2D uTexture;',
      'uniform float uTime;',
      'uniform vec2 uMouse;',
      'uniform vec2 uVelocity;',
      'uniform float uHover;',
      'uniform float uRippleTime;',
      'uniform vec2 uRippleOrigin;',
      'uniform float uRippleStrength;',
      'uniform vec2 uPadding;',
      'varying vec2 vUv;',
      '',
      'vec4 sampleLogo(vec2 uv) {',
      '  vec2 inner = (uv - uPadding) / (1.0 - 2.0 * uPadding);',
      '  if (inner.x < 0.0 || inner.x > 1.0 || inner.y < 0.0 || inner.y > 1.0) {',
      '    return vec4(0.0);',
      '  }',
      '  return texture2D(uTexture, inner);',
      '}',
      '',
      'void main() {',
      '  // Subtle ambient liquid wave (kept small so wordmark stays crisp & readable)',
      '  float waveX = sin(vUv.y * 7.5 + uTime * 1.15) * cos(vUv.x * 4.2 - uTime * 0.75);',
      '  float waveY = cos(vUv.x * 6.0 + uTime * 0.95) * sin(vUv.y * 5.2 + uTime * 0.65);',
      '  vec2 ambientOffset = vec2(waveX, waveY) * vec2(0.0012, 0.0020);',
      '',
      '  // Mouse-responsive ripple & directional fluid displacement',
      '  vec2 toMouse = vUv - uMouse;',
      '  vec2 aspectDelta = vec2(toMouse.x * 3.8, toMouse.y);',
      '  float dist = length(aspectDelta);',
      '  float hoverFalloff = exp(-dist * 3.6) * uHover;',
      '',
      '  vec2 rippleDelta = vec2((vUv.x - uRippleOrigin.x) * 3.8, vUv.y - uRippleOrigin.y);',
      '  float rDist = length(rippleDelta);',
      '  float ringWave = sin(rDist * 22.0 - uRippleTime * 7.5) * exp(-rDist * 2.8) * exp(-uRippleTime * 1.9);',
      '  vec2 rDir = normalize(rippleDelta + vec2(0.0001));',
      '  vec2 rippleOffset = rDir * ringWave * 0.011 * uRippleStrength;',
      '',
      '  vec2 dragOffset = uVelocity * hoverFalloff * 0.022;',
      '  vec2 totalOffset = ambientOffset + rippleOffset + dragOffset;',
      '  vec2 displacedUv = vUv + totalOffset;',
      '',
      '  // Subtle warm refraction dispersion proportional to active fluid motion',
      '  float refractAmt = (length(rippleOffset) + length(dragOffset)) * 0.36;',
      '  vec4 cR = sampleLogo(displacedUv + vec2(refractAmt, 0.0));',
      '  vec4 cG = sampleLogo(displacedUv);',
      '  vec4 cB = sampleLogo(displacedUv - vec2(refractAmt, 0.0));',
      '',
      '  float a = cG.a;',
      '  if (a < 0.01) discard;',
      '',
      '  vec3 color = vec3(cR.r, cG.g, cB.b);',
      '  float crest = max(0.0, ringWave) * uRippleStrength * 0.14;',
      '  color = mix(color, vec3(0.949, 0.631, 0.106), crest);',
      '',
      '  // Output premultiplied alpha to match WebGL canvas compositing cleanly',
      '  gl_FragColor = vec4(color * a, a);',
      '}'
    ].join('\n');

    var geometry = new THREE.PlaneGeometry(2, 2);
    var material = new THREE.ShaderMaterial({
      uniforms: uniforms,
      vertexShader: vertexShader,
      fragmentShader: fragmentShader,
      transparent: true,
      depthTest: false,
      depthWrite: false
    });

    var quad = new THREE.Mesh(geometry, material);
    quad.frustumCulled = false;
    scene.add(quad);

    var targetMouse = new THREE.Vector2(0.5, 0.5);
    var smoothMouse = new THREE.Vector2(0.5, 0.5);
    var prevMouse = new THREE.Vector2(0.5, 0.5);
    var targetHover = 0;
    var isVisible = true;
    var rafId = null;
    var lastTime = performance.now();

    function verifyCanvasHasPixels() {
      try {
        var gl = renderer.getContext();
        var w = renderer.domElement.width;
        var h = renderer.domElement.height;
        if (!w || !h) return false;
        var rowY = Math.floor(h * 0.5);
        var buf = new Uint8Array(w * 4);
        gl.readPixels(0, rowY, w, 1, gl.RGBA, gl.UNSIGNED_BYTE, buf);
        for (var i = 3; i < buf.length; i += 4) {
          if (buf[i] > 10) return true;
        }
        return false;
      } catch (err) {
        return false;
      }
    }

    function activateCanvas() {
      if (!renderer.domElement.parentNode) {
        container.appendChild(renderer.domElement);
      }
      renderer.domElement.style.opacity = '1';
      fallbackImg.classList.add('is-webgl-active');
    }

    function uploadAndStart(img) {
      try {
        var w = container.clientWidth || 440;
        var h = container.clientHeight || 96;
        renderer.setSize(w, h);

        var texture = new THREE.Texture(img);
        texture.minFilter = THREE.LinearFilter;
        texture.magFilter = THREE.LinearFilter;
        texture.wrapS = THREE.ClampToEdgeWrapping;
        texture.wrapT = THREE.ClampToEdgeWrapping;
        texture.generateMipmaps = false;
        texture.needsUpdate = true;

        uniforms.uTexture.value = texture;
        renderer.render(scene, camera);

        if (!verifyCanvasHasPixels()) {
          // Keep crisp static <img> fallback visible if WebGL did not draw
          renderer.dispose();
          return;
        }

        activateCanvas();
        startLoop();
      } catch (err) {
        // Keep static <img> fallback visible cleanly
      }
    }

    function bindTextureFromImage(img) {
      if (typeof img.decode === 'function') {
        img.decode().then(function () {
          uploadAndStart(img);
        }).catch(function () {
          uploadAndStart(img);
        });
      } else {
        uploadAndStart(img);
      }
    }

    if (fallbackImg.complete && fallbackImg.naturalWidth > 0) {
      bindTextureFromImage(fallbackImg);
    } else {
      fallbackImg.addEventListener('load', function () {
        bindTextureFromImage(fallbackImg);
      }, { once: true });
    }

    function updateMouse(clientX, clientY, triggerRipple) {
      var rect = container.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      var nx = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
      var ny = Math.max(0, Math.min(1, 1.0 - (clientY - rect.top) / rect.height));
      targetMouse.set(nx, ny);
      targetHover = 1;

      if (triggerRipple) {
        uniforms.uRippleOrigin.value.set(nx, ny);
        uniforms.uRippleTime.value = 0.0;
        uniforms.uRippleStrength.value = 1.0;
      }
    }

    container.addEventListener('pointerenter', function (e) {
      updateMouse(e.clientX, e.clientY, true);
    });

    container.addEventListener('pointermove', function (e) {
      var dx = Math.abs(e.movementX || 0);
      var dy = Math.abs(e.movementY || 0);
      var trigger = (dx + dy) > 14 && uniforms.uRippleTime.value > 0.22;
      updateMouse(e.clientX, e.clientY, trigger);
    });

    container.addEventListener('pointerdown', function (e) {
      updateMouse(e.clientX, e.clientY, true);
      uniforms.uRippleStrength.value = 1.25;
    });

    container.addEventListener('pointerleave', function () {
      targetHover = 0;
    });

    function handleResize() {
      var w = container.clientWidth;
      var h = container.clientHeight;
      if (!w || !h) return;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(w, h);
    }

    if ('ResizeObserver' in window) {
      var ro = new ResizeObserver(handleResize);
      ro.observe(container);
    } else {
      window.addEventListener('resize', handleResize);
    }

    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(function (entries) {
        isVisible = entries[0].isIntersecting;
        if (isVisible && !rafId && fallbackImg.classList.contains('is-webgl-active')) {
          lastTime = performance.now();
          startLoop();
        }
      }, { threshold: 0.05 });
      io.observe(container);
    }

    function tick(now) {
      if (!isVisible) {
        rafId = null;
        return;
      }

      var dt = Math.min(0.05, (now - lastTime) / 1000);
      lastTime = now;

      uniforms.uTime.value += dt;
      uniforms.uRippleTime.value += dt;
      uniforms.uRippleStrength.value *= Math.pow(0.28, dt);

      prevMouse.copy(smoothMouse);
      smoothMouse.lerp(targetMouse, Math.min(1, dt * 10));
      uniforms.uMouse.value.copy(smoothMouse);

      var velX = (smoothMouse.x - prevMouse.x) / Math.max(dt, 0.008);
      var velY = (smoothMouse.y - prevMouse.y) / Math.max(dt, 0.008);
      uniforms.uVelocity.value.lerp(new THREE.Vector2(
        Math.max(-1.5, Math.min(1.5, velX * 0.08)),
        Math.max(-1.5, Math.min(1.5, velY * 0.08))
      ), Math.min(1, dt * 8));

      uniforms.uHover.value += (targetHover - uniforms.uHover.value) * Math.min(1, dt * 5);

      renderer.render(scene, camera);
      rafId = requestAnimationFrame(tick);
    }

    function startLoop() {
      if (rafId) return;
      lastTime = performance.now();
      rafId = requestAnimationFrame(tick);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initLiquidLogo);
  } else {
    initLiquidLogo();
  }
})();
