/**
 * SurplusShare — Interactive 3D Hero Sculpture (Three.js)
 * Sculptural ceramic bowl with wholesome food detail, organic forest-green & amber
 * wrapping ribbons, botanical leaf accent, studio lighting, soft shadows, and particles.
 */
(function () {
  'use strict';

  function scheduleLazyInit(fn) {
    var stage = document.getElementById('hero-3d-stage');
    if (!stage) return;

    if ('IntersectionObserver' in window) {
      var observer = new IntersectionObserver(function (entries) {
        if (entries[0].isIntersecting) {
          observer.disconnect();
          if ('requestIdleCallback' in window) {
            requestIdleCallback(fn, { timeout: 250 });
          } else {
            setTimeout(fn, 16);
          }
        }
      }, { rootMargin: '120px' });
      observer.observe(stage);
    } else {
      setTimeout(fn, 16);
    }
  }

  function srgb(hex) {
    return new THREE.Color(hex).convertSRGBToLinear();
  }

  function createStudioEnvironment(renderer) {
    var pmrem = new THREE.PMREMGenerator(renderer);
    pmrem.compileEquirectangularShader();

    var envScene = new THREE.Scene();
    envScene.background = srgb(0x4E4940);

    // Overhead warm ivory softbox
    var topPanel = new THREE.Mesh(
      new THREE.PlaneGeometry(12, 12),
      new THREE.MeshBasicMaterial({ color: srgb(0xF5EFE2), side: THREE.DoubleSide })
    );
    topPanel.position.set(0, 7, 0);
    topPanel.rotation.x = Math.PI / 2;
    envScene.add(topPanel);

    // Left warm amber rim softbox
    var amberPanel = new THREE.Mesh(
      new THREE.PlaneGeometry(7, 9),
      new THREE.MeshBasicMaterial({ color: srgb(0xE89B24), side: THREE.DoubleSide })
    );
    amberPanel.position.set(-8, 2.5, 3);
    amberPanel.lookAt(0, 0, 0);
    envScene.add(amberPanel);

    // Right warm neutral fill softbox
    var fillPanel = new THREE.Mesh(
      new THREE.PlaneGeometry(8, 8),
      new THREE.MeshBasicMaterial({ color: srgb(0xC9C0B0), side: THREE.DoubleSide })
    );
    fillPanel.position.set(8, 3, 4);
    fillPanel.lookAt(0, 0, 0);
    envScene.add(fillPanel);

    // Ground bounce tinted deeply with forest green
    var bouncePanel = new THREE.Mesh(
      new THREE.PlaneGeometry(16, 16),
      new THREE.MeshBasicMaterial({ color: srgb(0x2F4738), side: THREE.DoubleSide })
    );
    bouncePanel.position.set(0, -6, 0);
    bouncePanel.rotation.x = -Math.PI / 2;
    envScene.add(bouncePanel);

    var envRT = pmrem.fromScene(envScene, 0.04);
    pmrem.dispose();
    return envRT.texture;
  }

  function createContactShadowTexture() {
    var canvas = document.createElement('canvas');
    canvas.width = 256;
    canvas.height = 256;
    var ctx = canvas.getContext('2d');
    var grad = ctx.createRadialGradient(128, 128, 10, 128, 128, 124);
    grad.addColorStop(0.0, 'rgba(36, 34, 31, 0.28)');
    grad.addColorStop(0.45, 'rgba(36, 34, 31, 0.12)');
    grad.addColorStop(1.0, 'rgba(36, 34, 31, 0.0)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 256, 256);
    var tex = new THREE.CanvasTexture(canvas);
    tex.needsUpdate = true;
    return tex;
  }

  /**
   * Builds a smooth, flat-profiled sculptural ribbon mesh along a closed CatmullRomCurve3.
   */
  function createSculpturalRibbon(curve, segments, halfWidth, halfThick, twistCycles) {
    var profile = [];
    var ringPts = 14;
    for (var j = 0; j < ringPts; j++) {
      var a = (j / ringPts) * Math.PI * 2;
      // Squircle-ellipse cross section for a refined beveled ribbon band
      var cosA = Math.cos(a);
      var sinA = Math.sin(a);
      var px = Math.sign(cosA) * Math.pow(Math.abs(cosA), 0.72) * halfWidth;
      var py = Math.sign(sinA) * Math.pow(Math.abs(sinA), 0.85) * halfThick;
      profile.push(new THREE.Vector2(px, py));
    }

    var frames = curve.computeFrenetFrames(segments, true);
    var positions = [];
    var normals = [];
    var indices = [];

    for (var i = 0; i <= segments; i++) {
      var u = (i % segments) / segments;
      var pt = curve.getPointAt(u);
      var N = frames.normals[i % segments];
      var B = frames.binormals[i % segments];
      var twist = u * Math.PI * 2 * twistCycles;
      var ct = Math.cos(twist);
      var st = Math.sin(twist);

      var rn = new THREE.Vector3().addScaledVector(N, ct).addScaledVector(B, st);
      var rb = new THREE.Vector3().addScaledVector(N, -st).addScaledVector(B, ct);

      for (var k = 0; k < ringPts; k++) {
        var p2 = profile[k];
        var v = new THREE.Vector3()
          .copy(pt)
          .addScaledVector(rn, p2.x)
          .addScaledVector(rb, p2.y);
        positions.push(v.x, v.y, v.z);

        var nVec = new THREE.Vector3()
          .addScaledVector(rn, p2.x / (halfWidth || 1))
          .addScaledVector(rb, p2.y / (halfThick || 1))
          .normalize();
        normals.push(nVec.x, nVec.y, nVec.z);
      }
    }

    for (var s = 0; s < segments; s++) {
      for (var r = 0; r < ringPts; r++) {
        var nextR = (r + 1) % ringPts;
        var aIdx = s * ringPts + r;
        var bIdx = (s + 1) * ringPts + r;
        var cIdx = (s + 1) * ringPts + nextR;
        var dIdx = s * ringPts + nextR;
        indices.push(aIdx, bIdx, dIdx);
        indices.push(bIdx, cIdx, dIdx);
      }
    }

    var geom = new THREE.BufferGeometry();
    geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geom.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
    geom.setIndex(indices);
    geom.computeVertexNormals();
    return geom;
  }

  function createCurvedLeafGeometry(length, width) {
    var shape = new THREE.Shape();
    shape.moveTo(0, 0);
    shape.bezierCurveTo(width * 0.65, length * 0.25, width * 0.55, length * 0.72, 0, length);
    shape.bezierCurveTo(-width * 0.55, length * 0.72, -width * 0.65, length * 0.25, 0, 0);

    var geom = new THREE.ExtrudeGeometry(shape, {
      depth: 0.018,
      bevelEnabled: true,
      bevelThickness: 0.008,
      bevelSize: 0.008,
      bevelSegments: 2,
      curveSegments: 16
    });

    // Apply gentle longitudinal arch and V-crease along midrib
    var pos = geom.attributes.position;
    for (var i = 0; i < pos.count; i++) {
      var x = pos.getX(i);
      var y = pos.getY(i);
      var z = pos.getZ(i);
      var t = Math.max(0, Math.min(1, y / length));
      var arch = Math.sin(t * Math.PI) * 0.14 - t * t * 0.09;
      var crease = Math.abs(x) * 0.18;
      pos.setZ(i, z + arch + crease);
    }
    geom.computeVertexNormals();
    return geom;
  }

  function initHero3D() {
    var stage = document.getElementById('hero-3d-stage');
    var fallback = document.getElementById('hero-3d-fallback');
    if (!stage) return;

    if (typeof THREE === 'undefined') return;

    var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var width = stage.clientWidth || 520;
    var height = stage.clientHeight || 500;

    var renderer;
    try {
      renderer = new THREE.WebGLRenderer({
        alpha: true,
        antialias: true,
        powerPreference: 'high-performance'
      });
    } catch (e) {
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.setClearColor(0x000000, 0);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 0.94;

    var scene = new THREE.Scene();
    scene.environment = createStudioEnvironment(renderer);

    var camera = new THREE.PerspectiveCamera(34, width / height, 0.1, 40);
    var baseCamPos = new THREE.Vector3(0.15, 1.85, 6.85);
    camera.position.copy(baseCamPos);
    camera.lookAt(0, 0.05, 0);

    // Studio Lighting (balanced for rich contrast & sculptural depth)
    var hemiLight = new THREE.HemisphereLight(srgb(0xFBF6EB), srgb(0x6C6458), 0.45);
    scene.add(hemiLight);

    var keyLight = new THREE.DirectionalLight(srgb(0xFFF3DE), 1.35);
    keyLight.position.set(3.8, 6.2, 4.4);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.width = 1024;
    keyLight.shadow.mapSize.height = 1024;
    keyLight.shadow.camera.near = 1;
    keyLight.shadow.camera.far = 16;
    keyLight.shadow.camera.left = -3.2;
    keyLight.shadow.camera.right = 3.2;
    keyLight.shadow.camera.top = 3.2;
    keyLight.shadow.camera.bottom = -3.2;
    keyLight.shadow.bias = -0.0005;
    scene.add(keyLight);

    var forestFill = new THREE.DirectionalLight(srgb(0x2D6443), 0.42);
    forestFill.position.set(-4.5, 1.5, 2.5);
    scene.add(forestFill);

    var amberRim = new THREE.PointLight(srgb(0xF2A11B), 1.15, 12);
    amberRim.position.set(-2.6, 2.6, -3.0);
    scene.add(amberRim);

    // Ground shadow catcher + subtle AO contact disc
    var floorGroup = new THREE.Group();
    floorGroup.position.y = -1.16;
    scene.add(floorGroup);

    var shadowFloor = new THREE.Mesh(
      new THREE.CircleGeometry(4.6, 48),
      new THREE.ShadowMaterial({ opacity: 0.13 })
    );
    shadowFloor.rotation.x = -Math.PI / 2;
    shadowFloor.receiveShadow = true;
    floorGroup.add(shadowFloor);

    var aoDisc = new THREE.Mesh(
      new THREE.PlaneGeometry(3.4, 3.4),
      new THREE.MeshBasicMaterial({
        map: createContactShadowTexture(),
        transparent: true,
        depthWrite: false,
        opacity: 0.72
      })
    );
    aoDisc.rotation.x = -Math.PI / 2;
    aoDisc.position.y = 0.005;
    floorGroup.add(aoDisc);

    // Main Sculpture Root Group
    var rootGroup = new THREE.Group();
    rootGroup.position.y = 0.05;
    scene.add(rootGroup);

    var bowlAssembly = new THREE.Group();
    rootGroup.add(bowlAssembly);

    // 1. Premium Ceramic Bowl (LatheGeometry)
    var bowlPoints = [
      new THREE.Vector2(0.0, -0.64),
      new THREE.Vector2(0.54, -0.64),
      new THREE.Vector2(0.60, -0.68),
      new THREE.Vector2(0.66, -0.58),
      new THREE.Vector2(0.95, -0.44),
      new THREE.Vector2(1.26, -0.18),
      new THREE.Vector2(1.42, 0.14),
      new THREE.Vector2(1.46, 0.34),
      new THREE.Vector2(1.42, 0.39),
      new THREE.Vector2(1.34, 0.36),
      new THREE.Vector2(1.28, 0.12),
      new THREE.Vector2(1.10, -0.16),
      new THREE.Vector2(0.76, -0.34),
      new THREE.Vector2(0.32, -0.42),
      new THREE.Vector2(0.0, -0.43)
    ];

    var bowlGeom = new THREE.LatheGeometry(bowlPoints, 80);
    var bowlMat = new THREE.MeshPhysicalMaterial({
      color: srgb(0xDDD0BC),
      roughness: 0.34,
      metalness: 0.03,
      clearcoat: 0.28,
      clearcoatRoughness: 0.26,
      envMapIntensity: 0.78
    });
    var bowlMesh = new THREE.Mesh(bowlGeom, bowlMat);
    bowlMesh.castShadow = true;
    bowlMesh.receiveShadow = true;
    bowlAssembly.add(bowlMesh);

    // Subtle warm stoneware rim detail
    var rimAccent = new THREE.Mesh(
      new THREE.TorusGeometry(1.40, 0.018, 16, 80),
      new THREE.MeshStandardMaterial({
        color: srgb(0x9C8972),
        roughness: 0.48,
        metalness: 0.06
      })
    );
    rimAccent.rotation.x = Math.PI / 2;
    rimAccent.position.y = 0.37;
    bowlAssembly.add(rimAccent);

    // 2. Fresh Wholesome Food Composition inside Bowl
    var foodGroup = new THREE.Group();
    foodGroup.position.y = 0.06;
    bowlAssembly.add(foodGroup);

    // Sculpted saffron/amber grain mound
    var moundGeom = new THREE.IcosahedronGeometry(1.12, 4);
    var mPos = moundGeom.attributes.position;
    for (var i = 0; i < mPos.count; i++) {
      var mx = mPos.getX(i);
      var my = mPos.getY(i);
      var mz = mPos.getZ(i);
      // Flatten bottom, sculpt soft organic grain undulations on top
      var yScaled = my > 0 ? my * 0.42 : my * 0.25;
      var relief = Math.sin(mx * 5.2 + mz * 3.1) * Math.cos(mz * 4.7 - mx * 2.4) * 0.045;
      var radial = Math.sqrt(mx * mx + mz * mz);
      var taper = Math.max(0.75, 1.0 - radial * 0.12);
      mPos.setXYZ(i, mx * 1.04, yScaled + (my > 0 ? relief * taper : 0), mz * 1.04);
    }
    moundGeom.computeVertexNormals();

    var moundMat = new THREE.MeshStandardMaterial({
      color: srgb(0xD97F14),
      roughness: 0.74,
      metalness: 0.02,
      envMapIntensity: 0.55
    });
    var moundMesh = new THREE.Mesh(moundGeom, moundMat);
    moundMesh.castShadow = true;
    moundMesh.receiveShadow = true;
    foodGroup.add(moundMesh);

    // Subtle sculpted herb/spice accents nestled on top
    var accentItems = [
      { pos: [-0.26, 0.40, 0.18], scale: [0.16, 0.12, 0.16], color: 0x1B462C },
      { pos: [0.30, 0.37, -0.14], scale: [0.14, 0.11, 0.14], color: 0x123020 },
      { pos: [0.06, 0.43, 0.28], scale: [0.11, 0.09, 0.11], color: 0xE68A0F },
      { pos: [-0.14, 0.41, -0.25], scale: [0.12, 0.09, 0.12], color: 0x9C4714 }
    ];
    accentItems.forEach(function (item) {
      var g = new THREE.Mesh(
        new THREE.IcosahedronGeometry(1, 2),
        new THREE.MeshStandardMaterial({
          color: srgb(item.color),
          roughness: 0.48,
          metalness: 0.04
        })
      );
      g.position.set(item.pos[0], item.pos[1], item.pos[2]);
      g.scale.set(item.scale[0], item.scale[1], item.scale[2]);
      g.castShadow = true;
      foodGroup.add(g);
    });

    // Two small deep-green culinary garnish leaves on the crest
    var garnishLeafGeom = createCurvedLeafGeometry(0.42, 0.16);
    var garnishMat = new THREE.MeshStandardMaterial({
      color: srgb(0x163B28),
      roughness: 0.38,
      metalness: 0.04,
      side: THREE.DoubleSide
    });
    var gl1 = new THREE.Mesh(garnishLeafGeom, garnishMat);
    gl1.position.set(-0.02, 0.43, 0.02);
    gl1.rotation.set(1.15, 0.4, -0.5);
    gl1.castShadow = true;
    foodGroup.add(gl1);

    var gl2 = new THREE.Mesh(garnishLeafGeom, garnishMat);
    gl2.position.set(0.05, 0.41, -0.04);
    gl2.rotation.set(1.22, -1.8, 0.3);
    gl2.scale.setScalar(0.85);
    gl2.castShadow = true;
    foodGroup.add(gl2);

    // 3. Organic Sculptural Ribbons Wrapping Around the Bowl
    var ribbonGroup = new THREE.Group();
    rootGroup.add(ribbonGroup);

    // Forest Green Ribbon (graceful diagonal orbit cradling the bowl)
    var greenPts = [];
    var nPts = 24;
    for (var p = 0; p < nPts; p++) {
      var ang = (p / nPts) * Math.PI * 2;
      var rad = 1.82 + Math.sin(ang * 2.0) * 0.22;
      var gx = Math.cos(ang) * rad;
      var gz = Math.sin(ang) * rad;
      var gy = Math.sin(ang + 0.6) * 0.56 + Math.cos(ang * 2.0) * 0.14;
      greenPts.push(new THREE.Vector3(gx, gy, gz));
    }
    var greenCurve = new THREE.CatmullRomCurve3(greenPts, true, 'catmullrom', 0.5);
    var greenRibbonGeom = createSculpturalRibbon(greenCurve, 180, 0.105, 0.022, 1);
    var greenRibbonMat = new THREE.MeshPhysicalMaterial({
      color: srgb(0x163B28),
      roughness: 0.30,
      metalness: 0.12,
      clearcoat: 0.22,
      envMapIntensity: 0.72
    });
    var greenRibbon = new THREE.Mesh(greenRibbonGeom, greenRibbonMat);
    greenRibbon.castShadow = true;
    greenRibbon.receiveShadow = true;
    ribbonGroup.add(greenRibbon);

    // Warm Amber Ribbon (counter-flowing outer arc)
    var amberPts = [];
    for (var q = 0; q < nPts; q++) {
      var ang2 = (q / nPts) * Math.PI * 2;
      var rad2 = 1.98 + Math.cos(ang2 * 2.0 + 0.9) * 0.24;
      var ax = Math.cos(ang2) * rad2;
      var az = Math.sin(ang2) * rad2;
      var ay = -Math.sin(ang2 - 0.5) * 0.48 + Math.sin(ang2 * 2.0) * 0.16;
      amberPts.push(new THREE.Vector3(ax, ay, az));
    }
    var amberCurve = new THREE.CatmullRomCurve3(amberPts, true, 'catmullrom', 0.5);
    var amberRibbonGeom = createSculpturalRibbon(amberCurve, 180, 0.075, 0.017, -1);
    var amberRibbonMat = new THREE.MeshPhysicalMaterial({
      color: srgb(0xD8810B),
      roughness: 0.24,
      metalness: 0.34,
      clearcoat: 0.32,
      envMapIntensity: 0.85
    });
    var amberRibbon = new THREE.Mesh(amberRibbonGeom, amberRibbonMat);
    amberRibbon.castShadow = true;
    ribbonGroup.add(amberRibbon);

    // 4. Subtle Botanical Leaf Detail hovering beside the ribbon crest
    var heroLeaf = new THREE.Mesh(
      createCurvedLeafGeometry(0.68, 0.26),
      new THREE.MeshPhysicalMaterial({
        color: srgb(0x123321),
        roughness: 0.34,
        metalness: 0.06,
        clearcoat: 0.18,
        envMapIntensity: 0.65,
        side: THREE.DoubleSide
      })
    );
    heroLeaf.position.set(1.52, 0.55, 0.55);
    heroLeaf.rotation.set(0.65, -0.55, -0.45);
    heroLeaf.castShadow = true;
    ribbonGroup.add(heroLeaf);

    // 5. Elegant Floating Particles
    var particleCount = 44;
    var pPositions = new Float32Array(particleCount * 3);
    var pSeeds = new Float32Array(particleCount);
    var pColors = new Float32Array(particleCount * 3);
    var colAmber = srgb(0xE08B0E);
    var colGreen = srgb(0x163B28);

    for (var k = 0; k < particleCount; k++) {
      var theta = (k / particleCount) * Math.PI * 2 + (k % 5) * 0.4;
      var radius = 1.45 + (k % 7) * 0.24;
      pPositions[k * 3] = Math.cos(theta) * radius;
      pPositions[k * 3 + 1] = -0.8 + ((k * 37) % 100) / 100 * 2.5;
      pPositions[k * 3 + 2] = Math.sin(theta) * radius;
      pSeeds[k] = k * 0.73;

      var c = (k % 3 === 0) ? colGreen : colAmber;
      pColors[k * 3] = c.r;
      pColors[k * 3 + 1] = c.g;
      pColors[k * 3 + 2] = c.b;
    }

    var pGeom = new THREE.BufferGeometry();
    pGeom.setAttribute('position', new THREE.BufferAttribute(pPositions, 3));
    pGeom.setAttribute('aSeed', new THREE.BufferAttribute(pSeeds, 1));
    pGeom.setAttribute('aColor', new THREE.BufferAttribute(pColors, 3));

    var pMat = new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 2) }
      },
      vertexShader: [
        'attribute float aSeed;',
        'attribute vec3 aColor;',
        'uniform float uTime;',
        'uniform float uPixelRatio;',
        'varying vec3 vColor;',
        'varying float vAlpha;',
        'void main() {',
        '  vColor = aColor;',
        '  vec3 pos = position;',
        '  float cycle = mod(pos.y + uTime * 0.14 + aSeed * 0.2, 2.5) - 0.85;',
        '  pos.y = cycle;',
        '  pos.x += sin(uTime * 0.5 + aSeed) * 0.08;',
        '  pos.z += cos(uTime * 0.45 + aSeed) * 0.08;',
        '  float heightFade = smoothstep(-0.85, -0.35, cycle) * (1.0 - smoothstep(1.1, 1.65, cycle));',
        '  vAlpha = heightFade * 0.68;',
        '  vec4 mvPos = modelViewMatrix * vec4(pos, 1.0);',
        '  gl_PointSize = (18.0 + sin(aSeed) * 6.0) * uPixelRatio / -mvPos.z;',
        '  gl_Position = projectionMatrix * mvPos;',
        '}'
      ].join('\n'),
      fragmentShader: [
        'varying vec3 vColor;',
        'varying float vAlpha;',
        'void main() {',
        '  float d = length(gl_PointCoord - vec2(0.5));',
        '  float soft = 1.0 - smoothstep(0.15, 0.5, d);',
        '  if (soft < 0.02) discard;',
        '  gl_FragColor = vec4(vColor, soft * vAlpha);',
        '}'
      ].join('\n'),
      transparent: true,
      depthWrite: false
    });

    var particles = new THREE.Points(pGeom, pMat);
    scene.add(particles);

    // Responsive Scale Logic (Desktop / Tablet / Mobile)
    function applyResponsiveScale() {
      var vw = window.innerWidth;
      var s = 1.0;
      if (vw <= 760) {
        s = 0.82;
      } else if (vw <= 1024) {
        s = 0.88;
      }
      rootGroup.scale.setScalar(s);
      floorGroup.scale.setScalar(s);
    }
    applyResponsiveScale();

    // Attach canvas smoothly
    renderer.domElement.className = 'hero-3d-canvas';
    stage.appendChild(renderer.domElement);
    if (fallback) {
      fallback.style.display = 'none';
    }

    // Parallax & Pointer State
    var pointer = { x: 0, y: 0 };
    var smoothPointer = { x: 0, y: 0 };
    var heroEl = document.querySelector('.hero');

    function onPointerMove(e) {
      if (window.innerWidth <= 1024) return; // Simplified interactions on tablet/mobile
      var rect = (heroEl || stage).getBoundingClientRect();
      var nx = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      var ny = ((e.clientY - rect.top) / rect.height) * 2 - 1;
      pointer.x = Math.max(-1, Math.min(1, nx));
      pointer.y = Math.max(-1, Math.min(1, ny));
    }

    function onPointerLeave() {
      pointer.x = 0;
      pointer.y = 0;
    }

    if (heroEl) {
      heroEl.addEventListener('pointermove', onPointerMove, { passive: true });
      heroEl.addEventListener('pointerleave', onPointerLeave, { passive: true });
    }

    // ResizeObserver for crisp layout
    function onResize() {
      var w = stage.clientWidth;
      var h = stage.clientHeight;
      if (!w || !h) return;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      renderer.setPixelRatio(dpr);
      renderer.setSize(w, h);
      pMat.uniforms.uPixelRatio.value = dpr;
      applyResponsiveScale();
    }

    if ('ResizeObserver' in window) {
      var ro = new ResizeObserver(onResize);
      ro.observe(stage);
    } else {
      window.addEventListener('resize', onResize);
    }

    // Render static high-quality frame for reduced-motion users
    if (reducedMotion) {
      bowlAssembly.rotation.y = 0.45;
      ribbonGroup.rotation.y = -0.3;
      renderer.render(scene, camera);
      return;
    }

    // Pause animation loop when hero leaves viewport
    var isVisible = true;
    var rafId = null;
    if ('IntersectionObserver' in window) {
      var visObserver = new IntersectionObserver(function (entries) {
        isVisible = entries[0].isIntersecting;
        if (isVisible && !rafId) {
          lastTime = performance.now();
          rafId = requestAnimationFrame(animate);
        }
      }, { threshold: 0.04 });
      visObserver.observe(stage);
    }

    var elapsed = 0;
    var lastTime = performance.now();

    function animate(now) {
      if (!isVisible) {
        rafId = null;
        return;
      }

      var dt = Math.min(0.05, (now - lastTime) / 1000);
      lastTime = now;
      elapsed += dt;

      // Smooth damped pointer interpolation
      var ease = Math.min(1, dt * 3.8);
      smoothPointer.x += (pointer.x - smoothPointer.x) * ease;
      smoothPointer.y += (pointer.y - smoothPointer.y) * ease;

      // Gentle autonomous rotation + organic float
      bowlAssembly.rotation.y = elapsed * 0.22 + smoothPointer.x * 0.28;
      bowlAssembly.position.y = Math.sin(elapsed * 1.05) * 0.055;

      // Counter-drifting sculptural ribbons + subtle breathing tilt
      ribbonGroup.rotation.y = -elapsed * 0.16 + smoothPointer.x * 0.36;
      ribbonGroup.rotation.x = Math.sin(elapsed * 0.72) * 0.06 + smoothPointer.y * 0.14;
      ribbonGroup.rotation.z = Math.cos(elapsed * 0.58) * 0.045;
      ribbonGroup.position.y = Math.sin(elapsed * 1.05 - 0.5) * 0.045;

      // Subtle leaf sway
      heroLeaf.rotation.z = -0.45 + Math.sin(elapsed * 1.3) * 0.06;

      // Subtle amber rim light breathing
      amberRim.intensity = 0.92 + Math.sin(elapsed * 1.2) * 0.16;

      // Smooth camera depth & parallax
      camera.position.x = baseCamPos.x + smoothPointer.x * 0.38;
      camera.position.y = baseCamPos.y - smoothPointer.y * 0.22;
      camera.position.z = baseCamPos.z - Math.abs(smoothPointer.x) * 0.16;
      camera.lookAt(0, 0.04, 0);

      pMat.uniforms.uTime.value = elapsed;

      renderer.render(scene, camera);
      rafId = requestAnimationFrame(animate);
    }

    rafId = requestAnimationFrame(animate);
  }

  scheduleLazyInit(initHero3D);
})();
