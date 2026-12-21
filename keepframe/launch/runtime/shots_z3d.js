// shots_z3d.js — True 3D WebGL Motion-Graphics Studio Engine & Templates (Three.js r128).
// Uses ONE shared THREE.WebGLRenderer + procedural Softbox Studio PMREM environment map across the entire
// film (zero WebGL context eviction even on 30+ shot edits) and blits visible 3D passes deterministically on
// every window.__seek(f) (including fractional sub-frames for 180-deg shutter motion blur).
//
// Templates provided / upgraded:
//   - KF.GL.mountStageBg: 3D architectural perspective horizon grid & beveled monoliths synced to KF.camBus
//   - ux_exploded_3d: Cinema-4D style 4-layer Z-axis exploded extruded UI stack + glowing schematic leader lines + snap-back
//   - ux_tactile_3d: Macro 3D extruded physical switch / mechanical keycap depressing in Z + sonic light wave
//   - ux_carousel_3d: 3D cylindrical spatial screen ring / vertical FRGMT-style slot drum with rack-focus fog
//   - device3d (3D upgrade): Extruded beveled anodized-aluminum 3D laptop opening on a Null camera rig + softbox sweep
//   - orbs (3D upgrade): Physical clearcoat 3D spheres + glowing torus ring over a 3D kinetic wave of beveled tiles
(function () {
  const KF = window.KF;
  if (!KF) return;
  const {el, esc, U, W, H, PORTRAIT, after, clamp, showAtZero} = KF;
  const SQUARE = Math.abs(W - H) < W * 0.12;
  const fallbackDevice3d = KF.SHOTS.device3d;
  const fallbackOrbs = KF.SHOTS.orbs;

  window.__glLoads = window.__glLoads || [];

  const css = `
.d3-stage{position:absolute;inset:0;overflow:hidden}
.d3-split{position:absolute;inset:0;padding:6.8% 7.4%;box-sizing:border-box;display:flex;align-items:center;justify-content:space-between;pointer-events:none;z-index:3}
#stage.portrait .d3-split{flex-direction:column;justify-content:flex-start;padding:7.2% 7.5%;gap:calc(16px*var(--U))}
.d3-copy{max-width:38%;display:flex;flex-direction:column;align-items:flex-start;text-align:left;gap:calc(14px*var(--U))}
#stage.portrait .d3-copy{max-width:92%;align-items:center;text-align:center}
.d3-topband{position:absolute;left:7.5%;right:7.5%;top:7.2%;display:flex;flex-direction:column;align-items:center;text-align:center;gap:calc(10px*var(--U));z-index:3;pointer-events:none}
.d3-botband{position:absolute;left:9%;right:9%;bottom:8.2%;display:flex;flex-direction:column;align-items:center;text-align:center;z-index:3;pointer-events:none}
.d3-kicker{display:inline-flex;align-items:center;gap:calc(10px*var(--U));padding:calc(6px*var(--U)) calc(16px*var(--U));border-radius:999px;
  background:color-mix(in srgb,var(--primary) 16%,var(--surface));border:1px solid color-mix(in srgb,var(--primary) 45%,var(--line));
  color:var(--primary);font-family:var(--fh);font-size:calc(23px*var(--U));font-weight:700;letter-spacing:.03em;white-space:nowrap}
.d3-kdot{width:calc(9px*var(--U));height:calc(9px*var(--U));border-radius:50%;background:var(--primary);box-shadow:0 0 calc(10px*var(--U)) var(--primary)}
.d3-title{font-family:var(--fh);font-weight:var(--hw);font-size:calc(60px*var(--U));line-height:1.08;letter-spacing:-.028em;color:var(--fg);max-width:100%}
#stage.portrait .d3-title{font-size:calc(50px*var(--U))}
.d3-sub{font-family:var(--fb);font-size:calc(27px*var(--U));line-height:1.36;color:var(--muted);max-width:100%}
.d3-tpair{display:flex;align-items:baseline;justify-content:center;flex-wrap:wrap;gap:calc(18px*var(--U));max-width:100%}
.d3-tword{font-family:var(--fh);font-weight:var(--hw);font-size:calc(70px*var(--U));line-height:1.06;letter-spacing:-.03em;color:var(--fg)}
#stage.portrait .d3-tword{font-size:calc(54px*var(--U))}
.d3-tword.is-tail{opacity:.42;transition:none}
.d3-tword.is-tail.is-on{opacity:1;color:var(--primary)}
.d3-center-type{position:absolute;inset:8% 8.5%;display:flex;align-items:center;justify-content:center;text-align:center;z-index:3;pointer-events:none}
.d3-orb-line{font-family:var(--fh);font-weight:var(--hw);letter-spacing:-.03em;line-height:1.05;color:var(--fg);text-align:center;max-width:100%;
  text-shadow:0 calc(8px*var(--U)) calc(32px*var(--U)) color-mix(in srgb,var(--bg) 78%,transparent)}
.d3-orb-line .hl{font-style:italic;color:var(--primary);font-weight:600}
`;
  const styleEl = document.createElement("style");
  styleEl.textContent = css;
  document.head.appendChild(styleEl);

  // --- Color & Utility Helpers ---
  function parseHexRgb(str, fallback = [91, 108, 255]) {
    if (!str || typeof str !== "string") return fallback;
    const s = str.trim();
    const m6 = s.match(/^#([0-9a-f]{6})$/i);
    if (m6) {
      const n = parseInt(m6[1], 16);
      return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
    }
    const m3 = s.match(/^#([0-9a-f]{3})$/i);
    if (m3) {
      return [...m3[1]].map(ch => parseInt(ch + ch, 16));
    }
    const mr = s.match(/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)/i);
    if (mr) return [+mr[1], +mr[2], +mr[3]];
    return fallback;
  }

  function rgbToInt(rgb) {
    return ((clamp(Math.round(rgb[0]), 0, 255) << 16) |
            (clamp(Math.round(rgb[1]), 0, 255) << 8) |
             clamp(Math.round(rgb[2]), 0, 255));
  }

  function rgbToCss(rgb, a = 1) {
    return a >= 0.999
      ? `rgb(${Math.round(rgb[0])},${Math.round(rgb[1])},${Math.round(rgb[2])})`
      : `rgba(${Math.round(rgb[0])},${Math.round(rgb[1])},${Math.round(rgb[2])},${a.toFixed(3)})`;
  }

  function mixRgb(a, b, t) {
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  }

  function lumRgb(rgb) {
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255;
  }

  function readShotPalette(root) {
    const bgStr = (root && root.style.getPropertyValue("--bg")) || KF.T.bg || "#0d0d0f";
    const fgStr = (root && root.style.getPropertyValue("--fg")) || KF.T.fg || "#f5f6f7";
    const priStr = (root && root.style.getPropertyValue("--primary")) || KF.T.primary || "#5b6cff";
    const accStr = KF.T.accent || priStr;
    const bg = parseHexRgb(bgStr, [13, 14, 18]);
    const fg = parseHexRgb(fgStr, [245, 246, 247]);
    const pri = parseHexRgb(priStr, [91, 108, 255]);
    const acc = parseHexRgb(accStr, pri);
    const dark = lumRgb(bg) < 0.48;
    const chassis = dark ? mixRgb(bg, [42, 48, 64], 0.52) : mixRgb(bg, [224, 229, 238], 0.48);
    const slab = dark ? mixRgb(bg, [30, 35, 48], 0.62) : [255, 255, 255];
    return {bg, fg, pri, acc, dark, chassis, slab};
  }

  function roundRect2D(ctx, x, y, w, h, r) {
    const rr = Math.max(0, Math.min(r, w / 2, h / 2));
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.closePath();
  }

  function fitText2D(ctx, str, maxW) {
    const s = String(str || "");
    if (!s || ctx.measureText(s).width <= maxW) return s;
    let lo = 1, hi = s.length;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (ctx.measureText(s.slice(0, mid) + "…").width <= maxW) lo = mid;
      else hi = mid - 1;
    }
    return s.slice(0, lo) + "…";
  }

  // --- Shared Single-Context WebGL Studio Manager ---
  const GL = (function initGL() {
    if (typeof THREE === "undefined") return {ok: false, renderAll() {}};
    let renderer = null, envMap = null, shadowTex = null;
    const offCanvas = document.createElement("canvas");
    offCanvas.width = W;
    offCanvas.height = H;
    try {
      renderer = new THREE.WebGLRenderer({
        canvas: offCanvas,
        alpha: true,
        antialias: true,
        preserveDrawingBuffer: true,
        powerPreference: "high-performance",
      });
      renderer.setPixelRatio(1);
      renderer.setSize(W, H, false);
      renderer.outputEncoding = THREE.sRGBEncoding;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.15;
      renderer.autoClear = true;
    } catch (err) {
      return {ok: false, renderAll() {}};
    }

    // Procedural Softbox Studio HDR-style reflection environment (overhead softbox + side rim strips)
    try {
      const ec = document.createElement("canvas");
      ec.width = 512; ec.height = 256;
      const ex = ec.getContext("2d");
      const bgG = ex.createLinearGradient(0, 0, 0, 256);
      bgG.addColorStop(0, "#2b3040");
      bgG.addColorStop(0.46, "#141720");
      bgG.addColorStop(0.54, "#0d0f15");
      bgG.addColorStop(1, "#1c202b");
      ex.fillStyle = bgG;
      ex.fillRect(0, 0, 512, 256);

      const softbox = (cx, cy, rx, ry, colA, colB) => {
        ex.save();
        ex.translate(cx, cy);
        ex.scale(rx, ry);
        const g = ex.createRadialGradient(0, 0, 0, 0, 0, 1);
        g.addColorStop(0, colA);
        g.addColorStop(0.55, colB);
        g.addColorStop(1, "rgba(0,0,0,0)");
        ex.fillStyle = g;
        ex.beginPath(); ex.arc(0, 0, 1, 0, Math.PI * 2); ex.fill();
        ex.restore();
      };
      softbox(256, 38, 175, 28, "rgba(255,255,255,0.98)", "rgba(230,238,255,0.42)");
      softbox(96, 112, 68, 52, "rgba(210,228,255,0.82)", "rgba(150,185,255,0.22)");
      softbox(416, 118, 72, 48, "rgba(255,244,230,0.75)", "rgba(220,210,255,0.18)");

      const etex = new THREE.CanvasTexture(ec);
      etex.mapping = THREE.EquirectangularReflectionMapping;
      etex.encoding = THREE.sRGBEncoding;
      const pmrem = new THREE.PMREMGenerator(renderer);
      pmrem.compileEquirectangularShader();
      envMap = pmrem.fromEquirectangular(etex).texture;
      etex.dispose();
      pmrem.dispose();
    } catch (_) {
      envMap = null;
    }

    // Shared soft ambient-occlusion contact shadow texture
    const sc = document.createElement("canvas");
    sc.width = 256; sc.height = 256;
    const sx = sc.getContext("2d");
    const sg = sx.createRadialGradient(128, 128, 8, 128, 128, 122);
    sg.addColorStop(0, "rgba(0,0,0,0.68)");
    sg.addColorStop(0.48, "rgba(0,0,0,0.30)");
    sg.addColorStop(1, "rgba(0,0,0,0)");
    sx.fillStyle = sg;
    sx.fillRect(0, 0, 256, 256);
    shadowTex = new THREE.CanvasTexture(sc);

    const passes = [];

    function isShown(node) {
      for (let e = node; e && e !== document.body; e = e.parentElement) {
        const st = e.style;
        if (st && (st.display === "none" || st.visibility === "hidden")) return false;
        if (st && st.opacity !== "" && parseFloat(st.opacity) <= 0.004) return false;
      }
      return true;
    }

    function createView(parent, zIndex = 1) {
      const cv = document.createElement("canvas");
      cv.className = "gl-view";
      cv.width = W;
      cv.height = H;
      cv.style.zIndex = String(zIndex);
      parent.appendChild(cv);
      return {canvas: cv, ctx: cv.getContext("2d")};
    }

    function register(pass) {
      passes.push(pass);
      return pass;
    }

    function renderAll(globalT) {
      for (let i = 0; i < passes.length; i++) {
        const ps = passes[i];
        if (!isShown(ps.root)) continue;
        if (ps.update) ps.update(globalT);
        renderer.setClearColor(0x000000, 0);
        renderer.clear(true, true, true);
        renderer.render(ps.scene, ps.camera);
        ps.ctx.clearRect(0, 0, W, H);
        ps.ctx.drawImage(offCanvas, 0, 0);
      }
    }

    function roundedShape(w, h, r) {
      const rr = Math.min(r, w * 0.48, h * 0.48);
      const x = -w / 2, y = -h / 2;
      const sh = new THREE.Shape();
      sh.moveTo(x + rr, y);
      sh.lineTo(x + w - rr, y);
      sh.quadraticCurveTo(x + w, y, x + w, y + rr);
      sh.lineTo(x + w, y + h - rr);
      sh.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
      sh.lineTo(x + rr, y + h);
      sh.quadraticCurveTo(x, y + h, x, y + h - rr);
      sh.lineTo(x, y + rr);
      sh.quadraticCurveTo(x, y, x + rr, y);
      return sh;
    }

    function makeExtrudedSlab(w, h, depth, radius, bevel, matOpts) {
      const sh = roundedShape(w, h, radius);
      const geo = new THREE.ExtrudeGeometry(sh, {
        depth,
        bevelEnabled: true,
        bevelThickness: bevel,
        bevelSize: bevel,
        bevelSegments: 5,
        curveSegments: 18,
      });
      geo.translate(0, 0, -depth / 2);
      const mat = new THREE.MeshPhysicalMaterial(Object.assign({
        color: 0x1a1e29,
        metalness: 0.25,
        roughness: 0.22,
        clearcoat: 0.92,
        clearcoatRoughness: 0.12,
        reflectivity: 0.9,
        envMap,
        envMapIntensity: 1.15,
      }, matOpts || {}));
      return new THREE.Mesh(geo, mat);
    }

    function addStudioLights(scene, pal, intensityScale = 1) {
      if (envMap) scene.environment = envMap;
      const hemi = new THREE.HemisphereLight(
        pal.dark ? 0xdde6ff : 0xffffff,
        pal.dark ? 0x11131a : 0xcfd5e2,
        (pal.dark ? 0.72 : 1.05) * intensityScale
      );
      scene.add(hemi);

      const key = new THREE.DirectionalLight(0xffffff, (pal.dark ? 1.85 : 1.45) * intensityScale);
      key.position.set(4.6, 6.8, 5.8);
      scene.add(key);

      const rim1 = new THREE.PointLight(rgbToInt(pal.pri), (pal.dark ? 2.6 : 1.35) * intensityScale, 18);
      rim1.position.set(-5.2, 2.8, 1.6);
      scene.add(rim1);

      const rim2 = new THREE.PointLight(rgbToInt(pal.acc), (pal.dark ? 2.1 : 1.1) * intensityScale, 18);
      rim2.position.set(5.0, -2.4, 2.2);
      scene.add(rim2);

      const backRim = new THREE.DirectionalLight(rgbToInt(mixRgb(pal.pri, [255, 255, 255], 0.45)), (pal.dark ? 1.25 : 0.65) * intensityScale);
      backRim.position.set(-2.5, 4.2, -5.0);
      scene.add(backRim);

      return {hemi, key, rim1, rim2, backRim};
    }

    function makeShadowMesh(w, h, opacity = 0.55) {
      const m = new THREE.Mesh(
        new THREE.PlaneGeometry(w, h),
        new THREE.MeshBasicMaterial({map: shadowTex, transparent: true, opacity, depthWrite: false})
      );
      return m;
    }

    function loadTextureImage(url, onReady) {
      if (!url) return null;
      const im = new Image();
      im.src = url;
      const p = im.decode().then(() => { if (onReady) onReady(im); }).catch(() => {});
      window.__glLoads.push(p);
      return im;
    }

    function projectBox(obj3d, halfW, halfH, camera) {
      camera.updateMatrixWorld(true);
      obj3d.updateMatrixWorld(true);
      const pts = [
        new THREE.Vector3(0, 0, 0),
        new THREE.Vector3(-halfW, -halfH, 0),
        new THREE.Vector3(halfW, -halfH, 0),
        new THREE.Vector3(halfW, halfH, 0),
        new THREE.Vector3(-halfW, halfH, 0),
      ].map(v => {
        obj3d.localToWorld(v);
        v.project(camera);
        return [(v.x * 0.5 + 0.5) * W, (-v.y * 0.5 + 0.5) * H];
      });
      const xs = pts.slice(1).map(q => q[0]), ys = pts.slice(1).map(q => q[1]);
      const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
      return {
        cx: clamp(pts[0][0], W * 0.08, W * 0.92),
        cy: clamp(pts[0][1], H * 0.08, H * 0.92),
        x: x0, y: y0, w: Math.max(24 * U, x1 - x0), h: Math.max(20 * U, y1 - y0),
        r: 16 * U,
      };
    }

    // Studio 3D Spatial Architectural Stage Background (#bg)
    function mountStageBg(bgRoot) {
      if (!bgRoot) return;
      const pal = readShotPalette(null);
      const satLow = (KF.T.blob_opacity ?? 0.15) < 0.10;
      const calm = (KF.T.energy ?? 0.015) < 0.007;
      const view = createView(bgRoot, 2);
      view.canvas.style.opacity = calm ? "0.26" : "0.44";

      const scene = new THREE.Scene();
      const bgHex = rgbToInt(pal.bg);
      scene.fog = new THREE.FogExp2(bgHex, 0.085);
      const camera = new THREE.PerspectiveCamera(44, W / H, 0.1, 60);
      addStudioLights(scene, satLow ? Object.assign({}, pal, {pri: [180, 188, 204], acc: [150, 158, 174]}) : pal, 0.85);

      // Receding perspective architectural grid floor (Loom / FRGMT studio spatial floor)
      const gridCol = rgbToInt(mixRgb(pal.bg, satLow ? pal.fg : pal.pri, pal.dark ? 0.24 : 0.15));
      const gridCenterCol = rgbToInt(mixRgb(pal.bg, satLow ? pal.fg : pal.pri, pal.dark ? 0.38 : 0.22));
      const grid = new THREE.GridHelper(28, 28, gridCenterCol, gridCol);
      grid.position.set(0, -2.55, -3.5);
      if (grid.material) {
        grid.material.transparent = true;
        grid.material.opacity = pal.dark ? 0.32 : 0.20;
      }
      scene.add(grid);

      // Sleek peripheral diagonal architectural bevels (FRGMT obsidian/studio rim planes at far horizon edges)
      const fins = [];
      const finSpecs = [
        [-6.4, 3.35, -5.6, 8.6, 2.4, 0.18, 0.22, -0.24],
        [6.6, -3.25, -5.2, 8.8, 2.5, -0.16, -0.22, -0.24],
      ];
      finSpecs.forEach((sp, idx) => {
        const fin = makeExtrudedSlab(sp[3], sp[4], 0.22, 0.24, 0.055, {
          color: rgbToInt(mixRgb(pal.bg, pal.chassis, 0.55)),
          metalness: pal.dark ? 0.62 : 0.12,
          roughness: pal.dark ? 0.24 : 0.38,
          clearcoat: 0.9,
        });
        fin.position.set(sp[0], sp[1], sp[2]);
        fin.rotation.set(sp[5], sp[6], sp[7]);
        scene.add(fin);
        fins.push({mesh: fin, baseY: sp[1], baseRx: sp[5], baseRy: sp[6], ph: idx * 1.6});
      });

      const driftK = clamp(KF.T.drift ?? 1, 0.35, 1.5);
      register({
        root: bgRoot,
        ctx: view.ctx,
        scene,
        camera,
        update(gt) {
          const cb = KF.camBus || {panX: 0, panY: 0, dollyZ: 0, roll: 0};
          const zLoop = ((cb.dollyZ * 0.55) % 2.0);
          camera.position.set(
            cb.panX * 0.55 + Math.sin(gt * 0.22) * 0.18 * driftK,
            0.25 + cb.panY * 0.42 + Math.cos(gt * 0.18) * 0.10 * driftK,
            5.4 - zLoop
          );
          camera.lookAt(cb.panX * 0.18, cb.panY * 0.15 - 0.25, -4.0);
          camera.rotation.z = cb.roll;
          grid.position.z = -3.5 + ((gt * 0.28 * driftK + cb.dollyZ * 0.45) % 1.0);
          fins.forEach(f => {
            f.mesh.position.y = f.baseY + Math.sin(gt * 0.45 + f.ph) * 0.09 * driftK;
            f.mesh.rotation.y = f.baseRy + Math.cos(gt * 0.32 + f.ph) * 0.05 * driftK;
          });
        },
      });
    }

    return {
      ok: true,
      envMap,
      createView,
      register,
      renderAll,
      roundedShape,
      makeExtrudedSlab,
      addStudioLights,
      makeShadowMesh,
      loadTextureImage,
      projectBox,
      mountStageBg,
    };
  })();

  KF.GL = GL;
  if (!GL.ok) return;

  // --- Helper: Draw High-DPI Grounded SaaS UI Canvas Texture ---
  function buildRichCardCanvas(w, h, pal, drawFn) {
    const cv = document.createElement("canvas");
    cv.width = w; cv.height = h;
    const ctx = cv.getContext("2d");
    const tex = new THREE.CanvasTexture(cv);
    tex.encoding = THREE.sRGBEncoding;
    tex.anisotropy = 4;
    const redraw = state => {
      ctx.clearRect(0, 0, w, h);
      drawFn(ctx, w, h, pal, state);
      tex.needsUpdate = true;
    };
    redraw({p: 0, active: false, sweep: -1});
    return {canvas: cv, tex, redraw};
  }

  function attachFrontPlane(slabMesh, w, h, depth, bevel, tex) {
    const pl = new THREE.Mesh(
      new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({map: tex, transparent: true})
    );
    pl.position.z = depth / 2 + bevel + 0.006;
    slabMesh.add(pl);
    return pl;
  }

  // =========================================================================
  // 1. ux_exploded_3d — Cinema 4D 4-Layer Z-Axis Exploded Extruded UI Stack
  // =========================================================================
  KF.SHOTS.ux_exploded_3d = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.6, c.dur || 3.4);
    const pal = readShotPalette(root);
    const stage = el("div", "cam d3-stage", root);
    const view = GL.createView(stage, 1);

    // Safe-zone typographic column (left on 16:9 / top on 9:16 & 1:1)
    const split = el("div", "d3-split", stage);
    const copy = el("div", "d3-copy", split);
    if (SQUARE) {
      split.style.flexDirection = "column";
      split.style.justifyContent = "flex-start";
      copy.style.maxWidth = "88%";
      copy.style.alignItems = "center";
      copy.style.textAlign = "center";
    }
    const wsName = String(p.workspace || (KF.B.product && KF.B.product.name) || "");
    if (wsName) {
      const kick = el("div", "d3-kicker", copy);
      el("i", "d3-kdot", kick);
      el("span", "", kick, esc(wsName));
      sub.fromTo(kick, {opacity: 0, y: 16 * U}, {opacity: 1, y: 0, duration: 0.45, ease: "kfOut"}, 0.04);
    }
    const titleEl = el("div", "d3-title", copy, esc(p.title || ""));
    sub.fromTo(titleEl, {opacity: 0, y: 24 * U}, {opacity: 1, y: 0, duration: 0.55, ease: "kfOut"}, 0.10);
    if (p.body && !SQUARE) {
      const subEl = el("div", "d3-sub", copy, esc(p.body));
      sub.fromTo(subEl, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.52, ease: "kfOut"}, 0.20);
    }

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, W / H, 0.1, 45);
    const lights = GL.addStudioLights(scene, pal, 1.08);

    // Null camera rig positioned right-of-center on 16:9, lower-center on 9:16/1:1
    const rigGroup = new THREE.Group();
    const offsetX = (PORTRAIT || SQUARE) ? 0.0 : 0.92;
    const offsetY = (PORTRAIT || SQUARE) ? -0.44 : -0.04;
    rigGroup.position.set(offsetX, offsetY, 0);
    scene.add(rigGroup);

    const floorShadow = GL.makeShadowMesh(4.9, 2.4, pal.dark ? 0.62 : 0.32);
    floorShadow.position.set(0, -1.55, -0.4);
    floorShadow.rotation.x = -Math.PI * 0.42;
    rigGroup.add(floorShadow);

    // Base Chassis Layer 0 (Z = 0)
    const baseW = 3.55, baseH = 2.22, baseD = 0.13, baseBev = 0.032;
    const baseSlab = GL.makeExtrudedSlab(baseW, baseH, baseD, 0.16, baseBev, {
      color: rgbToInt(pal.chassis),
      metalness: pal.dark ? 0.48 : 0.18,
      roughness: 0.22,
    });
    rigGroup.add(baseSlab);

    let loadedShotImg = null;
    const baseCard = buildRichCardCanvas(960, 600, pal, (ctx, cw, ch, pl, st) => {
      roundRect2D(ctx, 4, 4, cw - 8, ch - 8, 34);
      ctx.fillStyle = pl.dark ? "#0f131c" : "#f8fafd";
      ctx.fill();
      ctx.clip();
      // Window top bar
      ctx.fillStyle = pl.dark ? "#171c28" : "#eef1f7";
      ctx.fillRect(0, 0, cw, 56);
      ["#ff5f57", "#febc2e", "#28c840"].forEach((dc, di) => {
        ctx.fillStyle = dc;
        ctx.beginPath(); ctx.arc(34 + di * 22, 28, 6.5, 0, Math.PI * 2); ctx.fill();
      });
      ctx.fillStyle = rgbToCss(pl.fg, 0.55);
      ctx.font = "600 20px Inter, Pretendard, sans-serif";
      ctx.fillText(fitText2D(ctx, wsName, 360), 118, 35);

      if (loadedShotImg && loadedShotImg.naturalWidth > 0) {
        ctx.drawImage(loadedShotImg, 0, 56, cw, ch - 56);
        ctx.fillStyle = pl.dark ? "rgba(10,12,18,0.28)" : "rgba(255,255,255,0.14)";
        ctx.fillRect(0, 56, cw, ch - 56);
      } else {
        // Synthesized clean product workspace grid
        ctx.fillStyle = pl.dark ? "#141926" : "#ffffff";
        roundRect2D(ctx, 28, 82, 220, ch - 110, 18); ctx.fill();
        const steps = Array.isArray(p.steps) && p.steps.length ? p.steps : [{title: p.title || wsName}, {title: p.trigger || "Active"}];
        steps.slice(0, 4).forEach((it, idx) => {
          ctx.fillStyle = idx === 0 ? rgbToCss(pl.pri, 0.22) : rgbToCss(pl.fg, 0.06);
          roundRect2D(ctx, 44, 104 + idx * 62, 188, 46, 12); ctx.fill();
          ctx.fillStyle = rgbToCss(idx === 0 ? pl.pri : pl.fg, idx === 0 ? 1 : 0.72);
          ctx.font = "600 19px Pretendard, Inter, sans-serif";
          ctx.fillText(fitText2D(ctx, it.title || it.label || "", 158), 60, 133 + idx * 62);
        });
        // Main canvas skeleton panels
        roundRect2D(ctx, 272, 82, cw - 300, 210, 20);
        ctx.fillStyle = pl.dark ? "#151b28" : "#f1f4fa"; ctx.fill();
        roundRect2D(ctx, 272, 314, cw - 300, ch - 342, 20);
        ctx.fill();
      }
      // Moving diagonal softbox specular reflection across screen
      if (st.sweep > -0.6 && st.sweep < 1.6) {
        const sx = st.sweep * cw;
        const sg = ctx.createLinearGradient(sx - 180, 0, sx + 180, ch * 0.5);
        sg.addColorStop(0, "rgba(255,255,255,0)");
        sg.addColorStop(0.5, pl.dark ? "rgba(255,255,255,0.16)" : "rgba(255,255,255,0.38)");
        sg.addColorStop(1, "rgba(255,255,255,0)");
        ctx.fillStyle = sg;
        ctx.fillRect(0, 0, cw, ch);
      }
    });
    if (p.shot && p.shot.path) {
      GL.loadTextureImage(p.shot.path, im => {
        loadedShotImg = im;
        baseCard.redraw({p: 0, active: false, sweep: -1});
      });
    }
    attachFrontPlane(baseSlab, baseW - 0.14, baseH - 0.14, baseD, baseBev, baseCard.tex);

    // Layer 1 (Z -> +0.56): Live Telemetry / Curve Module (left-lower)
    const mod1W = 1.72, mod1H = 0.98, mod1D = 0.09, mod1Bev = 0.024;
    const mod1 = GL.makeExtrudedSlab(mod1W, mod1H, mod1D, 0.13, mod1Bev, {
      color: rgbToInt(pal.slab),
      metalness: pal.dark ? 0.35 : 0.10,
      roughness: 0.16,
    });
    mod1.position.set(-0.72, -0.34, 0.10);
    rigGroup.add(mod1);

    const stepsArr = Array.isArray(p.steps) && p.steps.length ? p.steps : [{title: p.title || "", meta: p.body || ""}];
    const mod1Card = buildRichCardCanvas(640, 368, pal, (ctx, cw, ch, pl, st) => {
      roundRect2D(ctx, 4, 4, cw - 8, ch - 8, 28);
      ctx.fillStyle = pl.dark ? "rgba(22,27,39,0.96)" : "rgba(255,255,255,0.98)";
      ctx.fill();
      ctx.lineWidth = 3;
      ctx.strokeStyle = rgbToCss(pl.pri, 0.45);
      ctx.stroke();

      ctx.fillStyle = rgbToCss(pl.fg, 0.62);
      ctx.font = "600 22px Pretendard, Inter, sans-serif";
      ctx.fillText(fitText2D(ctx, (stepsArr[1] && stepsArr[1].title) || wsName, cw - 68), 34, 54);

      // Animated sparkline area curve
      ctx.beginPath();
      const pts = [0.68, 0.56, 0.61, 0.44, 0.48, 0.28, 0.22];
      const n = pts.length;
      const plotW = (cw - 68) * clamp(0.35 + st.p * 0.65, 0.2, 1);
      for (let i = 0; i < n; i++) {
        const px = 34 + (i / (n - 1)) * plotW;
        const py = 100 + pts[i] * 195;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.strokeStyle = rgbToCss(pl.pri, 1);
      ctx.lineWidth = 6;
      ctx.lineCap = "round";
      ctx.stroke();
      ctx.lineTo(34 + plotW, 320);
      ctx.lineTo(34, 320);
      ctx.closePath();
      const ag = ctx.createLinearGradient(0, 110, 0, 320);
      ag.addColorStop(0, rgbToCss(pl.pri, 0.36));
      ag.addColorStop(1, rgbToCss(pl.pri, 0.0));
      ctx.fillStyle = ag;
      ctx.fill();
    });
    attachFrontPlane(mod1, mod1W - 0.08, mod1H - 0.08, mod1D, mod1Bev, mod1Card.tex);

    // Layer 2 (Z -> +1.08): Hero Interactive Feature Action Card (right-upper — clicked by #actor!)
    const mod2W = 1.82, mod2H = 1.04, mod2D = 0.10, mod2Bev = 0.026;
    const mod2 = GL.makeExtrudedSlab(mod2W, mod2H, mod2D, 0.14, mod2Bev, {
      color: rgbToInt(mixRgb(pal.slab, pal.pri, pal.dark ? 0.22 : 0.08)),
      metalness: pal.dark ? 0.38 : 0.12,
      roughness: 0.14,
      emissive: rgbToInt(pal.pri),
      emissiveIntensity: 0.08,
    });
    mod2.position.set(0.68, 0.24, 0.14);
    rigGroup.add(mod2);

    const trigLabel = String(p.trigger || p.label || p.title || "Activate");
    const mSpec = p.metric || null;
    const mod2Card = buildRichCardCanvas(680, 388, pal, (ctx, cw, ch, pl, st) => {
      roundRect2D(ctx, 4, 4, cw - 8, ch - 8, 30);
      ctx.fillStyle = pl.dark ? "#181e2d" : "#ffffff";
      ctx.fill();
      ctx.lineWidth = st.active ? 5 : 3;
      ctx.strokeStyle = st.active ? "#22c55e" : rgbToCss(pl.pri, 0.78);
      ctx.stroke();

      // Status pill top-right
      const badgeTxt = st.active ? (p.status_after || "ACTIVE") : (p.status_before || "READY");
      ctx.fillStyle = st.active ? "rgba(34,197,94,0.20)" : rgbToCss(pl.pri, 0.18);
      roundRect2D(ctx, 34, 30, 170, 46, 23); ctx.fill();
      ctx.fillStyle = st.active ? "#22c55e" : rgbToCss(pl.pri, 1);
      ctx.beginPath(); ctx.arc(58, 53, 7, 0, Math.PI * 2); ctx.fill();
      ctx.font = "700 21px Pretendard, Inter, sans-serif";
      ctx.fillText(fitText2D(ctx, badgeTxt, 120), 76, 60);

      // Metric or title
      ctx.fillStyle = rgbToCss(pl.fg, 0.98);
      if (mSpec && mSpec.value != null) {
        const val = (+mSpec.value * clamp(0.25 + st.p * 0.75, 0, 1));
        const dec = String(mSpec.value).includes(".") ? 1 : 0;
        ctx.font = "800 66px Inter, Pretendard, sans-serif";
        ctx.fillText(val.toFixed(dec) + (mSpec.suffix || ""), 34, 166);
      } else {
        ctx.font = "700 36px Pretendard, Inter, sans-serif";
        ctx.fillText(fitText2D(ctx, p.title || trigLabel, cw - 68), 34, 152);
      }

      // Interactive 3D CTA button bar inside card
      roundRect2D(ctx, 34, ch - 108, cw - 68, 72, 18);
      ctx.fillStyle = st.active ? "#16a34a" : rgbToCss(pl.pri, 1);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.font = "700 27px Pretendard, Inter, sans-serif";
      ctx.fillText(fitText2D(ctx, (st.active ? "✓ " : "⚡ ") + trigLabel, cw - 110), 60, ch - 63);
    });
    attachFrontPlane(mod2, mod2W - 0.08, mod2H - 0.08, mod2D, mod2Bev, mod2Card.tex);

    // Layer 3 (Z -> +1.46): Floating Pill Badge + Glowing 3D Schematic Leader Lines
    const pillW = 1.38, pillH = 0.44, pillD = 0.075, pillBev = 0.02;
    const pillMesh = GL.makeExtrudedSlab(pillW, pillH, pillD, 0.20, pillBev, {
      color: rgbToInt(pal.pri),
      metalness: 0.22,
      roughness: 0.18,
    });
    pillMesh.position.set(-0.92, 0.78, 0.18);
    rigGroup.add(pillMesh);

    const pillCard = buildRichCardCanvas(512, 164, pal, (ctx, cw, ch, pl, st) => {
      roundRect2D(ctx, 3, 3, cw - 6, ch - 6, 78);
      ctx.fillStyle = st.active ? "#16a34a" : rgbToCss(pl.pri, 1);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.font = "700 34px Pretendard, Inter, sans-serif";
      const txt = fitText2D(ctx, (stepsArr[0] && stepsArr[0].title) || wsName || trigLabel, cw - 72);
      ctx.fillText(txt, 38, 94);
    });
    attachFrontPlane(pillMesh, pillW - 0.06, pillH - 0.06, pillD, pillBev, pillCard.tex);

    // Glowing 3D schematic leader lines connecting Layer 0 sockets to exploded layers
    const lineMat = new THREE.LineBasicMaterial({color: rgbToInt(pal.pri), transparent: true, opacity: 0});
    const linePts = [
      new THREE.Vector3(-0.72, -0.34, 0.08), new THREE.Vector3(-0.72, -0.34, 0.62),
      new THREE.Vector3(0.68, 0.24, 0.08), new THREE.Vector3(0.68, 0.24, 1.12),
      new THREE.Vector3(-0.92, 0.78, 0.08), new THREE.Vector3(-0.92, 0.78, 1.48),
    ];
    const lineGeo = new THREE.BufferGeometry().setFromPoints(linePts);
    const leaderLines = new THREE.LineSegments(lineGeo, lineMat);
    rigGroup.add(leaderLines);

    // Animation state tweened deterministically on `sub`
    const st = {
      yaw: -0.46, pitch: 0.24, camZ: 6.45,
      explode: 0, press: 0, active: 0, prog: 0, sweep: -0.6, lineOp: 0,
    };

    const tUnzip = 0.24;
    const tClick = clamp(dur * 0.58, 0.78, dur - 0.45);
    const tSnap = Math.min(dur - 0.24, tClick + 0.34);

    // Compute exact projected 2D coordinates of mod2 at tClick BEFORE timeline runs
    const applyPose = s => {
      rigGroup.rotation.set(s.pitch, s.yaw, 0);
      camera.position.set(0, 0.08, s.camZ);
      camera.lookAt(offsetX * 0.25, offsetY * 0.25, 0.35 * s.explode);
      mod1.position.z = 0.10 + 0.52 * s.explode;
      mod2.position.z = 0.14 + 0.98 * s.explode - 0.20 * s.press;
      pillMesh.position.z = 0.18 + 1.32 * s.explode;
      // Update leader line Z endpoints
      const pos = lineGeo.attributes.position;
      pos.setZ(1, mod1.position.z - 0.04);
      pos.setZ(3, mod2.position.z - 0.05);
      pos.setZ(5, pillMesh.position.z - 0.04);
      pos.needsUpdate = true;
      lineMat.opacity = clamp(s.lineOp, 0, 0.85);
      mod2.material.emissiveIntensity = 0.08 + 0.42 * s.press + 0.18 * s.active;
      lights.key.position.x = 3.2 + Math.sin(s.yaw * 2.0) * 2.6;
    };

    // Project at tClick pose (explode = 1, yaw = -0.18, pitch = 0.12, camZ = 5.15)
    applyPose({yaw: -0.18, pitch: 0.12, camZ: 5.15, explode: 1, press: 0, active: 0, lineOp: 0.75});
    const hullBox = GL.projectBox(baseSlab, baseW * 0.52, baseH * 0.52, camera);
    const clickBox = GL.projectBox(mod2, mod2W * 0.48, mod2H * 0.48, camera);
    applyPose(st);

    c.shell(hullBox);
    if (c.actorActive) {
      c.way({x: clickBox.cx, y: clickBox.cy, box: clickBox, t: tClick, action: "click", cursor: "hand"});
    }

    // Camera orbit + dolly
    sub.fromTo(st, {yaw: -0.48, pitch: 0.25, camZ: 6.55}, {yaw: -0.18, pitch: 0.12, camZ: 5.15, duration: tClick, ease: "kfOut"}, 0);
    sub.to(st, {yaw: 0.06, pitch: 0.07, camZ: 4.72, duration: Math.max(0.25, dur - tClick), ease: "sine.inOut", immediateRender: false}, tClick);

    // 3-frame anticipation dip -> Z-axis exploded reveal -> spring snap-back after click
    sub.to(st, {explode: -0.06, duration: 0.08, ease: "power2.in", immediateRender: false}, Math.max(0.02, tUnzip - 0.08));
    sub.to(st, {explode: 1, lineOp: 0.78, duration: 0.62, ease: "back.out(1.55)", immediateRender: false}, tUnzip);
    sub.fromTo(st, {prog: 0, sweep: -0.5}, {prog: 1, sweep: 1.45, duration: Math.max(0.5, tClick - 0.1), ease: "power2.out"}, 0.15);
    c.ev(0.06, "whoosh", -5, 0.15);
    c.ev(tUnzip + 0.08, "pop", -8, -0.15);
    c.ev(tUnzip + 0.20, "pop", -8, 0.22);

    // Physical 3D Z-depression on click + snap-together alignment
    sub.to(st, {press: 1, active: 1, duration: 0.08, ease: "power2.in", immediateRender: false}, tClick);
    sub.to(st, {press: 0, duration: 0.22, ease: "back.out(2.0)", immediateRender: false}, tClick + 0.08);
    if (dur - tSnap > 0.22) {
      sub.to(st, {explode: 0.28, lineOp: 0.25, duration: Math.min(0.48, dur - tSnap - 0.04), ease: "back.inOut(1.3)", immediateRender: false}, tSnap);
    }
    c.ev(tClick + 0.10, "shimmer", -11, 0.2);

    let lastQuant = "";
    GL.register({
      root,
      ctx: view.ctx,
      scene,
      camera,
      update() {
        applyPose(st);
        const q = `${Math.round(st.prog * 25)}_${st.active > 0.5 ? 1 : 0}_${Math.round(st.sweep * 20)}`;
        if (q !== lastQuant) {
          lastQuant = q;
          const act = st.active > 0.5;
          baseCard.redraw({p: st.prog, active: act, sweep: st.sweep});
          mod1Card.redraw({p: st.prog, active: act, sweep: st.sweep});
          mod2Card.redraw({p: st.prog, active: act, sweep: st.sweep});
          pillCard.redraw({p: st.prog, active: act, sweep: st.sweep});
        }
      },
    });

    return sub;
  };

  // =========================================================================
  // 2. ux_tactile_3d — Macro 3D Tactile Extruded Switch / Hardware Keycap
  // =========================================================================
  KF.SHOTS.ux_tactile_3d = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.3, c.dur || 2.6);
    const pal = readShotPalette(root);
    const stage = el("div", "cam d3-stage", root);
    const view = GL.createView(stage, 1);

    const topBand = el("div", "d3-topband", stage);
    const pair = el("div", "d3-tpair", topBand);
    const leadEl = el("span", "d3-tword", pair, esc(p.lead || ""));
    const tailEl = el("span", "d3-tword is-tail", pair, esc(p.tail || ""));
    sub.fromTo([leadEl, tailEl], {opacity: 0, y: 22 * U}, {opacity: (i) => (i === 0 ? 1 : 0.42), y: 0, duration: 0.48, stagger: 0.08, ease: "kfOut"}, 0.04);

    let subEl = null;
    if (p.sub) {
      const botBand = el("div", "d3-botband", stage);
      subEl = el("div", "d3-sub", botBand, esc(p.sub));
      gsap.set(subEl, {opacity: 0});
    }

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(34, W / H, 0.1, 40);
    const lights = GL.addStudioLights(scene, pal, 1.18);

    const rig = new THREE.Group();
    rig.position.set(0, -0.14, 0);
    scene.add(rig);

    const shadow = GL.makeShadowMesh(4.4, 2.3, pal.dark ? 0.65 : 0.34);
    shadow.position.set(0, -0.98, -0.35);
    shadow.rotation.x = -Math.PI * 0.38;
    rig.add(shadow);

    // Outer beveled switch housing well (contrasted cleanly in both dark and light polarities)
    const houseW = 3.05, houseH = 1.44, houseD = 0.28, houseBev = 0.055;
    const housing = GL.makeExtrudedSlab(houseW, houseH, houseD, 0.70, houseBev, {
      color: rgbToInt(pal.dark ? pal.chassis : [196, 204, 218]),
      metalness: pal.dark ? 0.52 : 0.24,
      roughness: 0.20,
      clearcoat: 1.0,
    });
    rig.add(housing);

    // Inner glowing LED track bed
    const trackShape = GL.roundedShape(2.64, 1.04, 0.50);
    const trackMat = new THREE.MeshStandardMaterial({
      color: rgbToInt(pal.dark ? [18, 22, 32] : [168, 178, 196]),
      emissive: rgbToInt(pal.pri),
      emissiveIntensity: 0.08,
      roughness: 0.32,
      metalness: 0.15,
    });
    const trackMesh = new THREE.Mesh(new THREE.ShapeGeometry(trackShape, 20), trackMat);
    trackMesh.position.z = houseD / 2 + houseBev + 0.004;
    rig.add(trackMesh);

    // Tactile 3D extruded sliding capsule actuator
    const knobW = 1.32, knobH = 1.02, knobD = 0.30, knobBev = 0.065;
    const knob = GL.makeExtrudedSlab(knobW, knobH, knobD, 0.48, knobBev, {
      color: pal.dark ? 0xf4f6fb : 0xffffff,
      metalness: 0.12,
      roughness: 0.08,
      clearcoat: 1.0,
      clearcoatRoughness: 0.05,
      emissive: rgbToInt(pal.pri),
      emissiveIntensity: 0.04,
    });
    knob.position.set(-0.66, 0, houseD / 2 + 0.16);
    rig.add(knob);

    // Glowing indicator pip carved onto the 3D actuator face
    const pipMat = new THREE.MeshBasicMaterial({color: rgbToInt(pal.pri)});
    const pip = new THREE.Mesh(new THREE.RingGeometry(0.11, 0.17, 32), pipMat);
    pip.position.set(0, 0, knobD / 2 + knobBev + 0.008);
    knob.add(pip);

    // Expanding 3D sonic shockwave ring on click (Apple Pay / Aslani style)
    const waveMat = new THREE.MeshBasicMaterial({color: rgbToInt(pal.pri), transparent: true, opacity: 0, side: THREE.DoubleSide});
    const waveRing = new THREE.Mesh(new THREE.RingGeometry(0.65, 0.76, 48), waveMat);
    waveRing.position.set(0, 0, houseD / 2 + 0.04);
    rig.add(waveRing);

    const camAspectScale = Math.max(1.0, 1.32 / Math.max(0.55, W / H));
    const st = {
      yaw: -0.34, pitch: 0.34, camZ: 5.65 * camAspectScale,
      knobX: -0.64, knobZ: houseD / 2 + 0.16,
      glow: 0, waveS: 0.6, waveOp: 0,
    };

    const tClick = clamp(dur * 0.44, 0.44, 1.05);

    const applyPose = s => {
      rig.rotation.set(s.pitch, s.yaw, -0.03 * Math.sin(s.yaw * 2));
      camera.position.set(0, 0.12, s.camZ);
      camera.lookAt(0, -0.10, 0);
      knob.position.set(s.knobX, 0, s.knobZ);
      trackMat.emissiveIntensity = 0.08 + 0.92 * s.glow;
      trackMat.color.setHex(rgbToInt(mixRgb(pal.dark ? [18, 22, 32] : [168, 178, 196], pal.pri, 0.72 * s.glow)));
      knob.material.emissiveIntensity = 0.03 + 0.22 * s.glow;
      waveRing.scale.setScalar(s.waveS);
      waveMat.opacity = clamp(s.waveOp, 0, 0.9);
      lights.rim1.intensity = (pal.dark ? 2.6 : 1.35) * (1 + 0.85 * s.glow);
    };

    // Project knob click position at tClick
    applyPose({yaw: -0.14, pitch: 0.20, camZ: 4.82 * camAspectScale, knobX: -0.64, knobZ: houseD / 2 + 0.16, glow: 0, waveS: 0.6, waveOp: 0});
    const hullBox = GL.projectBox(housing, houseW * 0.52, houseH * 0.52, camera);
    const knobBox = GL.projectBox(knob, knobW * 0.5, knobH * 0.5, camera);
    applyPose(st);

    c.shell(hullBox);
    if (c.actorActive) {
      c.way({x: knobBox.cx, y: knobBox.cy, box: hullBox, t: tClick, action: "click", cursor: "hand"});
    }

    // Sweeping macro camera orbit + dolly
    sub.fromTo(st, {yaw: -0.36, pitch: 0.36, camZ: 5.75 * camAspectScale}, {yaw: -0.14, pitch: 0.20, camZ: 4.82 * camAspectScale, duration: tClick, ease: "kfOut"}, 0);
    sub.to(st, {yaw: 0.12, pitch: 0.14, camZ: 4.48 * camAspectScale, duration: Math.max(0.25, dur - tClick), ease: "sine.inOut", immediateRender: false}, tClick);
    c.ev(0.05, "whoosh", -6, -0.1);

    // Physical Z-press -> high-energy spring slide across housing -> rebound + sonic shockwave
    const restZ = houseD / 2 + 0.16;
    sub.to(st, {knobZ: restZ - 0.14, duration: 0.075, ease: "power2.in", immediateRender: false}, tClick);
    sub.to(st, {knobX: 0.64, glow: 1, duration: 0.34, ease: "back.out(2.05)", immediateRender: false}, tClick + 0.04);
    sub.to(st, {knobZ: restZ + 0.02, duration: 0.22, ease: "back.out(2.2)", immediateRender: false}, tClick + 0.09);
    sub.fromTo(st, {waveS: 0.55, waveOp: 0.88}, {waveS: 2.65, waveOp: 0, duration: 0.62, ease: "power2.out", immediateRender: false}, tClick + 0.05);
    c.ev(tClick + 0.08, "pop", -5, 0.15);
    c.ev(tClick + 0.14, "shimmer", -11, 0.2);

    if (subEl) {
      sub.fromTo(subEl, {opacity: 0, y: 16 * U}, {opacity: 1, y: 0, duration: 0.44, ease: "kfOut", immediateRender: false}, tClick + 0.14);
    }

    after.push(() => {
      const on = st.glow > 0.45;
      tailEl.classList.toggle("is-on", on);
      tailEl.style.opacity = on ? "1" : "0.42";
    });

    GL.register({
      root,
      ctx: view.ctx,
      scene,
      camera,
      update() { applyPose(st); },
    });

    return sub;
  };

  // =========================================================================
  // 3. ux_carousel_3d — 3D Cylindrical Spatial Screen Arc / Slot Drum
  // =========================================================================
  KF.SHOTS.ux_carousel_3d = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.6, c.dur || 3.2);
    const pal = readShotPalette(root);
    const stage = el("div", "cam d3-stage", root);
    const view = GL.createView(stage, 1);

    const topBand = el("div", "d3-topband", stage);
    if (p.kicker || (KF.B.product && KF.B.product.name)) {
      const kick = el("div", "d3-kicker", topBand);
      el("i", "d3-kdot", kick);
      el("span", "", kick, esc(p.kicker || KF.B.product.name));
      sub.fromTo(kick, {opacity: 0, y: 14 * U}, {opacity: 1, y: 0, duration: 0.42, ease: "kfOut"}, 0.03);
    }
    if (p.title) {
      const ttl = el("div", "d3-title", topBand, esc(p.title));
      sub.fromTo(ttl, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.50, ease: "kfOut"}, 0.08);
    }

    const rawItems = Array.isArray(p.items) && p.items.length
      ? p.items
      : [{title: p.title || "Workflow", body: p.body || ""}];
    const items = [];
    for (let k = 0; k < 5; k++) items.push(rawItems[k % rawItems.length]);
    const heroIdx = 2; // middle item settles dead-center at angle = 0

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(rgbToInt(pal.bg), 0.095);
    const camera = new THREE.PerspectiveCamera(38, W / H, 0.1, 45);
    GL.addStudioLights(scene, pal, 1.12);

    const drumVertical = PORTRAIT;
    const radius = drumVertical ? 2.35 : 3.45;
    const stepAng = drumVertical ? 0.52 : 0.62;
    const cardW = drumVertical ? 2.55 : 2.38;
    const cardH = drumVertical ? 1.32 : 1.48;
    const cardD = 0.11, cardBev = 0.028;

    const ringGroup = new THREE.Group();
    ringGroup.position.set(0, drumVertical ? -0.34 : -0.30, -radius + 0.65);
    scene.add(ringGroup);

    const floorShadow = GL.makeShadowMesh(5.2, 2.2, pal.dark ? 0.55 : 0.28);
    floorShadow.position.set(0, -1.65, 0.4);
    floorShadow.rotation.x = -Math.PI * 0.44;
    scene.add(floorShadow);

    const cardObjs = items.map((it, idx) => {
      const isHero = idx === heroIdx;
      const slab = GL.makeExtrudedSlab(cardW, cardH, cardD, 0.15, cardBev, {
        color: rgbToInt(isHero ? mixRgb(pal.slab, pal.pri, pal.dark ? 0.18 : 0.06) : pal.chassis),
        metalness: pal.dark ? 0.42 : 0.14,
        roughness: 0.18,
        emissive: rgbToInt(pal.pri),
        emissiveIntensity: isHero ? 0.10 : 0.0,
      });

      const ang = (idx - heroIdx) * stepAng;
      if (drumVertical) {
        slab.position.set(0, -Math.sin(ang) * radius, Math.cos(ang) * radius);
        slab.rotation.x = ang;
      } else {
        slab.position.set(Math.sin(ang) * radius, 0, Math.cos(ang) * radius);
        slab.rotation.y = ang;
      }
      ringGroup.add(slab);

      const cc = buildRichCardCanvas(768, 460, pal, (ctx, cw, ch, pl, st) => {
        roundRect2D(ctx, 4, 4, cw - 8, ch - 8, 32);
        ctx.fillStyle = pl.dark ? "#131824" : "#ffffff";
        ctx.fill();
        ctx.lineWidth = (isHero && st.active) ? 6 : (isHero ? 4 : 2);
        ctx.strokeStyle = (isHero && st.active) ? "#22c55e" : rgbToCss(pl.pri, isHero ? 0.85 : 0.30);
        ctx.stroke();

        // Top badge circle + index tag
        ctx.fillStyle = rgbToCss(pl.pri, isHero ? 1 : 0.28);
        roundRect2D(ctx, 38, 36, 72, 72, 20); ctx.fill();
        ctx.fillStyle = "#ffffff";
        ctx.font = "800 30px Inter, Pretendard, sans-serif";
        ctx.fillText(`0${(idx % rawItems.length) + 1}`, 54, 83);

        if (isHero) {
          ctx.fillStyle = st.active ? "rgba(34,197,94,0.20)" : rgbToCss(pl.pri, 0.18);
          roundRect2D(ctx, cw - 196, 44, 156, 48, 24); ctx.fill();
          ctx.fillStyle = st.active ? "#22c55e" : rgbToCss(pl.pri, 1);
          ctx.font = "700 22px Pretendard, Inter, sans-serif";
          ctx.fillText(st.active ? "● ACTIVE" : "● FOCUS", cw - 172, 76);
        }

        // Feature title & supporting body
        ctx.fillStyle = rgbToCss(pl.fg, 0.98);
        ctx.font = "700 42px Pretendard, Inter, sans-serif";
        ctx.fillText(fitText2D(ctx, it.title || "", cw - 76), 38, 184);

        if (it.body) {
          ctx.fillStyle = rgbToCss(pl.fg, 0.62);
          ctx.font = "500 27px Pretendard, Inter, sans-serif";
          ctx.fillText(fitText2D(ctx, it.body, cw - 76), 38, 238);
        }

        // Interactive live meter bar at bottom
        roundRect2D(ctx, 38, ch - 86, cw - 76, 22, 11);
        ctx.fillStyle = rgbToCss(pl.fg, 0.10); ctx.fill();
        const fillW = Math.max(40, (cw - 76) * (isHero ? clamp(0.45 + st.p * 0.50, 0.3, 0.96) : 0.52));
        roundRect2D(ctx, 38, ch - 86, fillW, 22, 11);
        ctx.fillStyle = (isHero && st.active) ? "#22c55e" : rgbToCss(pl.pri, isHero ? 1 : 0.55);
        ctx.fill();
      });
      attachFrontPlane(slab, cardW - 0.10, cardH - 0.10, cardD, cardBev, cc.tex);
      return {slab, cc, isHero, baseAng: ang};
    });

    const heroObj = cardObjs[heroIdx];
    const st = {spin: -1.28, camZ: 5.55, pitch: 0.10, popZ: 0, active: 0, prog: 0};
    const tSettle = clamp(dur * 0.46, 0.62, 1.25);
    const tClick = clamp(dur * 0.68, tSettle + 0.16, dur - 0.24);

    const applyPose = s => {
      if (drumVertical) {
        ringGroup.rotation.set(-s.spin, 0.12 * Math.sin(s.spin), 0);
      } else {
        ringGroup.rotation.set(s.pitch, -s.spin, 0);
      }
      camera.position.set(0, 0.06, s.camZ);
      camera.lookAt(0, drumVertical ? -0.32 : -0.26, 0.4);
      const baseHeroZ = Math.cos(0) * radius;
      heroObj.slab.position.z = baseHeroZ + s.popZ;
      heroObj.slab.material.emissiveIntensity = 0.10 + 0.36 * s.active;
    };

    applyPose({spin: 0, camZ: 4.92, pitch: 0.06, popZ: 0, active: 0, prog: 1});
    const heroBox = GL.projectBox(heroObj.slab, cardW * 0.48, cardH * 0.48, camera);
    applyPose(st);

    c.shell(heroBox);
    if (c.actorActive) {
      c.way({x: heroBox.cx, y: heroBox.cy, box: heroBox, t: tClick, action: "click", cursor: "hand"});
    }

    // High-momentum cylindrical spin -> exponential settle onto hero card
    sub.fromTo(st, {spin: -1.32, camZ: 5.65, pitch: 0.15}, {spin: 0, camZ: 4.92, pitch: 0.06, duration: tSettle, ease: "expo.out"}, 0);
    sub.fromTo(st, {prog: 0}, {prog: 1, duration: tClick, ease: "power2.out"}, 0.15);
    c.ev(0.04, "whoosh", -5, -0.25);
    c.ev(tSettle * 0.35, "tick", -11, -0.1);
    c.ev(tSettle * 0.68, "tick", -10, 0.05);

    // Click -> hero 3D card pops forward in Z-space toward the camera
    sub.to(st, {popZ: -0.12, duration: 0.07, ease: "power2.in", immediateRender: false}, tClick);
    sub.to(st, {popZ: 0.34, active: 1, camZ: 4.55, duration: Math.max(0.22, dur - tClick - 0.07), ease: "back.out(1.7)", immediateRender: false}, tClick + 0.07);
    c.ev(tClick + 0.08, "pop", -6, 0);

    let lastQ = "";
    GL.register({
      root,
      ctx: view.ctx,
      scene,
      camera,
      update() {
        applyPose(st);
        const q = `${Math.round(st.prog * 20)}_${st.active > 0.5 ? 1 : 0}`;
        if (q !== lastQ) {
          lastQ = q;
          heroObj.cc.redraw({p: st.prog, active: st.active > 0.5});
        }
      },
    });

    return sub;
  };

  // =========================================================================
  // 4. Upgraded True 3D `device3d` — Extruded Anodized Laptop on Null Rig
  // =========================================================================
  KF.SHOTS.device3d = (root, p, c) => {
    if (!GL.ok) return fallbackDevice3d(root, p, c);
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.4, c.dur || 3.0);
    const pal = readShotPalette(root);
    const stage = el("div", "cam d3-stage", root);
    const view = GL.createView(stage, 1);

    const headline = p.title || p.headline || "";
    let ws = null;
    if (headline) {
      const topBand = el("div", "d3-topband", stage);
      ws = KF.words(topBand, headline, "d3-title", p.highlight);
      KF.revealWords(sub, ws, 0.08, {dur: 0.65});
    }

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, W / H, 0.1, 45);
    GL.addStudioLights(scene, pal, 1.15);

    const laptop = new THREE.Group();
    laptop.position.set(0, headline ? -0.42 : -0.22, 0);
    scene.add(laptop);

    const shadow = GL.makeShadowMesh(5.2, 2.8, pal.dark ? 0.68 : 0.36);
    shadow.position.set(0, -1.06, 0.1);
    shadow.rotation.x = -Math.PI * 0.46;
    laptop.add(shadow);

    // Anodized aluminum keyboard deck base (extruded horizontal slab)
    const baseW = 3.85, baseDepth = 2.48, baseThick = 0.09, baseBev = 0.024;
    const deck = GL.makeExtrudedSlab(baseW, baseDepth, baseThick, 0.14, baseBev, {
      color: pal.dark ? 0x2a2f3d : 0xd5dae4,
      metalness: 0.68,
      roughness: 0.24,
      clearcoat: 0.6,
    });
    deck.rotation.x = Math.PI / 2;
    deck.position.set(0, -0.96, 0.18);
    laptop.add(deck);

    // Recessed dark keyboard well + trackpad on deck top
    const keyWell = new THREE.Mesh(
      new THREE.PlaneGeometry(baseW * 0.84, baseDepth * 0.48),
      new THREE.MeshStandardMaterial({color: 0x12141b, roughness: 0.65, metalness: 0.2})
    );
    keyWell.rotation.x = -Math.PI / 2;
    keyWell.position.set(0, -0.96 + baseThick / 2 + baseBev + 0.006, -0.10);
    laptop.add(keyWell);

    // Lid hinge pivot at back edge of deck
    const hinge = new THREE.Group();
    hinge.position.set(0, -0.94, -baseDepth / 2 + 0.18);
    laptop.add(hinge);

    const lidW = 3.82, lidH = 2.38, lidThick = 0.08, lidBev = 0.022;
    const lid = GL.makeExtrudedSlab(lidW, lidH, lidThick, 0.14, lidBev, {
      color: pal.dark ? 0x1b1f2a : 0xc8ceda,
      metalness: 0.62,
      roughness: 0.22,
      clearcoat: 0.88,
    });
    lid.position.set(0, lidH / 2, 0);
    hinge.add(lid);

    // Live screen texture (user screenshot + softbox specular sweep)
    const shot = (p && p.shot && p.shot.path) ? p.shot : {path: ""};
    let screenImg = null;
    const scrCard = buildRichCardCanvas(1024, 640, pal, (ctx, cw, ch, pl, st) => {
      ctx.fillStyle = "#0b0d13";
      ctx.fillRect(0, 0, cw, ch);
      if (screenImg && screenImg.naturalWidth > 0) {
        ctx.drawImage(screenImg, 12, 12, cw - 24, ch - 24);
      } else {
        ctx.fillStyle = "#121723";
        ctx.fillRect(12, 12, cw - 24, ch - 24);
        ctx.fillStyle = rgbToCss(pl.pri, 0.85);
        roundRect2D(ctx, 56, 64, 340, 22, 11); ctx.fill();
      }
      // Animated softbox glass reflection pass
      if (st.sweep > -0.5 && st.sweep < 1.5) {
        const sx = st.sweep * cw;
        const sg = ctx.createLinearGradient(sx - 220, 0, sx + 220, ch * 0.65);
        sg.addColorStop(0, "rgba(255,255,255,0)");
        sg.addColorStop(0.5, "rgba(255,255,255,0.28)");
        sg.addColorStop(1, "rgba(255,255,255,0)");
        ctx.fillStyle = sg;
        ctx.fillRect(12, 12, cw - 24, ch - 24);
      }
    });
    if (shot.path) {
      GL.loadTextureImage(shot.path, im => {
        screenImg = im;
        scrCard.redraw({sweep: -1});
      });
    }
    const scrPlane = attachFrontPlane(lid, lidW - 0.14, lidH - 0.14, lidThick, lidBev, scrCard.tex);

    const st = {yaw: -0.52, pitch: 0.24, camZ: 6.45, open: -0.42, sweep: -0.5};
    const moveDur = clamp(dur * 0.46, 0.9, 1.55);
    const tClick = clamp(dur * 0.72, 0.78, dur - 0.22);

    const applyPose = s => {
      laptop.rotation.set(s.pitch, s.yaw, 0);
      hinge.rotation.x = s.open; // -0.14 rad = ~98 deg open angle
      camera.position.set(0, 0.12, s.camZ);
      camera.lookAt(0, headline ? -0.28 : -0.08, 0);
    };

    applyPose({yaw: -0.20, pitch: 0.11, camZ: 5.15, open: -0.13, sweep: 1.5});
    const scrBox = GL.projectBox(scrPlane, (lidW - 0.14) * 0.48, (lidH - 0.14) * 0.48, camera);
    applyPose(st);

    c.shell(scrBox);
    if (c.actorActive) {
      c.way({
        x: scrBox.x + scrBox.w * 0.62,
        y: scrBox.y + scrBox.h * 0.46,
        box: scrBox,
        t: tClick,
        action: "click",
        cursor: "hand",
      });
    }

    sub.fromTo(st, {yaw: -0.54, pitch: 0.25, camZ: 6.5, open: -0.56},
      {yaw: -0.22, pitch: 0.12, camZ: 5.2, open: -0.13, duration: moveDur, ease: "kfOut"}, 0.03);
    if (dur - moveDur > 0.25) {
      sub.to(st, {yaw: -0.12, pitch: 0.09, camZ: 4.92, duration: dur - moveDur - 0.05, ease: "sine.inOut", immediateRender: false}, moveDur + 0.03);
    }
    sub.fromTo(st, {sweep: -0.45}, {sweep: 1.45, duration: 1.05, ease: "power2.inOut"}, 0.58);
    c.ev(0.06, "whoosh", -4, -0.2);
    c.ev(0.66, "shimmer", -12, 0.1);
    if (c.exit && ws) KF.hideWords(sub, ws, dur - 0.36);

    let lastSw = -999;
    GL.register({
      root,
      ctx: view.ctx,
      scene,
      camera,
      update() {
        applyPose(st);
        const q = Math.round(st.sweep * 40);
        if (q !== lastSw) {
          lastSw = q;
          scrCard.redraw({sweep: st.sweep});
        }
      },
    });

    return sub;
  };

  // =========================================================================
  // 5. Upgraded True 3D `orbs` — Physical Glass/Clearcoat Spheres + Kinetic Wave
  // =========================================================================
  KF.SHOTS.orbs = (root, p, c) => {
    if (!GL.ok) return fallbackOrbs(root, p, c);
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.4, c.dur || 3.2);
    const pal = readShotPalette(root);
    const stage = el("div", "cam d3-stage", root);
    const view = GL.createView(stage, 1);

    const text = p.text == null ? "" : String(p.text);
    let ws = null;
    if (text) {
      const textWrap = el("div", "d3-center-type", stage);
      ws = KF.words(textWrap, text, "d3-orb-line", p.highlight);
      const len = Math.max(1, text.replace(/\s+/g, " ").length);
      const base = len <= 8 ? 132 : len <= 14 ? 108 : len <= 22 ? 88 : len <= 32 ? 74 : 62;
      ws.box.style.fontSize = KF.px(PORTRAIT ? base * 0.76 : base);
      KF.revealWords(sub, ws, 0.10, {dur: 0.80, stagger: 0.06});
      c.ev(0.08, "shimmer", -12, 0.1);
    }
    c.ev(0.02, "whoosh", -8, -0.15);

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(rgbToInt(pal.bg), 0.075);
    const camera = new THREE.PerspectiveCamera(40, W / H, 0.1, 45);
    GL.addStudioLights(scene, pal, 1.2);

    // 3D Kinetic Wave Array of Beveled Tiles on the lower floor (Vishy_Visuals f448 style)
    const tileMat = new THREE.MeshPhysicalMaterial({
      color: rgbToInt(pal.chassis),
      metalness: pal.dark ? 0.58 : 0.20,
      roughness: 0.22,
      clearcoat: 0.88,
      envMap: GL.envMap,
    });
    const tileGeo = new THREE.ExtrudeGeometry(GL.roundedShape(0.62, 0.62, 0.12), {
      depth: 0.12, bevelEnabled: true, bevelThickness: 0.025, bevelSize: 0.025, bevelSegments: 3,
    });
    tileGeo.rotateX(Math.PI / 2);
    const tiles = [];
    for (let gx = -3; gx <= 3; gx++) {
      for (let gz = 0; gz < 4; gz++) {
        const tm = new THREE.Mesh(tileGeo, tileMat);
        tm.position.set(gx * 0.76, -1.75, -0.4 - gz * 0.78);
        scene.add(tm);
        tiles.push({m: tm, gx, gz});
      }
    }

    // Physical clearcoat 3D spheres + brand-lit sculptural torus ring
    const sphMat = new THREE.MeshPhysicalMaterial({
      color: rgbToInt(pal.pri),
      metalness: 0.18,
      roughness: 0.06,
      clearcoat: 1.0,
      clearcoatRoughness: 0.04,
      reflectivity: 1.0,
      envMap: GL.envMap,
      envMapIntensity: 1.45,
    });
    const torusMat = new THREE.MeshPhysicalMaterial({
      color: rgbToInt(mixRgb(pal.acc, [255, 255, 255], 0.25)),
      metalness: 0.35,
      roughness: 0.12,
      clearcoat: 1.0,
      envMap: GL.envMap,
      emissive: rgbToInt(pal.pri),
      emissiveIntensity: 0.12,
    });
    const torus = new THREE.Mesh(new THREE.TorusGeometry(1.18, 0.075, 24, 72), torusMat);
    torus.position.set(0, 0.08, -1.25);
    scene.add(torus);

    const orbSpecs = [
      [-1.85, 0.78, -0.6, 0.44, 0.0],
      [1.92, 0.66, -0.9, 0.52, 1.3],
      [-1.45, -0.78, 0.2, 0.34, 2.5],
      [1.55, -0.72, 0.35, 0.38, 3.8],
      [0.0, 1.15, -1.6, 0.30, 5.0],
    ];
    const count = clamp(Math.round(+p.count || 5), 3, 5);
    const spheres = orbSpecs.slice(0, count).map((sp, idx) => {
      const m = new THREE.Mesh(new THREE.SphereGeometry(sp[3], 40, 32), sphMat);
      m.position.set(sp[0], sp[1], sp[2]);
      scene.add(m);
      return {m, x0: sp[0], y0: sp[1], z0: sp[2], ph: sp[4], idx};
    });

    const st = {t: 0, enter: 0, camX: 0, camZ: 5.5};
    sub.fromTo(st, {enter: 0}, {enter: 1, duration: 0.85, ease: "back.out(1.4)"}, 0.02);
    sub.fromTo(st, {t: 0, camX: -0.26, camZ: 5.75}, {t: dur, camX: 0.26, camZ: 5.05, duration: dur, ease: "sine.inOut"}, 0);

    if (c.exit && ws) KF.hideWords(sub, ws, dur - 0.36);

    GL.register({
      root,
      ctx: view.ctx,
      scene,
      camera,
      update() {
        camera.position.set(st.camX, 0.16, st.camZ);
        camera.lookAt(0, -0.10, -0.8);
        torus.rotation.set(0.55 + st.t * 0.22, st.t * 0.35, 0.25);
        torus.scale.setScalar(Math.max(0.01, st.enter));
        spheres.forEach(s => {
          s.m.scale.setScalar(Math.max(0.01, st.enter));
          s.m.position.set(
            s.x0 + Math.sin(st.t * 0.85 + s.ph) * 0.16,
            s.y0 + Math.cos(st.t * 0.72 + s.ph) * 0.14,
            s.z0 + Math.sin(st.t * 0.6 + s.ph) * 0.12
          );
        });
        tiles.forEach(tlObj => {
          const wave = Math.sin(st.t * 2.1 - tlObj.gx * 0.55 - tlObj.gz * 0.65);
          tlObj.m.position.y = -1.78 + wave * 0.13;
          tlObj.m.rotation.z = wave * 0.08;
        });
      },
    });

    return sub;
  };
})();
