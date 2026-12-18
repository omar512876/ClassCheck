// Optional 3D classroom view: scene built from Three.js primitives and real report payload.
(function () {
  "use strict";

  var dataEl = document.getElementById("report-data");
  var stringsEl = document.getElementById("room-strings");
  var canvas = document.getElementById("room-canvas");
  if (!dataEl || !stringsEl || !canvas) return;

  var report, STR;
  try {
    report = JSON.parse(dataEl.textContent);
    STR = JSON.parse(stringsEl.textContent) || {};
  } catch (error) {
    return;
  }

  var configEl = document.getElementById("room-config");
  var CLASS_ID = configEl ? configEl.dataset.classId : "";
  var TEACHER_ID = configEl ? configEl.dataset.teacherId : "";
  var GRID_URL = configEl ? configEl.dataset.gridUrl : "";
  var SEAT_KEY = "classcheck:room-seats:v1:" + TEACHER_ID + ":" + CLASS_ID;

  var stage = document.getElementById("room-stage");
  var loadingEl = document.getElementById("room-loading");
  var emptyHintEl = document.getElementById("room-empty-hint");
  var fallbackEl = document.getElementById("room-fallback");
  var cardEl = document.getElementById("room-card");
  var cardCloseEl = document.getElementById("room-card-close");
  var cardEyebrowEl = document.getElementById("room-card-eyebrow");
  var cardTitleEl = document.getElementById("room-card-title");
  var cardContextEl = document.getElementById("room-card-context");
  var cardBodyEl = document.getElementById("room-card-body");
  var arrangeBtn = document.getElementById("room-arrange");
  var resetBtn = document.getElementById("room-reset");
  var hideBtn = document.getElementById("room-hide-names");
  var prevBtn = document.getElementById("room-prev");
  var nextBtn = document.getElementById("room-next");
  var posEl = document.getElementById("room-student-pos");
  var timelineEl = document.getElementById("room-timeline");
  var timelineOutputEl = document.getElementById("room-timeline-value");
  var statusEl = document.getElementById("room-status");

  function t(key, vars) {
    var text = Object.prototype.hasOwnProperty.call(STR, key) ? String(STR[key]) : key;
    if (vars) {
      Object.keys(vars).forEach(function (name) {
        text = text.split("{" + name + "}").join(String(vars[name]));
      });
    }
    return text;
  }

  function showFallback() {
    if (loadingEl) loadingEl.hidden = true;
    if (emptyHintEl) emptyHintEl.hidden = true;
    if (stage) stage.classList.add("room-stage--fallback");
    canvas.hidden = true;
    if (cardEl) cardEl.hidden = true;
    if (fallbackEl) fallbackEl.hidden = false;
  }

  if (typeof window.THREE === "undefined") {
    showFallback();
    return;
  }

  var header = report.header || {};
  var summary = report.summary || {};
  var breakdown = report.breakdown || {};
  var meta = report.meta || {};
  var headerContext = header.context || {};
  var classroomName = header.title || "";
  var schoolYear = headerContext.school_year || "";
  var assignmentsAll = Array.isArray(breakdown.assignments) ? breakdown.assignments.slice() : [];
  var students = Array.isArray(report.items) ? report.items.slice() : [];
  var totalAssignments = assignmentsAll.length;
  var visibleCount = totalAssignments;
  var visibleAssignments = [];
  var distribution = breakdown.distribution || {};
  var hideNames = false;
  var arrangeMode = false;
  var reduceMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var sceneReady = false;
  var dirty = true;
  var inView = true;
  var docVisible = !document.hidden;

  function clamp(value, low, high) { return Math.min(high, Math.max(low, value)); }

  function computeLayout() {
    var n = students.length;
    var cols = 0;
    var rows = 0;
    if (n > 0) {
      cols = Math.max(1, Math.min(12, Math.ceil(Math.sqrt(n * 1.5))));
      rows = Math.ceil(n / cols);
    }
    return {
      n: n,
      cols: cols,
      rows: rows,
      W: Math.max(14, cols * 2.3 + 4.4),
      D: Math.max(12, 9.4 + rows * 2.35),
      wallH: 7.4
    };
  }
  var layout = computeLayout();

  function clampSeat(x, z) {
    return {
      x: clamp(x, -layout.W / 2 + 1.2, layout.W / 2 - 1.2),
      z: clamp(z, -layout.D / 2 + 4.7, layout.D / 2 - 1.1)
    };
  }

  function defaultSeat(index) {
    if (!layout.cols) return { x: 0, z: 0 };
    var col = index % layout.cols;
    var row = Math.floor(index / layout.cols);
    var x = (col - (layout.cols - 1) / 2) * 2.3;
    var zMin = -layout.D / 2 + 5.2;
    var zMax = layout.D / 2 - 1.5;
    var z = (zMin + zMax) / 2;
    if (layout.rows > 1) {
      z += (row - (layout.rows - 1) / 2) * 2.35;
    }
    return { x: x, z: z };
  }

  function readSeats() {
    try {
      var raw = window.localStorage.getItem(SEAT_KEY);
      if (!raw) return {};
      var parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (error) {
      return {};
    }
  }
  function saveSeats(seats) {
    try { window.localStorage.setItem(SEAT_KEY, JSON.stringify(seats)); } catch (error) { /* storage can be unavailable */ }
  }
  function removeSeats() {
    try { window.localStorage.removeItem(SEAT_KEY); } catch (error) { /* storage can be unavailable */ }
  }
  var savedSeats = readSeats();

  function seatFor(student, index) {
    var stored = savedSeats[String(student.id)];
    if (stored && typeof stored.x === "number" && typeof stored.z === "number" &&
        isFinite(stored.x) && isFinite(stored.z)) {
      return clampSeat(stored.x, stored.z);
    }
    return clampSeat(defaultSeat(index).x, defaultSeat(index).z);
  }

  // ---------- CSS variables (palette + fonts) ----------
  function cssVar(name, fallback) {
    var value = window.getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return value || fallback;
  }
  var COLORS = {
    paper: cssVar("--bg", "#FFF8E8"),
    surface: cssVar("--surface", "#FFFCF4"),
    ink: cssVar("--ink", "#332F2A"),
    muted: cssVar("--muted", "#70685E"),
    line: cssVar("--line", "#F1E6CF"),
    primary: cssVar("--primary", "#D86B4E"),
    primaryHover: cssVar("--primary-hover", "#B84E35"),
    low: cssVar("--low", "#789779"),
    mixed: cssVar("--mid", "#AD741E"),
    high: cssVar("--high", "#B94D43"),
    fontDisplay: cssVar("--font-display", '"Kalam", cursive'),
    fontAccent: cssVar("--font-accent", '"Patrick Hand", system-ui, sans-serif'),
    fontBody: cssVar("--font-body", '"Familjen Grotesk", system-ui, sans-serif')
  };
  var IS_RTL = (document.documentElement.dir || "").toLowerCase() === "rtl";
  var LOCALE = (document.documentElement.lang || "en").split("-")[0] || "en";

  // Quality tier: phones and small screens get fewer pixels and a lighter loop.
  var COARSE_POINTER = !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
  var COMPACT_VIEWPORT = !!(window.matchMedia && window.matchMedia("(max-width: 48rem)").matches);
  var LOW_POWER = COARSE_POINTER || COMPACT_VIEWPORT ||
    (typeof navigator.deviceMemory === "number" && navigator.deviceMemory <= 2);
  var MAX_PIXEL_RATIO = LOW_POWER ? 1.5 : 2;
  var MAX_ANISOTROPY = LOW_POWER ? 2 : 4;
  var FRAME_INTERVAL = LOW_POWER ? (1000 / 30) : (1000 / 60);

  function tint(from, to, amount) {
    return new THREE.Color(from).lerp(new THREE.Color(to), amount);
  }
  function hex(color) { return "#" + color.getHexString(); }

  // ---------- WebGL setup ----------
  var renderer;
  try {
    renderer = new THREE.WebGLRenderer({
      canvas: canvas,
      antialias: !LOW_POWER,
      powerPreference: LOW_POWER ? "default" : "high-performance"
    });
  } catch (error) {
    showFallback();
    return;
  }
  renderer.setClearColor(new THREE.Color(COLORS.paper), 1);
  var currentPixelRatio = 0;
  function applyPixelRatio() {
    var ratio = Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO);
    if (ratio !== currentPixelRatio) {
      currentPixelRatio = ratio;
      renderer.setPixelRatio(ratio);
    }
  }
  applyPixelRatio();
  canvas.addEventListener("webglcontextlost", function (event) {
    event.preventDefault();
    disposeScene();
    if (renderer && renderer.dispose) renderer.dispose();
    showFallback();
  }, false);

  var scene = new THREE.Scene();
  var camera = new THREE.PerspectiveCamera(42, 1, 0.1, 420);
  var raycaster = new THREE.Raycaster();
  raycaster.camera = camera;
  var floorPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  var floorHit = new THREE.Vector3();

  // ---------- tracked resources (disposed on rebuild / unload) ----------
  var geometries = [];
  var materials = [];
  var textures = [];
  var pickables = [];
  var basePickables = [];
  var sheetPickables = [];
  var deskRecords = [];
  var studentTargets = [];
  var res = null;
  var hoveredDesk = null;
  var draggedDesk = null;

  function trackGeo(geo) { geometries.push(geo); return geo; }
  function trackMat(mat) { materials.push(mat); return mat; }
  function trackTex(tex) { textures.push(tex); return tex; }

  function disposeScene() {
    if (scene) {
      while (scene.children.length) scene.remove(scene.children[0]);
    }
    geometries.forEach(function (geo) { if (geo && geo.dispose) geo.dispose(); });
    materials.forEach(function (mat) { if (mat && mat.dispose) mat.dispose(); });
    textures.forEach(function (tex) { if (tex && tex.dispose) tex.dispose(); });
    geometries = [];
    materials = [];
    textures = [];
    pickables = [];
    basePickables = [];
    sheetPickables = [];
    deskRecords = [];
    studentTargets = [];
    res = null;
    hoveredDesk = null;
    draggedDesk = null;
  }

  function makeCanvasTexture(width, height, draw) {
    var surface = document.createElement("canvas");
    surface.width = width;
    surface.height = height;
    var ctx = surface.getContext("2d");
    if (!ctx) return null;
    draw(ctx, width, height);
    var tex = trackTex(new THREE.CanvasTexture(surface));
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = Math.min(MAX_ANISOTROPY, renderer.capabilities.getMaxAnisotropy());
    tex.needsUpdate = true;
    return tex;
  }

  function fitFont(ctx, text, maxWidth, startSize, minSize, family, weight) {
    var size = startSize;
    while (size > minSize) {
      ctx.font = (weight || "700") + " " + size + "px " + family;
      if (ctx.measureText(String(text)).width <= maxWidth) break;
      size -= 2;
    }
    return size;
  }

  function ellipsize(ctx, text, maxWidth) {
    var value = String(text);
    if (ctx.measureText(value).width <= maxWidth) return value;
    var low = 0;
    var high = value.length;
    while (low < high) {
      var mid = Math.ceil((low + high) / 2);
      if (ctx.measureText(value.slice(0, mid) + "…").width <= maxWidth) low = mid;
      else high = mid - 1;
    }
    return value.slice(0, Math.max(1, low)).trim() + "…";
  }

  function drawLabel(ctx, text, cx, cy, maxWidth, startSize, minSize, family, weight, color) {
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.direction = IS_RTL ? "rtl" : "ltr";
    ctx.fillStyle = color;
    fitFont(ctx, text, maxWidth, startSize, minSize, family, weight);
    ctx.fillText(ellipsize(ctx, text, maxWidth), cx, cy);
  }

  function lambert(color, extra) {
    var opts = { color: color instanceof THREE.Color ? color : new THREE.Color(color) };
    if (extra) Object.keys(extra).forEach(function (k) { opts[k] = extra[k]; });
    return trackMat(new THREE.MeshLambertMaterial(opts));
  }
  function basic(opts) {
    return trackMat(new THREE.MeshBasicMaterial(opts));
  }

  function buildResources() {
    var ink = new THREE.Color(COLORS.ink);
    var boxGeo = trackGeo(new THREE.BoxGeometry(1, 1, 1));
    var unitPlane = trackGeo(new THREE.PlaneGeometry(1, 1));
    var sphereGeo = trackGeo(new THREE.SphereGeometry(0.5, 12, 8));
    var sphereEdges = trackGeo(new THREE.EdgesGeometry(sphereGeo, 35));
    var circleGeo = trackGeo(new THREE.CircleGeometry(1, 20));

    var r = {
      inkLine: trackMat(new THREE.LineBasicMaterial({ color: ink })),
      boxGeo: boxGeo,
      boxEdges: trackGeo(new THREE.EdgesGeometry(boxGeo)),
      unitPlane: unitPlane,
      sphereGeo: sphereGeo,
      sphereEdges: sphereEdges,
      circleGeo: circleGeo,
      inkMat: lambert(ink),
      primaryMat: lambert(tint(COLORS.primary, COLORS.paper, 0.05)),
      wallFrontMat: lambert(tint(COLORS.surface, COLORS.paper, 0.45)),
      wallSideMat: lambert(tint(COLORS.surface, COLORS.line, 0.7)),
      frameMat: lambert(tint(COLORS.primary, COLORS.ink, 0.3)),
      trimMat: lambert(tint(COLORS.primary, COLORS.ink, 0.42)),
      woodMat: lambert(tint(COLORS.paper, COLORS.primary, 0.3)),
      woodDarkMat: lambert(tint(tint(COLORS.paper, COLORS.primary, 0.3), COLORS.ink, 0.3)),
      deskTopMat: lambert(tint(COLORS.paper, COLORS.primary, 0.2)),
      chairMat: lambert(tint(COLORS.surface, COLORS.primary, 0.5)),
      floorDarkMat: lambert(tint(COLORS.paper, COLORS.ink, 0.38)),
      metalMat: lambert(tint(COLORS.primary, COLORS.paper, 0.55)),
      paperPlainMat: lambert(COLORS.paper),
      appleMat: lambert(tint(COLORS.primary, COLORS.high, 0.25)),
      potMat: lambert(tint(COLORS.primary, COLORS.paper, 0.12)),
      soilMat: lambert(tint(COLORS.ink, COLORS.primary, 0.2)),
      stemMat: lambert(tint(COLORS.low, COLORS.ink, 0.25)),
      leafMat: lambert(tint(COLORS.low, COLORS.surface, 0.18)),
      leafLightMat: lambert(tint(COLORS.low, COLORS.surface, 0.42)),
      skinMat: lambert("#E7B38C"),
      hairMat: lambert(tint(COLORS.ink, COLORS.primary, 0.28)),
      teacherTopMat: lambert(tint(COLORS.primary, COLORS.paper, 0.08)),
      chalkWhiteMat: lambert(COLORS.paper),
      chalkPinkMat: lambert(tint(COLORS.primary, COLORS.paper, 0.35)),
      shadowMat: basic({ color: ink, transparent: true, opacity: 0.12, depthWrite: false })
    };
    var bookColors = [
      tint(COLORS.primary, COLORS.paper, 0.1),
      tint(COLORS.low, COLORS.surface, 0.15),
      tint(COLORS.mixed, COLORS.surface, 0.15),
      tint(COLORS.high, COLORS.surface, 0.2),
      tint(COLORS.surface, COLORS.line, 0.6),
      tint(COLORS.primary, COLORS.ink, 0.25)
    ];
    r.bookMats = bookColors.map(function (color) { return lambert(color); });

    var plankTex = makeCanvasTexture(512, 512, function (ctx, w, h) {
      ctx.fillStyle = hex(tint(COLORS.paper, COLORS.primary, 0.2));
      ctx.fillRect(0, 0, w, h);
      var rows = 4;
      var rowH = h / rows;
      for (var row = 0; row < rows; row++) {
        var shade = row % 2 === 0
          ? tint(COLORS.paper, COLORS.primary, 0.16)
          : tint(COLORS.paper, COLORS.primary, 0.24);
        ctx.fillStyle = hex(shade);
        ctx.fillRect(0, row * rowH, w, rowH - 2);
        ctx.strokeStyle = "rgba(51,47,42,0.10)";
        ctx.lineWidth = 2;
        for (var grain = 1; grain < 4; grain++) {
          var gy = row * rowH + grain * rowH / 4;
          ctx.beginPath();
          ctx.moveTo(0, gy);
          ctx.lineTo(w, gy);
          ctx.stroke();
        }
        ctx.strokeStyle = "rgba(51,47,42,0.35)";
        ctx.lineWidth = 3;
        ctx.strokeRect(1, row * rowH, w - 2, rowH - 2);
        for (var joint = 0; joint < 2; joint++) {
          var gx = (row * 137 + joint * 233 + 70) % w;
          ctx.beginPath();
          ctx.moveTo(gx, row * rowH);
          ctx.lineTo(gx, (row + 1) * rowH);
          ctx.stroke();
        }
      }
    });
    if (plankTex) {
      plankTex.wrapS = plankTex.wrapT = THREE.RepeatWrapping;
      plankTex.repeat.set(Math.max(1, Math.round(layout.W / 4.2)), Math.max(1, Math.round(layout.D / 4.2)));
    }
    r.floorMat = plankTex ? trackMat(new THREE.MeshLambertMaterial({ map: plankTex })) : lambert(tint(COLORS.paper, COLORS.primary, 0.2));

    r.paperGeo = unitPlane;
    r.paperMats = {};
    ["low", "mixed", "high", "missing"].forEach(function (band) {
      var edgeColor = band === "low" ? COLORS.low : band === "mixed" ? COLORS.mixed : band === "high" ? COLORS.high : hex(tint(COLORS.paper, COLORS.muted, 0.4));
      var paperTex = makeCanvasTexture(128, 96, function (ctx, w, h) {
        var body = band === "missing" ? hex(tint(COLORS.paper, COLORS.surface, 0.5)) : COLORS.paper;
        ctx.fillStyle = body;
        ctx.fillRect(0, 0, w, h);
        ctx.strokeStyle = "rgba(51,47,42,0.12)";
        ctx.lineWidth = 2;
        [30, 46, 62].forEach(function (ly) {
          ctx.beginPath();
          ctx.moveTo(14, ly);
          ctx.lineTo(w - 14, ly);
          ctx.stroke();
        });
        ctx.fillStyle = edgeColor;
        ctx.fillRect(0, h - 18, w, 18);
        if (band === "missing") {
          ctx.strokeStyle = "rgba(51,47,42,0.28)";
          ctx.setLineDash([8, 6]);
          ctx.lineWidth = 3;
          ctx.strokeRect(1.5, 1.5, w - 3, h - 3);
        } else {
          ctx.strokeStyle = "rgba(51,47,42,0.22)";
          ctx.lineWidth = 2;
          ctx.strokeRect(1, 1, w - 2, h - 2);
        }
      });
      var opts = { map: paperTex, side: THREE.DoubleSide };
      if (band === "missing") {
        opts.transparent = true;
        opts.opacity = 0.62;
      }
      r.paperMats[band] = trackMat(new THREE.MeshBasicMaterial(opts));
    });
    res = r;
  }

  function addBox(parent, w, h, d, x, y, z, mat, outline, edgesMat) {
    var mesh = new THREE.Mesh(res.boxGeo, mat);
    mesh.scale.set(w, h, d);
    mesh.position.set(x, y, z);
    parent.add(mesh);
    if (outline) {
      var edges = new THREE.LineSegments(res.boxEdges, edgesMat || res.inkLine);
      edges.scale.set(w, h, d);
      edges.position.set(x, y, z);
      parent.add(edges);
    }
    return mesh;
  }

  function addPlane(parent, w, h, x, y, z, mat) {
    var mesh = new THREE.Mesh(res.unitPlane, mat);
    mesh.scale.set(w, h, 1);
    mesh.position.set(x, y, z);
    parent.add(mesh);
    return mesh;
  }

  function addSphere(parent, radius, x, y, z, mat, outline) {
    var mesh = new THREE.Mesh(res.sphereGeo, mat);
    mesh.scale.set(radius * 2, radius * 2, radius * 2);
    mesh.position.set(x, y, z);
    parent.add(mesh);
    if (outline) {
      var edges = new THREE.LineSegments(res.sphereEdges, res.inkLine);
      edges.scale.copy(mesh.scale);
      edges.position.copy(mesh.position);
      parent.add(edges);
    }
    return mesh;
  }

  function addCyl(parent, radiusTop, radiusBottom, height, x, y, z, mat, outline) {
    var geo = trackGeo(new THREE.CylinderGeometry(radiusTop, radiusBottom, height, 14));
    var mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(x, y, z);
    parent.add(mesh);
    if (outline) {
      var edgeGeo = trackGeo(new THREE.EdgesGeometry(geo, 30));
      var edges = new THREE.LineSegments(edgeGeo, res.inkLine);
      edges.position.set(x, y, z);
      parent.add(edges);
    }
    return mesh;
  }

  function registerTarget(root, target) {
    root.traverse(function (child) {
      if (child.isMesh && !child.userData.noPick) {
        child.userData.roomTarget = target;
        basePickables.push(child);
      }
    });
  }

  function buildLights() {
    scene.add(new THREE.HemisphereLight(0xfff6e4, 0x5e5144, 1.35));
    var sun = new THREE.DirectionalLight(0xfff0d8, 1.25);
    sun.position.set(9, 14, 11);
    scene.add(sun);
    var fill = new THREE.DirectionalLight(0xffe6cc, 0.35);
    fill.position.set(-8, 6, 4);
    scene.add(fill);
  }

  function buildRoomShell() {
    var W = layout.W;
    var D = layout.D;
    var H = layout.wallH;
    addBox(scene, W + 0.3, 0.18, D + 0.3, 0, -0.10, 0, res.floorDarkMat, true);
    var floor = new THREE.Mesh(trackGeo(new THREE.PlaneGeometry(W, D)), res.floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = 0.002;
    scene.add(floor);
    addBox(scene, W, H, 0.22, 0, H / 2, -D / 2 - 0.11, res.wallFrontMat, true);
    addBox(scene, 0.22, H, D, -W / 2 - 0.11, H / 2, 0, res.wallSideMat, true);
    addBox(scene, W, 0.26, 0.08, 0, 0.13, -D / 2 + 0.04, res.trimMat);
    addBox(scene, 0.08, 0.26, D, -W / 2 + 0.04, 0.13, 0, res.trimMat);
  }

  function buildBlackboard() {
    var group = new THREE.Group();
    group.position.set(0, 3.72, -layout.D / 2 + 0.06);
    scene.add(group);
    addBox(group, 6.3, 2.32, 0.12, 0, 0, 0.02, res.frameMat, true);
    var boardTex = makeCanvasTexture(1024, 360, function (ctx, w, h) {
      ctx.fillStyle = "#2F3B34";
      ctx.fillRect(0, 0, w, h);
      for (var i = 0; i < 160; i++) {
        ctx.fillStyle = "rgba(255,248,232," + (0.03 + (i % 4) * 0.012) + ")";
        ctx.fillRect((i * 197) % w, (i * 113) % h, 2 + (i % 3), 1 + (i % 2));
      }
      ctx.strokeStyle = "rgba(255,248,232,0.55)";
      ctx.lineWidth = 6;
      ctx.strokeRect(22, 22, w - 44, h - 44);
      drawLabel(ctx, classroomName, w / 2, h * 0.47, w - 140, 120, 44, COLORS.fontDisplay, "700", "#FFF8E8");
      ctx.strokeStyle = "rgba(216,107,78,0.95)";
      ctx.lineWidth = 10;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(w / 2 - 210, h * 0.73);
      ctx.quadraticCurveTo(w / 2, h * 0.79, w / 2 + 230, h * 0.70);
      ctx.stroke();
    });
    var boardMat = trackMat(new THREE.MeshBasicMaterial({ map: boardTex, color: boardTex ? 0xffffff : 0x2F3B34 }));
    addPlane(group, 6.04, 2.06, 0, 0, 0.09, boardMat);
    addBox(group, 6.34, 0.12, 0.24, 0, -1.22, 0.18, res.frameMat, true);
    addBox(group, 0.32, 0.07, 0.08, -1.2, -1.12, 0.2, res.chalkWhiteMat);
    addBox(group, 0.26, 0.07, 0.08, -0.65, -1.12, 0.2, res.chalkPinkMat);
    var target = { type: "blackboard", focus: new THREE.Vector3(0, 3.55, -layout.D / 2 + 0.25), distance: 8.6 };
    registerTarget(group, target);
  }

  function setClockHands(date) {
    if (!res || !res.clock) return;
    var seconds = date.getSeconds() + date.getMilliseconds() / 1000;
    var minutes = date.getMinutes() + seconds / 60;
    var hours = (date.getHours() % 12) + minutes / 60;
    res.clock.hour.rotation.z = -(hours / 12) * Math.PI * 2;
    res.clock.minute.rotation.z = -(minutes / 60) * Math.PI * 2;
    res.clock.second.rotation.z = -(seconds / 60) * Math.PI * 2;
  }

  function buildClock() {
    var group = new THREE.Group();
    group.position.set(0, 6.08, -layout.D / 2 + 0.05);
    scene.add(group);
    var faceTex = makeCanvasTexture(256, 256, function (ctx, w, h) {
      var cx = w / 2;
      var cy = h / 2;
      var radius = w / 2 - 10;
      ctx.fillStyle = COLORS.paper;
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = COLORS.ink;
      ctx.lineWidth = 8;
      ctx.stroke();
      for (var i = 0; i < 12; i++) {
        var angle = i * Math.PI / 6;
        var inner = i % 3 === 0 ? radius - 30 : radius - 18;
        ctx.strokeStyle = COLORS.ink;
        ctx.lineWidth = i % 3 === 0 ? 5 : 3;
        ctx.beginPath();
        ctx.moveTo(cx + Math.sin(angle) * inner, cy - Math.cos(angle) * inner);
        ctx.lineTo(cx + Math.sin(angle) * (radius - 6), cy - Math.cos(angle) * (radius - 6));
        ctx.stroke();
      }
      ctx.fillStyle = COLORS.ink;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = "700 34px " + COLORS.fontAccent;
      ctx.fillText("12", cx, cy - radius * 0.68);
      ctx.fillText("3", cx + radius * 0.68, cy);
      ctx.fillText("6", cx, cy + radius * 0.68);
      ctx.fillText("9", cx - radius * 0.68, cy);
    });
    addPlane(group, 1.38, 1.38, 0, 0, 0.03, trackMat(new THREE.MeshBasicMaterial({ map: faceTex, transparent: true })));
    var rimGeo = trackGeo(new THREE.TorusGeometry(0.68, 0.055, 10, 36));
    var rim = new THREE.Mesh(rimGeo, res.frameMat);
    rim.position.z = 0.06;
    group.add(rim);
    function hand(length, width, z, mat) {
      var pivot = new THREE.Group();
      pivot.position.set(0, 0, z);
      group.add(pivot);
      var mesh = new THREE.Mesh(res.boxGeo, mat);
      mesh.scale.set(width, length, 0.035);
      mesh.position.set(0, length / 2 - 0.05, 0);
      pivot.add(mesh);
      return pivot;
    }
    res.clock = {
      hour: hand(0.36, 0.075, 0.08, res.inkMat),
      minute: hand(0.53, 0.05, 0.10, res.inkMat),
      second: hand(0.59, 0.025, 0.12, res.primaryMat)
    };
    addSphere(group, 0.06, 0, 0, 0.14, res.inkMat, false);
    setClockHands(new Date(2026, 0, 1, 10, 10, 10));
    var target = { type: "clock", focus: new THREE.Vector3(0, 6.0, -layout.D / 2 + 0.25), distance: 7.2 };
    registerTarget(group, target);
  }

  function buildWindow() {
    var windowX = Math.min(layout.W / 2 - 1.9, 5.2);
    var group = new THREE.Group();
    group.position.set(windowX, 3.72, -layout.D / 2 + 0.05);
    scene.add(group);
    addBox(group, 2.78, 3.38, 0.16, 0, 0, 0, res.frameMat, true);
    var skyTex = makeCanvasTexture(384, 448, function (ctx, w, h) {
      var gradient = ctx.createLinearGradient(0, 0, 0, h);
      gradient.addColorStop(0, hex(tint(COLORS.surface, new THREE.Color("#9CC7D8"), 0.58)));
      gradient.addColorStop(0.62, hex(tint(COLORS.paper, new THREE.Color("#D6E8E4"), 0.5)));
      gradient.addColorStop(1, hex(tint(COLORS.paper, COLORS.primary, 0.12)));
      ctx.fillStyle = gradient;
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = hex(tint(COLORS.primary, COLORS.paper, 0.35));
      ctx.beginPath();
      ctx.arc(w * 0.72, h * 0.24, 36, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "rgba(255,252,244,0.9)";
      [[0.26, 0.26, 28], [0.38, 0.24, 36], [0.5, 0.28, 25], [0.34, 0.32, 30]].forEach(function (c) {
        ctx.beginPath();
        ctx.arc(w * c[0], h * c[1], c[2], 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.fillStyle = hex(tint(COLORS.low, COLORS.surface, 0.25));
      ctx.beginPath();
      ctx.moveTo(0, h);
      ctx.lineTo(0, h * 0.8);
      ctx.quadraticCurveTo(w * 0.28, h * 0.67, w * 0.56, h * 0.82);
      ctx.quadraticCurveTo(w * 0.8, h * 0.74, w, h * 0.83);
      ctx.lineTo(w, h);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = hex(tint(COLORS.low, COLORS.ink, 0.12));
      ctx.beginPath();
      ctx.moveTo(0, h);
      ctx.lineTo(0, h * 0.9);
      ctx.quadraticCurveTo(w * 0.38, h * 0.8, w * 0.72, h * 0.9);
      ctx.quadraticCurveTo(w * 0.9, h * 0.86, w, h * 0.9);
      ctx.lineTo(w, h);
      ctx.closePath();
      ctx.fill();
    });
    addPlane(group, 2.36, 2.94, 0, 0, 0.09, trackMat(new THREE.MeshBasicMaterial({ map: skyTex })));
    addBox(group, 0.1, 2.96, 0.12, 0, 0, 0.12, res.frameMat);
    addBox(group, 2.38, 0.1, 0.12, 0, 0.22, 0.12, res.frameMat);
    addBox(group, 2.98, 0.14, 0.44, 0, -1.74, 0.13, res.frameMat, true);
    var target = { type: "window", focus: new THREE.Vector3(windowX, 3.6, -layout.D / 2 + 0.25), distance: 7.4 };
    registerTarget(group, target);
  }

  function buildDoor() {
    var doorX = -layout.W / 2 + 1.62;
    var group = new THREE.Group();
    group.position.set(doorX, 1.76, -layout.D / 2 + 0.05);
    scene.add(group);
    addBox(group, 1.92, 3.54, 0.16, 0, 0, 0, res.frameMat, true);
    var doorMat = lambert(tint(COLORS.primary, COLORS.paper, 0.18));
    var panelMat = lambert(tint(COLORS.primary, COLORS.paper, 0.3));
    addBox(group, 1.52, 3.1, 0.1, 0, -0.08, 0.09, doorMat, true);
    addBox(group, 0.96, 0.94, 0.05, 0, 0.55, 0.16, panelMat, true);
    addBox(group, 0.96, 0.94, 0.05, 0, -0.52, 0.16, panelMat, true);
    addSphere(group, 0.085, 0.52, -0.08, 0.21, res.metalMat, false);
    var target = { type: "door", focus: new THREE.Vector3(doorX, 1.85, -layout.D / 2 + 0.3), distance: 4.2 };
    registerTarget(group, target);
  }

  function buildBookshelf() {
    var shelfX = -layout.W / 2 + 0.54;
    var shelfZ = -layout.D / 2 + 4.9;
    var group = new THREE.Group();
    group.position.set(shelfX, 0, shelfZ);
    scene.add(group);
    addBox(group, 0.06, 3.0, 2.4, -0.22, 1.5, 0, res.woodDarkMat, true);
    addBox(group, 0.5, 3.0, 0.08, 0, 1.5, -1.16, res.woodMat, true);
    addBox(group, 0.5, 3.0, 0.08, 0, 1.5, 1.16, res.woodMat, true);
    [0.1, 1.04, 1.98, 2.9].forEach(function (y) {
      addBox(group, 0.5, 0.08, 2.3, 0, y, 0, res.woodMat, true);
    });
    var bases = [0.14, 1.08, 2.02];
    for (var level = 0; level < 3; level++) {
      var zPos = -0.98;
      var b = 0;
      while (zPos < 0.82 && b < 9) {
        var thick = 0.13 + ((level * 7 + b * 5) % 5) * 0.024;
        var height = 0.56 + ((level * 3 + b * 11) % 4) * 0.075;
        var mat = res.bookMats[(level * 5 + b * 2) % res.bookMats.length];
        addBox(group, 0.3, height, thick, 0.03, bases[level] + height / 2, zPos + thick / 2, mat);
        zPos += thick + 0.025;
        b++;
      }
    }
    var target = { type: "bookshelf", focus: new THREE.Vector3(shelfX, 1.55, shelfZ), distance: 5.2 };
    registerTarget(group, target);
  }

  function buildPlant() {
    var plantX = layout.W / 2 - 1.15;
    var plantZ = -layout.D / 2 + 1.35;
    var group = new THREE.Group();
    group.position.set(plantX, 0, plantZ);
    scene.add(group);
    addCyl(group, 0.3, 0.4, 0.56, 0, 0.28, 0, res.potMat, true);
    addCyl(group, 0.42, 0.42, 0.1, 0, 0.57, 0, res.potMat, true);
    addCyl(group, 0.31, 0.31, 0.035, 0, 0.63, 0, res.soilMat);
    addCyl(group, 0.04, 0.055, 0.95, 0, 1.08, 0, res.stemMat);
    var leaves = [
      [0.0, 1.38, 0.0, 0.0, 0.18],
      [0.28, 1.42, 0.08, 0.7, -0.15],
      [-0.28, 1.44, -0.06, -0.7, 0.15],
      [0.16, 1.66, -0.16, 1.5, -0.28],
      [-0.2, 1.7, 0.12, -1.4, 0.24],
      [0.02, 1.86, 0.02, 0.2, 0.05],
      [0.3, 1.58, 0.2, 2.2, -0.2]
    ];
    leaves.forEach(function (leaf, i) {
      var mesh = new THREE.Mesh(res.sphereGeo, i % 2 ? res.leafLightMat : res.leafMat);
      mesh.scale.set(0.46, 0.13, 0.28);
      mesh.position.set(leaf[0], leaf[1], leaf[2]);
      mesh.rotation.y = leaf[3];
      mesh.rotation.z = leaf[4];
      group.add(mesh);
    });
    var target = { type: "plant", focus: new THREE.Vector3(plantX, 1.25, plantZ), distance: 4.3 };
    registerTarget(group, target);
  }

  function buildTeacher() {
    var group = new THREE.Group();
    group.position.set(0, 0, -layout.D / 2 + 2.15);
    scene.add(group);
    addBox(group, 2.15, 0.12, 0.92, 0, 0.96, 0, res.deskTopMat, true);
    addBox(group, 0.12, 0.92, 0.82, -0.92, 0.46, 0, res.woodMat, true);
    addBox(group, 0.12, 0.92, 0.82, 0.92, 0.46, 0, res.woodMat, true);
    addBox(group, 1.75, 0.34, 0.08, 0, 0.74, 0.45, res.woodMat, true);
    addSphere(group, 0.055, 0, 0.74, 0.51, res.metalMat, false);
    addBox(group, 0.46, 0.024, 0.32, -0.52, 1.035, 0.08, res.paperPlainMat, true);
    addBox(group, 0.4, 0.02, 0.28, -0.48, 1.058, 0.04, res.paperPlainMat);
    addCyl(group, 0.1, 0.09, 0.18, 0.64, 1.11, 0.14, res.primaryMat, true);
    addSphere(group, 0.11, 0.24, 1.075, 0.15, res.appleMat, true);
    var figure = new THREE.Group();
    figure.position.set(0.05, 0, -0.86);
    group.add(figure);
    addCyl(figure, 0.26, 0.34, 0.92, 0, 1.02, 0, res.teacherTopMat, true);
    var head = new THREE.Group();
    head.position.set(0, 1.74, 0.02);
    figure.add(head);
    addSphere(head, 0.27, 0, 0, 0, res.skinMat, true);
    var hair = addSphere(head, 0.27, 0, 0.1, -0.05, res.hairMat, false);
    hair.scale.set(0.59, 0.36, 0.59);
    addSphere(head, 0.12, 0, 0.26, -0.12, res.hairMat, false);
    addSphere(head, 0.035, -0.095, 0.035, 0.245, res.inkMat, false);
    addSphere(head, 0.035, 0.095, 0.035, 0.245, res.inkMat, false);
    var wave = new THREE.Group();
    wave.position.set(0.27, 1.36, 0.02);
    figure.add(wave);
    addCyl(wave, 0.075, 0.085, 0.62, 0, 0.31, 0, res.teacherTopMat);
    addSphere(wave, 0.09, 0, 0.64, 0, res.skinMat, false);
    wave.rotation.z = 0.72;
    var arm = new THREE.Group();
    arm.position.set(-0.27, 1.36, 0.02);
    figure.add(arm);
    addCyl(arm, 0.075, 0.085, 0.56, 0, -0.28, 0, res.teacherTopMat);
    addSphere(arm, 0.085, 0, -0.58, 0, res.skinMat, false);
    arm.rotation.z = -0.22;
    var target = {
      type: "teacher",
      focus: new THREE.Vector3(0.05, 1.45, -layout.D / 2 + 1.65),
      distance: 6.0,
      wave: wave,
      figure: figure
    };
    res.teacher = target;
    registerTarget(group, target);
  }

  function buildStudents() {
    students.forEach(function (student, index) {
      var seat = seatFor(student, index);
      var root = new THREE.Group();
      root.position.set(seat.x, 0, seat.z);
      scene.add(root);
      var shadow = new THREE.Mesh(res.circleGeo, res.shadowMat);
      shadow.rotation.x = -Math.PI / 2;
      shadow.scale.set(0.82, 1.05, 1);
      shadow.position.set(0, 0.012, 0.1);
      shadow.userData.noPick = true;
      root.add(shadow);
      addBox(root, 1.05, 0.075, 0.6, 0, 0.78, -0.15, res.deskTopMat, true);
      addBox(root, 0.07, 0.72, 0.52, -0.44, 0.36, -0.15, res.woodDarkMat);
      addBox(root, 0.07, 0.72, 0.52, 0.44, 0.36, -0.15, res.woodDarkMat);
      addBox(root, 0.86, 0.06, 0.06, 0, 0.26, -0.15, res.woodDarkMat);
      addBox(root, 0.52, 0.07, 0.5, 0, 0.46, 0.42, res.chairMat, true);
      addBox(root, 0.52, 0.44, 0.07, 0, 0.85, 0.67, res.chairMat, true);
      addBox(root, 0.06, 0.44, 0.42, -0.22, 0.22, 0.42, res.woodDarkMat);
      addBox(root, 0.06, 0.44, 0.42, 0.22, 0.22, 0.42, res.woodDarkMat);
      var nameW = LOW_POWER ? 256 : 384;
      var nameH = LOW_POWER ? 64 : 96;
      var nameTex = makeCanvasTexture(nameW, nameH, function (ctx, w, h) {
        ctx.clearRect(0, 0, w, h);
        ctx.save();
        ctx.scale(w / 384, h / 96);
        var radius = 18;
        var x = 6;
        var y = 8;
        var ww = 384 - 12;
        var hh = 96 - 16;
        ctx.beginPath();
        ctx.moveTo(x + radius, y);
        ctx.lineTo(x + ww - radius, y);
        ctx.quadraticCurveTo(x + ww, y, x + ww, y + radius);
        ctx.lineTo(x + ww, y + hh - radius);
        ctx.quadraticCurveTo(x + ww, y + hh, x + ww - radius, y + hh);
        ctx.lineTo(x + radius, y + hh);
        ctx.quadraticCurveTo(x, y + hh, x, y + hh - radius);
        ctx.lineTo(x, y + radius);
        ctx.quadraticCurveTo(x, y, x + radius, y);
        ctx.closePath();
        ctx.fillStyle = COLORS.paper;
        ctx.fill();
        ctx.lineWidth = 6;
        ctx.strokeStyle = COLORS.ink;
        ctx.stroke();
        drawLabel(ctx, student.name || "", 192, 48 + 1, 384 - 40, 56, 24, COLORS.fontAccent, "700", COLORS.ink);
        ctx.restore();
      });
      var nameMat = trackMat(new THREE.SpriteMaterial({ map: nameTex, transparent: true, depthWrite: false }));
      var nameTag = new THREE.Sprite(nameMat);
      nameTag.position.set(0, 1.26, -0.02);
      nameTag.scale.set(1.3, 0.325, 1);
      nameTag.visible = !hideNames;
      root.add(nameTag);
      var sheets = new THREE.Group();
      sheets.position.set(0, 0.826, -0.15);
      root.add(sheets);
      var cellByAssignment = {};
      (student.cells || []).forEach(function (cell) {
        if (cell && cell.assignment_id !== undefined && cell.assignment_id !== null) {
          cellByAssignment[String(cell.assignment_id)] = cell;
        }
      });
      var target = {
        type: "student",
        student: student,
        index: index,
        cellByAssignment: cellByAssignment
      };
      var rec = {
        student: student,
        index: index,
        root: root,
        sheets: sheets,
        nameTag: nameTag,
        x: seat.x,
        z: seat.z,
        dropClock: 0,
        dropDelay: Math.min(index * 0.035, 1.15),
        lift: 0,
        target: target
      };
      target.record = rec;
      registerTarget(root, target);
      deskRecords.push(rec);
      studentTargets.push(target);
    });
  }

  function refreshSheets() {
    if (!res || !res.paperGeo) return;
    visibleCount = clamp(visibleCount, 0, totalAssignments);
    visibleAssignments = assignmentsAll.slice(0, visibleCount);
    visibleIdSet = {};
    visibleAssignments.forEach(function (assignment) {
      visibleIdSet[String(assignment.id)] = true;
    });
    sheetPickables = [];
    deskRecords.forEach(function (rec) {
      while (rec.sheets.children.length) rec.sheets.remove(rec.sheets.children[0]);
    });
    deskRecords.forEach(function (rec) {
      var cells = [];
      visibleAssignments.forEach(function (assignment) {
        var cell = rec.target.cellByAssignment[String(assignment.id)];
        if (cell) cells.push(cell);
      });
      // Layout cap: only the 12 newest visible sheets fit on a desk.
      var shown = cells.slice(-12);
      if (!shown.length) return;
      var n = shown.length;
      var cols;
      var rows;
      if (n === 1) { cols = 1; rows = 1; }
      else if (n <= 4) { cols = 2; rows = Math.ceil(n / 2); }
      else if (n <= 6) { cols = 3; rows = 2; }
      else { cols = 4; rows = Math.ceil(n / 4); }
      var areaW = 0.94;
      var areaD = 0.52;
      var sheetW = n === 1 ? 0.42 : Math.min(0.34, (areaW / cols) * 0.86);
      var sheetD = n === 1 ? 0.31 : Math.min(0.26, (areaD / rows) * 0.92);
      shown.forEach(function (cell, i) {
        var row = Math.floor(i / cols);
        var colInRow = i % cols;
        var rowCount = Math.min(cols, n - row * cols);
        var x = (colInRow - (rowCount - 1) / 2) * (areaW / cols);
        var z = (row - (rows - 1) / 2) * (areaD / rows);
        var band = Object.prototype.hasOwnProperty.call(res.paperMats, cell.band) ? cell.band : "missing";
        var mesh = new THREE.Mesh(res.paperGeo, res.paperMats[band]);
        mesh.scale.set(sheetW, sheetD, 1);
        mesh.rotation.x = -Math.PI / 2;
        mesh.position.set(x, 0.002 + i * 0.0003, z);
        mesh.userData.roomTarget = rec.target;
        mesh.userData.isSheet = true;
        rec.sheets.add(mesh);
        sheetPickables.push(mesh);
      });
    });
    pickables = basePickables.concat(sheetPickables);
    dirty = true;
  }

  // ---------- card data and safe DOM helpers ----------
  var BAND_ORDER = ["low", "mixed", "high", "missing"];
  // Presentation shapes for the four report bands; band comes from the server cell.
  var BAND_SYMBOLS = { low: "\u25cf", mixed: "\u25c6", high: "\u25b2", missing: "\u25cb" };
  var TARGET_FIT = {
    student: { width: 2.15, min: 5.2 },
    teacher: { width: 2.4, min: 6.0 },
    blackboard: { width: 6.7, min: 8.4 },
    clock: { width: 1.8, min: 6.6 },
    window: { width: 3.1, min: 7.0 },
    door: { width: 2.3, min: 4.2 },
    bookshelf: { width: 2.7, min: 5.2 },
    plant: { width: 1.7, min: 4.3 }
  };
  var currentTarget = null;
  var activeStudent = -1;
  var hoverTarget = null;
  var visibleIdSet = {};
  var cellLookups = {};

  (students || []).forEach(function (student) {
    var lookup = {};
    (student.cells || []).forEach(function (cell) {
      if (cell && cell.assignment_id !== undefined && cell.assignment_id !== null) {
        lookup[String(cell.assignment_id)] = cell;
      }
    });
    cellLookups[String(student.id)] = lookup;
  });

  function clearNode(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function make(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function finiteNumber(value) {
    if (value === null || value === undefined || value === "") return null;
    if (typeof value === "boolean") return null;
    var number = Number(value);
    return isFinite(number) ? number : null;
  }

  function formatScore(value) {
    var number = finiteNumber(value);
    if (number === null) return null;
    return String(Math.round(number * 10) / 10);
  }

  function parseDateValue(value, dateOnly) {
    if (!value) return null;
    var text = String(value);
    if (dateOnly) {
      var match = /^(\d{4})-(\d{2})-(\d{2})/.exec(text);
      if (match) {
        var local = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
        return isNaN(local.getTime()) ? null : local;
      }
    }
    var parsed = new Date(text);
    return isNaN(parsed.getTime()) ? null : parsed;
  }

  function formatDate(value) {
    if (!value) return "";
    var date = parseDateValue(value, true) || parseDateValue(value, false);
    if (!date) return String(value);
    try {
      return new Intl.DateTimeFormat(LOCALE, { year: "numeric", month: "short", day: "numeric" }).format(date);
    } catch (error) {
      return date.toISOString().slice(0, 10);
    }
  }

  function formatDateTime(value) {
    var date = parseDateValue(value, false);
    if (!date) return STR.unknown;
    try {
      return new Intl.DateTimeFormat(LOCALE, {
        year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"
      }).format(date);
    } catch (error) {
      return date.toLocaleString();
    }
  }

  function normalizeBand(band) {
    return Object.prototype.hasOwnProperty.call(BAND_SYMBOLS, band) ? band : "missing";
  }

  function bandLabel(band) {
    return STR["band_" + normalizeBand(band)] || STR.band_missing;
  }

  function bandSymbol(band) {
    return BAND_SYMBOLS[normalizeBand(band)];
  }

  function cellsForStudent(student) {
    var lookup = cellLookups[String(student.id)] || {};
    var cells = [];
    visibleAssignments.forEach(function (assignment) {
      var cell = lookup[String(assignment.id)];
      if (cell) cells.push(cell);
    });
    return cells;
  }

  function visibleAverage(cells, fallback) {
    if (visibleCount >= totalAssignments) {
      var given = finiteNumber(fallback);
      if (given !== null) return given;
    }
    var sum = 0;
    var count = 0;
    cells.forEach(function (cell) {
      var score = finiteNumber(cell.score);
      if (score !== null) { sum += score; count += 1; }
    });
    return count ? Math.round((sum / count) * 10) / 10 : null;
  }

  function classStudentCount() {
    var given = finiteNumber(summary.students);
    if (given !== null) return given;
    given = finiteNumber(headerContext.student_count);
    if (given !== null) return given;
    return students.length;
  }

  function visibleStats() {
    var counts = { low: 0, mixed: 0, high: 0, missing: 0 };
    var analyzed = 0;
    var missing = 0;
    var attention = 0;
    var changed = 0;
    var disagree = 0;
    var sum = 0;
    students.forEach(function (student) {
      cellsForStudent(student).forEach(function (cell) {
        if (cell.status !== "excluded") counts[normalizeBand(cell.band)] += 1;
        var score = finiteNumber(cell.score);
        if (score !== null) { analyzed += 1; sum += score; }
        if (cell.missing) missing += 1;
        if (cell.needs_attention) attention += 1;
        if (cell.changed) changed += 1;
        if (cell.disagree) disagree += 1;
      });
    });
    return {
      distribution: counts,
      analyzed: analyzed,
      missing: missing,
      average: analyzed ? Math.round((sum / analyzed) * 10) / 10 : null,
      needs_attention: attention,
      changed: changed,
      disagree: disagree
    };
  }

  function gridHref() {
    return GRID_URL || ("/reports/class/" + encodeURIComponent(String(CLASS_ID)));
  }

  function studentHref(studentId) {
    return gridHref() + "?open=student-" + encodeURIComponent(String(studentId));
  }

  function addStats(body, items) {
    var list = make("dl", "room-stats");
    items.forEach(function (item) {
      var wrap = make("div", "room-stat");
      wrap.appendChild(make("dt", "", item[0]));
      wrap.appendChild(make("dd", "", item[1]));
      list.appendChild(wrap);
    });
    body.appendChild(list);
  }

  function averageText(value) {
    var text = formatScore(value);
    return text === null ? STR.no_score : text;
  }

  function addDistribution(body, counts) {
    var list = make("ul", "room-band-list");
    BAND_ORDER.forEach(function (band) {
      var row = make("li", "room-band-row");
      var name = make("span", "room-band-name");
      var dot = make("span", "room-band-dot room-band-dot--" + band);
      dot.setAttribute("aria-hidden", "true");
      name.appendChild(dot);
      name.appendChild(make("span", "", bandLabel(band)));
      row.appendChild(name);
      row.appendChild(make("span", "room-band-count", String(counts[band] || 0)));
      list.appendChild(row);
    });
    body.appendChild(list);
  }

  function addCardLink(body, label, href) {
    var link = make("a", "button button--secondary button--small room-card-link", label);
    link.setAttribute("href", href);
    body.appendChild(link);
  }

  function renderStudentBody(body, target) {
    var student = target.student || {};
    var cells = cellsForStudent(student);
    var average = visibleAverage(cells, student.average);
    var missing = 0;
    var disagree = 0;
    cells.forEach(function (cell) {
      if (cell.missing) missing += 1;
      if (cell.disagree) disagree += 1;
    });
    addStats(body, [
      [STR.student_average, averageText(average)],
      [STR.student_missing, String(missing)],
      [STR.student_disagree, String(disagree)]
    ]);
    if (!cells.length) {
      body.appendChild(make("p", "room-card-note", STR.no_assignments_yet));
    } else {
      var list = make("ul", "room-assignment-list");
      cells.forEach(function (cell) {
        var band = normalizeBand(cell.band);
        var hasScore = finiteNumber(cell.score) !== null;
        var row = make("li", "room-assignment" + (hasScore ? "" : " room-assignment--missing"));
        row.appendChild(make("span", "room-assignment-title", cell.assignment_title || STR.unknown));
        var meta = make("span", "room-assignment-meta");
        meta.appendChild(make("span", "", cell.due_date ? t("assignment_due", { date: formatDate(cell.due_date) }) : STR.assignment_no_due));
        if (cell.disagree) meta.appendChild(make("span", "room-flag", STR.disagree_flag));
        if (cell.changed) meta.appendChild(make("span", "room-flag", STR.changed_flag));
        row.appendChild(meta);
        var result = make("span", "room-assignment-result");
        var symbol = make("span", "room-symbol band--" + band, bandSymbol(band));
        symbol.setAttribute("aria-hidden", "true");
        result.appendChild(symbol);
        result.appendChild(make("span", "room-sr", bandLabel(band)));
        result.appendChild(make("span", "", hasScore ? formatScore(cell.score) : STR.no_score));
        row.appendChild(result);
        list.appendChild(row);
      });
      body.appendChild(list);
    }
    body.appendChild(make("p", "room-card-note", STR.card_disclaimer));
    addCardLink(body, STR.open_in_grid, studentHref(student.id));
  }

  function renderBookshelfBody(body) {
    if (!visibleAssignments.length) {
      body.appendChild(make("p", "room-card-note", STR.no_assignments_yet));
      return;
    }
    var list = make("ul", "room-assignment-list");
    visibleAssignments.forEach(function (assignment) {
      var row = make("li", "room-assignment");
      row.appendChild(make("span", "room-assignment-title", assignment.title || STR.unknown));
      var meta = make("span", "room-assignment-meta");
      meta.appendChild(make("span", "", assignment.due_date ? t("assignment_due", { date: formatDate(assignment.due_date) }) : STR.assignment_no_due));
      if (assignment.missing) meta.appendChild(make("span", "", t("assignment_missing", { count: assignment.missing })));
      row.appendChild(meta);
      var average = finiteNumber(assignment.average);
      var result = make("span", "room-assignment-result");
      result.appendChild(make("span", "", average === null ? STR.assignment_no_scores : t("assignment_average", { avg: formatScore(average) })));
      row.appendChild(result);
      list.appendChild(row);
    });
    body.appendChild(list);
    body.appendChild(make("p", "room-card-note", t("visible_note", { visible: visibleAssignments.length, total: totalAssignments })));
  }

  function renderCard() {
    if (!currentTarget) return;
    var type = currentTarget.type;
    var stats = visibleStats();
    var classContext = t("class_context", { students: classStudentCount(), assignments: totalAssignments });
    var eyebrow = "";
    var title = "";
    var context = "";
    var body = cardBodyEl;
    clearNode(body);

    if (type === "student") {
      var student = currentTarget.student || {};
      eyebrow = STR.eyebrow_student;
      title = hideNames ? STR.hidden_student : (student.name || STR.unknown);
      context = t("student_context", { visible: visibleAssignments.length, total: totalAssignments });
      renderStudentBody(body, currentTarget);
    } else if (type === "teacher") {
      eyebrow = STR.eyebrow_teacher;
      title = STR.teacher_title;
      context = classContext;
      addStats(body, [
        [STR.summary_average, averageText(stats.average)],
        [STR.summary_attention, String(stats.needs_attention)],
        [STR.summary_changed, String(stats.changed)]
      ]);
      body.appendChild(make("p", "room-card-note", STR.teacher_note));
    } else if (type === "blackboard") {
      eyebrow = STR.eyebrow_board;
      title = classroomName || STR.board_title;
      context = classContext;
      addStats(body, [
        [STR.summary_students, String(classStudentCount())],
        [STR.summary_assignments, String(visibleAssignments.length)],
        [STR.summary_analyzed, String(stats.analyzed)],
        [STR.summary_missing, String(stats.missing)],
        [STR.summary_average, averageText(stats.average)],
        [STR.summary_attention, String(stats.needs_attention)]
      ]);
      addDistribution(body, stats.distribution);
    } else if (type === "clock") {
      eyebrow = STR.eyebrow_clock;
      title = STR.clock_title;
      context = meta.generated_at ? t("clock_context", { when: formatDateTime(meta.generated_at) }) : classContext;
      addStats(body, [
        [STR.summary_average, averageText(stats.average)],
        [STR.summary_analyzed, String(stats.analyzed)],
        [STR.summary_missing, String(stats.missing)]
      ]);
      body.appendChild(make("p", "room-card-note", STR.card_disclaimer));
    } else if (type === "window") {
      eyebrow = STR.eyebrow_window;
      title = STR.window_title;
      context = STR.window_context;
      addStats(body, [
        [STR.summary_analyzed, String(stats.analyzed)],
        [STR.summary_missing, String(stats.missing)],
        [STR.summary_average, averageText(stats.average)]
      ]);
      addDistribution(body, stats.distribution);
    } else if (type === "door") {
      eyebrow = STR.eyebrow_door;
      title = STR.door_title;
      context = STR.door_context;
      body.appendChild(make("p", "room-card-note", STR.door_text));
      addCardLink(body, STR.door_action, gridHref());
    } else if (type === "bookshelf") {
      eyebrow = STR.eyebrow_bookshelf;
      title = STR.bookshelf_title;
      context = STR.bookshelf_context;
      renderBookshelfBody(body);
    } else if (type === "plant") {
      eyebrow = STR.eyebrow_plant;
      title = STR.plant_title;
      context = STR.plant_context;
      addDistribution(body, stats.distribution);
      body.appendChild(make("p", "room-card-note", STR.plant_note));
    } else {
      title = STR.unknown;
      context = "";
      body.appendChild(make("p", "room-card-note", STR.card_disclaimer));
    }

    cardEyebrowEl.textContent = eyebrow;
    cardTitleEl.textContent = title;
    cardContextEl.textContent = context;
  }

  function updateStudentNav() {
    var total = students.length;
    if (!total) {
      prevBtn.disabled = true;
      nextBtn.disabled = true;
      posEl.textContent = STR.no_students_short;
      return;
    }
    prevBtn.disabled = false;
    nextBtn.disabled = false;
    var index = activeStudent < 0 ? 0 : activeStudent;
    posEl.textContent = t("student_position", { index: index + 1, total: total });
  }

  function setActiveStudent(index) {
    activeStudent = index;
    if (students.length) {
      posEl.textContent = t("student_position", { index: index + 1, total: students.length });
    }
  }

  function openCard(target, options) {
    if (!target) return;
    currentTarget = target;
    if (target.type === "student" && target.index !== undefined) setActiveStudent(target.index);
    renderCard();
    cardEl.hidden = false;
    cardEl.scrollTop = 0;
    focusCameraOn(target);
    if (!options || options.announce !== false) {
      var summaryText = cardTitleEl.textContent || "";
      if (cardContextEl.textContent) summaryText += (summaryText ? " \u2014 " : "") + cardContextEl.textContent;
      statusEl.textContent = summaryText;
    }
    updateCursor();
  }

  function hideCard() {
    if (cardEl.hidden) return;
    var focusWasInside = cardEl.contains(document.activeElement);
    cardEl.hidden = true;
    currentTarget = null;
    clearNode(cardBodyEl);
    if (focusWasInside) {
      try { canvas.focus({ preventScroll: true }); } catch (error) { canvas.focus(); }
    }
    updateCursor();
  }

  function stepStudent(direction) {
    var total = students.length;
    if (!total) return;
    var index;
    if (activeStudent < 0) index = direction > 0 ? 0 : total - 1;
    else index = (activeStudent + direction + total) % total;
    var target = studentTargets[index];
    if (target) openCard(target);
  }

  function toggleHideNames() {
    hideNames = !hideNames;
    hideBtn.setAttribute("aria-pressed", hideNames ? "true" : "false");
    deskRecords.forEach(function (rec) { rec.nameTag.visible = !hideNames; });
    if (currentTarget) renderCard();
    dirty = true;
  }

  function arrangeStatus() {
    statusEl.textContent = arrangeMode ? STR.arrange_on : STR.arrange_off;
  }

  function toggleArrange() {
    arrangeMode = !arrangeMode;
    arrangeBtn.setAttribute("aria-pressed", arrangeMode ? "true" : "false");
    arrangeStatus();
    updateCursor();
  }

  function resetSeats() {
    savedSeats = {};
    removeSeats();
    deskRecords.forEach(function (rec) {
      var fallback = defaultSeat(rec.index);
      var seat = clampSeat(fallback.x, fallback.z);
      rec.x = seat.x;
      rec.z = seat.z;
      rec.root.position.x = seat.x;
      rec.root.position.z = seat.z;
      if (currentTarget === rec.target) {
        cameraState.goalTarget.set(seat.x, 0.86, seat.z);
        if (reduceMotion) cameraState.target.copy(cameraState.goalTarget);
      }
    });
    statusEl.textContent = STR.seats_reset;
    dirty = true;
    updateCursor();
  }

  // ---------- camera ----------
  var cameraState = {
    yaw: 0,
    pitch: 0.44,
    goalYaw: 0,
    goalPitch: 0.44,
    distance: 16,
    goalDistance: 16,
    target: new THREE.Vector3(0, 2.4, 0),
    goalTarget: new THREE.Vector3(0, 2.4, 0),
    fit: 16,
    max: 26,
    min: 3.2,
    userAdjusted: false,
    fitted: false
  };

  function fitDistanceForViewport() {
    var aspect = camera.aspect || 1.6;
    var vFov = THREE.MathUtils.degToRad(camera.fov);
    var hFov = 2 * Math.atan(Math.tan(vFov / 2) * aspect);
    var halfWidth = layout.W / 2 + 1.5;
    var verticalHalf = (layout.D / 2) * Math.sin(cameraState.pitch) +
      (layout.wallH / 2) * Math.cos(cameraState.pitch) + 1.4;
    var byWidth = halfWidth / Math.max(0.001, Math.tan(hFov / 2));
    var byHeight = verticalHalf / Math.max(0.001, Math.tan(vFov / 2));
    return Math.max(byWidth, byHeight, 10.5) * 1.04;
  }

  function applyFit(initial) {
    var fit = fitDistanceForViewport();
    cameraState.fit = fit;
    cameraState.max = fit * 1.65;
    if (initial || !cameraState.userAdjusted) {
      cameraState.goalDistance = fit;
      cameraState.distance = fit;
    } else {
      cameraState.goalDistance = clamp(cameraState.goalDistance, cameraState.min, cameraState.max);
      cameraState.distance = clamp(cameraState.distance, cameraState.min, cameraState.max);
    }
  }

  function focusDistanceFor(target, baseDistance) {
    var aspect = camera.aspect || 1.6;
    var vFov = THREE.MathUtils.degToRad(camera.fov);
    var hFov = 2 * Math.atan(Math.tan(vFov / 2) * aspect);
    var fit = TARGET_FIT[target.type] || { width: 2.2, min: baseDistance || 6 };
    var byWidth = ((fit.width / 2) / Math.max(0.001, Math.tan(hFov / 2))) * 1.12;
    var desired = Math.max(baseDistance || 0, fit.min || 5, byWidth);
    return clamp(desired, cameraState.min, cameraState.max);
  }

  function focusCameraOn(target) {
    var focus;
    var baseDistance;
    if (target.type === "student") {
      var rec = target.record;
      if (rec) focus = new THREE.Vector3(rec.x, 0.86, rec.z);
      else focus = new THREE.Vector3(0, 0.86, 0);
      baseDistance = clamp(cameraState.fit * 0.38, 5.2, 8.2);
    } else {
      focus = target.focus ? target.focus.clone() : new THREE.Vector3(0, 2.4, 0);
      baseDistance = target.distance || 6.5;
    }
    var distance = focusDistanceFor(target, baseDistance);
    cameraState.goalTarget.copy(focus);
    cameraState.goalDistance = distance;
    // The bookshelf and door sit on the left wall, so approach them at an angle
    // instead of looking along the wall. Other objects get a front view.
    var goalYaw = 0;
    var goalPitch = 0.44;
    if (target.type === "bookshelf") {
      goalYaw = 1.12;
      goalPitch = 0.34;
    } else if (target.type === "door") {
      goalYaw = 0.22;
      goalPitch = 0.36;
    } else if (target.type === "student") {
      goalPitch = 0.4;
    }
    cameraState.goalYaw = goalYaw;
    cameraState.goalPitch = goalPitch;
    cameraState.userAdjusted = true;
    if (reduceMotion) {
      cameraState.target.copy(focus);
      cameraState.distance = distance;
      cameraState.yaw = goalYaw;
      cameraState.pitch = goalPitch;
    }
    dirty = true;
  }

  function updateCamera(dt) {
    if (reduceMotion) {
      cameraState.target.copy(cameraState.goalTarget);
      cameraState.distance = cameraState.goalDistance;
      cameraState.yaw = cameraState.goalYaw;
      cameraState.pitch = cameraState.goalPitch;
    } else {
      var k = 1 - Math.exp(-Math.max(0, dt) * 6.5);
      cameraState.target.lerp(cameraState.goalTarget, k);
      cameraState.distance += (cameraState.goalDistance - cameraState.distance) * k;
      cameraState.yaw += (cameraState.goalYaw - cameraState.yaw) * k;
      cameraState.pitch += (cameraState.goalPitch - cameraState.pitch) * k;
    }
    var cp = Math.cos(cameraState.pitch);
    camera.position.set(
      cameraState.target.x + cameraState.distance * Math.sin(cameraState.yaw) * cp,
      cameraState.target.y + cameraState.distance * Math.sin(cameraState.pitch),
      cameraState.target.z + cameraState.distance * Math.cos(cameraState.yaw) * cp
    );
    camera.lookAt(cameraState.target);
  }

  function resizeRenderer() {
    var width = Math.max(1, stage && stage.clientWidth ? stage.clientWidth : canvas.clientWidth || 320);
    var height = Math.max(1, stage && stage.clientHeight ? stage.clientHeight : canvas.clientHeight || 240);
    applyPixelRatio();
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    var initial = !cameraState.fitted;
    applyFit(initial);
    cameraState.fitted = true;
    if (res) updateCamera(0);
    dirty = true;
  }

  var resizeQueued = false;
  function queueResize() {
    if (resizeQueued) return;
    resizeQueued = true;
    window.requestAnimationFrame(function () {
      resizeQueued = false;
      if (res) resizeRenderer();
    });
  }

  // ---------- picking, hover and pointer controls ----------
  var pointerNdc = new THREE.Vector2();
  var pointers = {};
  var dragState = null;
  var pinchState = null;
  var deskDrag = null;

  function setRay(clientX, clientY) {
    var rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return false;
    pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointerNdc, camera);
    return true;
  }

  function pickAt(clientX, clientY) {
    if (!pickables.length || !setRay(clientX, clientY)) return null;
    var hits = raycaster.intersectObjects(pickables, false);
    if (!hits.length) return null;
    var object = hits[0].object;
    return (object.userData && object.userData.roomTarget) || null;
  }

  function updateCursor() {
    var dragging = !!(deskDrag || pinchState || (dragState && dragState.moved));
    canvas.classList.toggle("is-grabbing", dragging);
    canvas.classList.toggle("is-pointer", !dragging && !dragState && !arrangeMode && !!hoverTarget);
  }

  function updateHover(clientX, clientY) {
    if (deskDrag || dragState || pinchState) return;
    hoverTarget = pickAt(clientX, clientY);
    hoveredDesk = hoverTarget && hoverTarget.type === "student" ? hoverTarget.record : null;
    dirty = true;
    updateCursor();
  }

  function clearHover() {
    if (deskDrag || dragState || pinchState) return;
    hoverTarget = null;
    hoveredDesk = null;
    dirty = true;
    updateCursor();
  }

  function startDeskDrag(target, event) {
    var rec = target.record;
    if (!rec || !setRay(event.clientX, event.clientY)) return false;
    if (!raycaster.ray.intersectPlane(floorPlane, floorHit)) return false;
    deskDrag = {
      rec: rec,
      pointerId: event.pointerId,
      offsetX: rec.x - floorHit.x,
      offsetZ: rec.z - floorHit.z,
      startX: event.clientX,
      startY: event.clientY,
      moved: false
    };
    draggedDesk = rec;
    hoveredDesk = rec;
    dirty = true;
    try { canvas.setPointerCapture(event.pointerId); } catch (error) { /* capture can be unavailable */ }
    updateCursor();
    return true;
  }

  function moveDeskDrag(event) {
    if (!deskDrag) return;
    if (!setRay(event.clientX, event.clientY)) return;
    if (!raycaster.ray.intersectPlane(floorPlane, floorHit)) return;
    if (!deskDrag.moved &&
        Math.abs(event.clientX - deskDrag.startX) + Math.abs(event.clientY - deskDrag.startY) > 3) {
      deskDrag.moved = true;
      updateCursor();
    }
    var rec = deskDrag.rec;
    var next = clampSeat(floorHit.x + deskDrag.offsetX, floorHit.z + deskDrag.offsetZ);
    rec.x = next.x;
    rec.z = next.z;
    rec.root.position.x = next.x;
    rec.root.position.z = next.z;
    dirty = true;
    if (deskDrag.moved && currentTarget === rec.target) {
      cameraState.goalTarget.set(next.x, 0.86, next.z);
      if (reduceMotion) cameraState.target.copy(cameraState.goalTarget);
    }
  }

  function endDeskDrag(event, cancelled) {
    var drag = deskDrag;
    if (!drag) return;
    deskDrag = null;
    draggedDesk = null;
    try { canvas.releasePointerCapture(drag.pointerId); } catch (error) { /* ignore */ }
    if (drag.moved) {
      savedSeats[String(drag.rec.student.id)] = { x: drag.rec.x, z: drag.rec.z };
      saveSeats(savedSeats);
      statusEl.textContent = STR.seats_saved;
    } else if (!cancelled) {
      var hit = pickAt(event.clientX, event.clientY);
      if (hit) openCard(hit);
      else hideCard();
    }
    hoveredDesk = null;
    hoverTarget = null;
    dirty = true;
    updateCursor();
  }

  function onPointerDown(event) {
    if (deskDrag) return;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    dirty = true;
    pointers[event.pointerId] = { x: event.clientX, y: event.clientY, type: event.pointerType };
    try { canvas.setPointerCapture(event.pointerId); } catch (error) { /* ignore */ }
    var ids = Object.keys(pointers);
    if (ids.length === 1) {
      if (arrangeMode) {
        var hit = pickAt(event.clientX, event.clientY);
        if (hit && hit.type === "student" && startDeskDrag(hit, event)) return;
      }
      dragState = {
        id: event.pointerId,
        startX: event.clientX,
        startY: event.clientY,
        lastX: event.clientX,
        lastY: event.clientY,
        moved: false
      };
      pinchState = null;
    } else if (ids.length === 2) {
      dragState = null;
      var a = pointers[ids[0]];
      var b = pointers[ids[1]];
      var dx = a.x - b.x;
      var dy = a.y - b.y;
      pinchState = { d0: Math.max(1, Math.sqrt(dx * dx + dy * dy)), zoom0: cameraState.goalDistance };
    }
    updateCursor();
  }

  function onPointerMove(event) {
    dirty = true;
    var pointer = pointers[event.pointerId];
    if (pointer) { pointer.x = event.clientX; pointer.y = event.clientY; }

    if (deskDrag && deskDrag.pointerId === event.pointerId) {
      if (event.cancelable) event.preventDefault();
      moveDeskDrag(event);
      return;
    }

    if (pinchState) {
      var ids = Object.keys(pointers);
      if (ids.length >= 2) {
        var a = pointers[ids[0]];
        var b = pointers[ids[1]];
        var dx = a.x - b.x;
        var dy = a.y - b.y;
        var distance = Math.max(1, Math.sqrt(dx * dx + dy * dy));
        cameraState.goalDistance = clamp(pinchState.zoom0 * pinchState.d0 / distance, cameraState.min, cameraState.max);
        cameraState.userAdjusted = true;
        if (event.cancelable) event.preventDefault();
      }
      return;
    }

    if (dragState && dragState.id === event.pointerId) {
      var moveX = event.clientX - dragState.lastX;
      var moveY = event.clientY - dragState.lastY;
      if (Math.abs(event.clientX - dragState.startX) + Math.abs(event.clientY - dragState.startY) > 4) {
        dragState.moved = true;
      }
      if (dragState.moved) {
        cameraState.yaw = clamp(cameraState.yaw - moveX * 0.0062, -1.25, 1.25);
        cameraState.pitch = clamp(cameraState.pitch + moveY * 0.0048, 0.14, 1.2);
        cameraState.goalYaw = cameraState.yaw;
        cameraState.goalPitch = cameraState.pitch;
        cameraState.userAdjusted = true;
        dragState.lastX = event.clientX;
        dragState.lastY = event.clientY;
        if (event.cancelable) event.preventDefault();
        updateCursor();
      }
      return;
    }

    if (event.pointerType === "mouse" && event.buttons === 0) {
      updateHover(event.clientX, event.clientY);
    }
  }

  function finishPointer(event, cancelled) {
    dirty = true;
    var id = event.pointerId;
    delete pointers[id];
    try { canvas.releasePointerCapture(id); } catch (error) { /* ignore */ }

    if (deskDrag && deskDrag.pointerId === id) {
      endDeskDrag(event, cancelled);
      return;
    }

    if (pinchState) {
      pinchState = null;
      var remaining = Object.keys(pointers);
      if (remaining.length === 1) {
        var point = pointers[remaining[0]];
        dragState = {
          id: Number(remaining[0]),
          startX: point.x, startY: point.y,
          lastX: point.x, lastY: point.y,
          moved: true
        };
      } else {
        dragState = null;
      }
      updateCursor();
      return;
    }

    if (dragState && dragState.id === id) {
      var wasMoved = dragState.moved;
      dragState = null;
      if (!cancelled && !wasMoved) {
        var hit = pickAt(event.clientX, event.clientY);
        if (hit) openCard(hit);
        else hideCard();
      }
      if (event.pointerType === "mouse") updateHover(event.clientX, event.clientY);
      else { hoveredDesk = null; hoverTarget = null; }
      updateCursor();
    }
  }

  // ---------- timeline ----------
  function syncTimelineUI() {
    if (totalAssignments === 0) {
      timelineEl.max = "0";
      timelineEl.value = "0";
      timelineEl.disabled = true;
      timelineOutputEl.textContent = STR.no_assignments;
      timelineEl.setAttribute("aria-valuetext", STR.no_assignments);
      return;
    }
    timelineEl.disabled = false;
    timelineEl.max = String(totalAssignments);
    timelineEl.value = String(visibleCount);
    var text;
    if (visibleCount <= 0) {
      text = t("visible_note", { visible: 0, total: totalAssignments });
    } else {
      var last = visibleAssignments[visibleAssignments.length - 1];
      var title = last && last.title ? last.title : STR.unknown;
      if (last && last.due_date) {
        text = t("timeline_output_due", {
          title: title, date: formatDate(last.due_date), index: visibleCount, total: totalAssignments
        });
      } else {
        text = t("timeline_output", { title: title, index: visibleCount, total: totalAssignments });
      }
    }
    timelineOutputEl.textContent = text;
    timelineEl.setAttribute("aria-valuetext", text);
  }

  // ---------- build, animate and lifecycle ----------
  function buildScene(withDrop) {
    hideCard();
    disposeScene();
    sceneReady = false;
    buildResources();
    buildLights();
    buildRoomShell();
    buildBlackboard();
    buildClock();
    buildWindow();
    buildDoor();
    buildBookshelf();
    buildPlant();
    buildTeacher();
    buildStudents();
    var animateDrop = !!withDrop && !reduceMotion;
    deskRecords.forEach(function (rec) {
      rec.dropElapsed = animateDrop ? -rec.dropDelay : 999;
      rec.dropY = animateDrop ? 1.5 : 0;
      rec.lift = 0;
      rec.root.position.y = rec.dropY;
    });
    refreshSheets();
    if (res) setClockHands(new Date());
    updateStudentNav();
    syncTimelineUI();
    if (emptyHintEl) emptyHintEl.hidden = students.length !== 0;
    sceneReady = true;
    updateCamera(0);
    renderer.render(scene, camera);
    dirty = false;
    if (loadingEl) loadingEl.hidden = true;
  }

  var lastFrame = 0;
  var lastRender = 0;
  var clockMinute = -1;

  function animate(now) {
    window.requestAnimationFrame(animate);
    if (!res || !sceneReady) return;
    if (!docVisible || !inView) {
      lastFrame = now;
      lastRender = 0;
      return;
    }
    if (reduceMotion) {
      if (!dirty && lastRender && now - lastRender < 250) return;
    } else if (lastRender && now - lastRender < FRAME_INTERVAL - 1) {
      return;
    }

    var dt = lastFrame ? Math.min(0.05, Math.max(0, (now - lastFrame) / 1000)) : 0;
    lastFrame = now;

    var date = new Date();
    if (reduceMotion) {
      var minute = date.getHours() * 60 + date.getMinutes();
      if (minute !== clockMinute) {
        clockMinute = minute;
        var clean = new Date(date.getFullYear(), date.getMonth(), date.getDate(), date.getHours(), date.getMinutes(), 0, 0);
        setClockHands(clean);
        dirty = true;
      }
      if (!dirty) {
        lastRender = now;
        return;
      }
    } else {
      setClockHands(date);
    }

    if (res.teacher) {
      if (reduceMotion) {
        res.teacher.wave.rotation.z = 0.72;
        res.teacher.figure.position.y = 0;
      } else {
        res.teacher.wave.rotation.z = 0.72 + Math.sin(now * 0.0026) * 0.2;
        res.teacher.figure.position.y = Math.sin(now * 0.0017) * 0.02;
      }
    }

    deskRecords.forEach(function (rec) {
      if (rec.dropElapsed < 999) {
        rec.dropElapsed += dt;
        var progress = clamp(rec.dropElapsed / 0.62, 0, 1);
        var eased = 1 - Math.pow(1 - progress, 3);
        rec.dropY = (1 - eased) * 1.5;
        if (progress >= 1) {
          rec.dropElapsed = 999;
          rec.dropY = 0;
        }
      } else {
        rec.dropY = 0;
      }
      var targetLift = (rec === hoveredDesk || rec === draggedDesk) ? 1 : 0;
      if (reduceMotion) rec.lift = targetLift;
      else rec.lift += (targetLift - rec.lift) * Math.min(1, dt * 12);
      rec.root.position.y = rec.dropY + rec.lift * 0.12;
    });

    updateCamera(dt);
    renderer.render(scene, camera);
    dirty = false;
    lastRender = now;
  }

  function bindControls() {
    arrangeBtn.addEventListener("click", toggleArrange);
    resetBtn.addEventListener("click", resetSeats);
    hideBtn.addEventListener("click", toggleHideNames);
    prevBtn.addEventListener("click", function () { stepStudent(-1); });
    nextBtn.addEventListener("click", function () { stepStudent(1); });
    cardCloseEl.addEventListener("click", hideCard);

    document.addEventListener("keydown", function (event) {
      if ((event.key === "Escape" || event.key === "Esc") && !cardEl.hidden) {
        hideCard();
      }
    });

    timelineEl.addEventListener("input", function () {
      visibleCount = clamp(parseInt(timelineEl.value, 10) || 0, 0, totalAssignments);
      refreshSheets();
      syncTimelineUI();
      if (currentTarget) renderCard();
      statusEl.textContent = t("timeline_status", { visible: visibleAssignments.length, total: totalAssignments });
    });

    canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerup", function (event) { finishPointer(event, false); });
    canvas.addEventListener("pointercancel", function (event) { finishPointer(event, true); });
    canvas.addEventListener("pointerleave", clearHover);
    canvas.addEventListener("wheel", function (event) {
      event.preventDefault();
      var delta = event.deltaY;
      if (event.deltaMode === 1) delta *= 18;
      else if (event.deltaMode === 2) delta *= 120;
      delta = clamp(delta, -120, 120);
      cameraState.goalDistance = clamp(cameraState.goalDistance * Math.exp(delta * 0.0018), cameraState.min, cameraState.max);
      cameraState.userAdjusted = true;
      dirty = true;
    }, { passive: false });

    window.addEventListener("resize", queueResize);
    window.addEventListener("orientationchange", queueResize);
    if (typeof window.ResizeObserver !== "undefined" && stage) {
      var observer = new window.ResizeObserver(queueResize);
      observer.observe(stage);
    }
    document.addEventListener("visibilitychange", function () {
      docVisible = !document.hidden;
      if (docVisible) {
        lastFrame = 0;
        dirty = true;
      }
    });
    if (typeof window.IntersectionObserver !== "undefined" && stage) {
      var viewObserver = new window.IntersectionObserver(function (entries) {
        inView = !!(entries[0] && entries[0].isIntersecting);
        if (inView) {
          lastFrame = 0;
          dirty = true;
        }
      }, { threshold: 0.01 });
      viewObserver.observe(stage);
    }
    window.addEventListener("beforeunload", disposeScene);
  }

  function scheduleFontRebuild() {
    if (!document.fonts || !document.fonts.ready || typeof document.fonts.ready.then !== "function") return;
    var boot = window.performance && typeof window.performance.now === "function" ? window.performance.now() : Date.now();
    document.fonts.ready.then(function () {
      var now = window.performance && typeof window.performance.now === "function" ? window.performance.now() : Date.now();
      if (!res || !sceneReady || now - boot > 5000) return;
      try {
        buildScene(false);
        resizeRenderer();
      } catch (error) {
        disposeScene();
        showFallback();
      }
    }).catch(function () { /* fonts are optional */ });
  }


  /* Finder extras: search fly-to, band highlight, camera presets.
     All DOM text via textContent; student names never become HTML. */
  function studentBand(student) {
    var cells = (student.cells || []).filter(function (c) { return !c.missing && c.score !== null && c.score !== undefined; });
    if (!cells.length) return "missing";
    var avg = cells.reduce(function (a, c) { return a + Number(c.score || 0); }, 0) / cells.length;
    return avg < 30 ? "low" : (avg <= 60 ? "mixed" : "high");
  }
  function bindFinder() {
    var searchEl = document.getElementById("room-search");
    var resultsEl = document.getElementById("room-search-results");
    var bandEl = document.getElementById("room-band");
    var overviewBtn = document.getElementById("room-view-overview");
    var teacherBtn = document.getElementById("room-view-teacher");
    if (searchEl && resultsEl) {
      searchEl.addEventListener("input", function () {
        var q = searchEl.value.trim().toLowerCase();
        resultsEl.textContent = "";
        if (!q) return;
        var found = 0;
        students.forEach(function (student, index) {
          if (found >= 8) return;
          var name = String(student.name || "");
          if (name.toLowerCase().indexOf(q) === -1) return;
          found += 1;
          var btn = document.createElement("button");
          btn.type = "button";
          btn.className = "button button--secondary button--small room-search-hit";
          btn.setAttribute("role", "option");
          btn.textContent = name;
          btn.addEventListener("click", function () {
            resultsEl.textContent = "";
            var target = studentTargets[index];
            if (target) openCard(target);
          });
          resultsEl.appendChild(btn);
        });
        if (!found) {
          var none = document.createElement("span");
          none.className = "muted";
          none.textContent = t("search_none");
          resultsEl.appendChild(none);
        }
      });
    }
    if (bandEl) {
      bandEl.addEventListener("change", function () {
        var band = bandEl.value;
        deskRecords.forEach(function (rec) {
          var show = band === "all" || studentBand(rec.student) === band;
          if (rec.nameTag) rec.nameTag.visible = show && !hideNames;
          rec.dimmed = !show;
        });
        dirty = true;
      });
    }
    if (overviewBtn) overviewBtn.addEventListener("click", function () {
      hideCard();
      cameraState.goalTarget.set(0, 2.4, 0);
      cameraState.goalDistance = cameraState.fit || cameraState.goalDistance;
      if (reduceMotion) { cameraState.target.copy(cameraState.goalTarget); cameraState.distance = cameraState.goalDistance; }
      dirty = true;
    });
    if (teacherBtn) teacherBtn.addEventListener("click", function () {
      if (res && res.teacher) openCard(res.teacher);
    });
    window.setTimeout(function () {
      if (loadingEl && !loadingEl.hidden && !sceneReady) {
        loadingEl.textContent = "";
        var msg = document.createElement("span");
        msg.textContent = t("loading_slow") + " ";
        var retry = document.createElement("button");
        retry.type = "button";
        retry.className = "button button--secondary button--small";
        retry.textContent = t("try_again");
        retry.addEventListener("click", function () { window.location.reload(); });
        loadingEl.appendChild(msg);
        loadingEl.appendChild(retry);
      }
    }, 15000);
  }

  try {
    resizeRenderer();
    buildScene(true);
  } catch (error) {
    disposeScene();
    showFallback();
    return;
  }
  if (arrangeBtn) arrangeBtn.setAttribute("aria-pressed", "false");
  if (hideBtn) hideBtn.setAttribute("aria-pressed", "false");
  bindControls();
  bindFinder();
  window.requestAnimationFrame(animate);
  scheduleFontRebuild();
})();
