// shots_space.js — space-field templates (orbs, network), registered before KF.build().
// Same contract as shots_more.js: (root, p, c) => GSAP sub-timeline, animated only on the returned
// timeline so it is deterministic under __seek(); state-driven layout runs in KF.after callbacks;
// sound cues go through c.ev(localTime, kind, gain_db, pan).
(function () {
  const KF = window.KF;
  if (!KF) return;
  const {el, esc, U, W, H, PORTRAIT, after} = KF;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  // deterministic pseudo-random: the sphere field must be identical on every render and every seek
  const rng = seed => () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296;

  const css = `
/* ---- shared space field ---- */
.s-space,.s-net{position:absolute;inset:0;overflow:hidden}
.s-orb-glow{position:absolute;left:50%;top:50%;width:86%;height:74%;transform:translate(-50%,-50%);
  background:radial-gradient(ellipse at 50% 50%,color-mix(in srgb,var(--primary) 34%,transparent) 0%,transparent 64%);
  filter:blur(calc(70px*var(--U)));opacity:.42;pointer-events:none}
.s-orb-textwrap{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
  padding:0 8%;z-index:4;will-change:transform;transform-origin:50% 50%}
.s-orb-line{font-family:var(--fh);font-weight:var(--hw);letter-spacing:-.03em;line-height:1.04;
  color:var(--fg);text-align:center;max-width:100%}
.s-orb-line .hl{font-style:italic;color:var(--primary);font-weight:500}
/* glossy sphere: radial body, specular sheen, inner shadow, contact shadow, backdrop-blur halo */
.s-wrap{position:absolute;left:0;top:0;will-change:transform,filter}
.s-body{position:relative;width:100%;height:100%;border-radius:50%;overflow:hidden;
  background:
    radial-gradient(circle at 31% 26%,rgba(255,255,255,.96) 0%,rgba(255,255,255,.55) 5%,rgba(255,255,255,.14) 15%,transparent 33%),
    radial-gradient(circle at 68% 82%,rgba(0,0,0,.34) 0%,transparent 40%),
    radial-gradient(circle at 40% 34%,var(--sph-hi) 0%,var(--sph-mid) 38%,var(--sph-lo) 74%,var(--sph-edge) 100%);
  box-shadow:inset calc(-16px*var(--U)) calc(-22px*var(--U)) calc(46px*var(--U)) rgba(0,0,0,.35),
    inset calc(10px*var(--U)) calc(12px*var(--U)) calc(26px*var(--U)) rgba(255,255,255,.28),
    0 calc(28px*var(--U)) calc(64px*var(--U)) rgba(0,0,0,.24)}
.s-body::after{content:"";position:absolute;inset:0;border-radius:50%;mix-blend-mode:screen;
  background:radial-gradient(circle at 70% 76%,rgba(255,255,255,.34) 0%,transparent 30%),
    radial-gradient(circle at 20% 60%,rgba(255,255,255,.10) 0%,transparent 38%)}
.s-sheen{position:absolute;left:17%;top:11%;width:36%;height:23%;border-radius:50%;
  background:radial-gradient(ellipse at center,rgba(255,255,255,.92) 0%,rgba(255,255,255,.28) 46%,transparent 72%);
  filter:blur(calc(6px*var(--U)));transform:rotate(-16deg)}
.s-shadow{position:absolute;left:6%;top:74%;width:88%;height:34%;border-radius:50%;
  background:radial-gradient(ellipse at center,rgba(0,0,0,.42) 0%,rgba(0,0,0,.16) 46%,transparent 72%);
  filter:blur(calc(14px*var(--U)));pointer-events:none}
.s-halo{position:absolute;inset:-9%;border-radius:50%;pointer-events:none;
  backdrop-filter:blur(calc(5px*var(--U)));-webkit-backdrop-filter:blur(calc(5px*var(--U)));
  background:radial-gradient(circle,transparent 47%,color-mix(in srgb,var(--sph) 22%,transparent) 62%,transparent 84%);
  -webkit-mask:radial-gradient(circle,transparent 52%,#000 60%,#000 76%,transparent 88%);
  mask:radial-gradient(circle,transparent 52%,#000 60%,#000 76%,transparent 88%)}
/* ---- network ---- */
.s-net-glow{position:absolute;left:50%;top:50%;width:70%;height:56%;transform:translate(-50%,-50%);
  background:radial-gradient(ellipse at center,color-mix(in srgb,var(--primary) 30%,transparent) 0%,transparent 66%);
  filter:blur(calc(60px*var(--U)));opacity:.38}
.s-net-svg{position:absolute;inset:0;width:100%;height:100%;z-index:2}
.s-net-ghost{fill:none;stroke:var(--line);stroke-width:calc(1.2px*var(--U))}
.s-net-line{fill:none;stroke:var(--primary);stroke-width:calc(2.2px*var(--U));stroke-linecap:round;
  filter:drop-shadow(0 0 calc(6px*var(--U)) color-mix(in srgb,var(--primary) 70%,transparent))}
.s-net-dot{fill:var(--accent);filter:drop-shadow(0 0 calc(8px*var(--U)) var(--accent))}
.s-core{position:absolute;transform:translate(-50%,-50%);z-index:6;will-change:transform}
.s-core-in{display:flex;align-items:center;justify-content:center;white-space:nowrap;
  padding:calc(18px*var(--U)) calc(34px*var(--U));border-radius:999px;color:#fff;
  font-family:var(--fh);font-weight:var(--hw);letter-spacing:-.02em;
  background:radial-gradient(circle at 32% 22%,rgba(255,255,255,.55) 0%,transparent 38%),
    linear-gradient(140deg,color-mix(in srgb,var(--primary) 88%,#fff) 0%,color-mix(in srgb,var(--primary) 74%,#000) 100%);
  box-shadow:0 calc(22px*var(--U)) calc(52px*var(--U)) rgba(0,0,0,.32),
    inset 0 calc(2px*var(--U)) calc(3px*var(--U)) rgba(255,255,255,.45),
    inset 0 calc(-9px*var(--U)) calc(20px*var(--U)) rgba(0,0,0,.26)}
.s-core-ring{position:absolute;left:50%;top:50%;width:100%;height:100%;border-radius:999px;
  border:calc(2px*var(--U)) solid var(--primary);transform:translate(-50%,-50%);opacity:0;pointer-events:none}
.s-node{position:absolute;transform:translate(-50%,-50%);z-index:5;will-change:transform}
.s-node-in{display:flex;align-items:center;gap:.5em;white-space:nowrap;
  padding:calc(13px*var(--U)) calc(22px*var(--U));border-radius:999px;
  background:var(--surface);color:var(--ink);border:1px solid var(--line);
  box-shadow:0 calc(14px*var(--U)) calc(34px*var(--U)) rgba(0,0,0,.22);
  font-family:var(--fh);font-weight:600;letter-spacing:-.01em;transform-origin:50% 50%}
.s-node-dot{width:.5em;height:.5em;border-radius:50%;background:var(--primary);
  box-shadow:0 0 calc(10px*var(--U)) var(--primary);flex:none}
.s-net-cap{position:absolute;left:50%;bottom:11%;transform:translateX(-50%);width:80%;text-align:center;z-index:6}
.s-net-cap-line{font-family:var(--fb);font-weight:500;letter-spacing:0;line-height:1.3;color:var(--muted);max-width:100%}
.s-net-cap-line .hl{color:var(--primary)}
`;
  const styleEl = document.createElement("style");
  styleEl.textContent = css;
  document.head.appendChild(styleEl);

  // GSAP does not render sets scheduled at exactly t=0 when the playhead starts there: a shot that
  // opens the board must show its section with a plain inline style or frame 0 renders blank.
  function showAtZero(root, c) { if (!c.t0) { root.style.opacity = "1"; root.style.visibility = "visible"; } }

  // ---- 1. orbs: a field of glossy spheres at different depths, one passing in front of the line ----------
  KF.SHOTS.orbs = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = c.dur || 3.4;
    const stage = el("div", "cam s-space", root);
    el("div", "s-orb-glow", stage);

    // text sits between the far and the near spheres: the front orb crosses it later
    const textCam = el("div", "s-orb-textwrap", stage);
    const text = p.text == null ? "" : String(p.text);
    let ws = null;
    if (text) {
      ws = KF.words(textCam, text, "s-orb-line", p.highlight);
      const len = Math.max(1, text.replace(/\s+/g, " ").length);
      const base = len <= 6 ? 170 : len <= 10 ? 148 : len <= 16 ? 124 : len <= 24 ? 100 : len <= 34 ? 84 : 72;
      ws.box.style.fontSize = KF.px(PORTRAIT ? base * 0.74 : base);
      KF.revealWords(sub, ws, 0.1, {dur: 0.85, stagger: 0.07});
      c.ev(0.08, "shimmer", -12, 0.1);
    }
    c.ev(0.02, "whoosh", -9, -0.15);

    const count = clamp(Math.round(+p.count || 5), 3, 7);
    const rnd = rng(20261209);
    const anchors = [[0.18, 0.30], [0.82, 0.24], [0.22, 0.74], [0.80, 0.70], [0.50, 0.12], [0.10, 0.52], [0.90, 0.50]];
    for (let i = anchors.length - 1; i > 0; i--) {   // deterministic shuffle: the field differs per count
      const j = Math.floor(rnd() * (i + 1));
      const t = anchors[i]; anchors[i] = anchors[j]; anchors[j] = t;
    }
    const list = [];
    for (let i = 0; i < count; i++) list.push({d: 0.14 + 0.84 * (count === 1 ? 0 : i / (count - 1)), anchor: anchors[i % anchors.length]});
    list.sort((a, b) => a.d - b.d);   // back to front: entrance and z-index read as a depth field

    const maxSize = Math.min(W, H) * 0.34;
    const spheres = list.map((s, i) => {
      const cross = !!text && i === list.length - 1;
      const size = Math.min((90 + 220 * s.d) * U * (cross ? 1.05 : 1), maxSize);
      const wrap = el("div", "s-wrap", stage);
      Object.assign(wrap.style, {width: size + "px", height: size + "px", zIndex: String(cross ? 10 : 1 + Math.round(s.d * 5))});
      const col = "var(--primary)";   // one hue, depth from size/blur (Researchly); a second hue read as a clash
      wrap.style.setProperty("--sph", col);
      wrap.style.setProperty("--sph-hi", `color-mix(in srgb, ${col} 30%, #fff)`);
      wrap.style.setProperty("--sph-mid", `color-mix(in srgb, ${col} 88%, #fff)`);
      wrap.style.setProperty("--sph-lo", `color-mix(in srgb, ${col} 72%, #000)`);
      wrap.style.setProperty("--sph-edge", `color-mix(in srgb, ${col} 42%, #000)`);
      // depth of field: far spheres are smaller, dimmer and blurred; the rim stays sharp
      const blur = Math.pow(1 - s.d, 2) * 7 * U;
      wrap.style.filter = blur > 0.25 ? `blur(${blur.toFixed(2)}px)` : "";
      wrap.style.opacity = (0.55 + 0.45 * s.d).toFixed(3);
      const halo = el("div", "s-halo", wrap);
      const shadow = el("div", "s-shadow", wrap);
      const body = el("div", "s-body", wrap);
      el("div", "s-sheen", body);
      const t0 = 0.04 + i * 0.09;
      sub.fromTo(body, {scale: s.d * 0.4, opacity: 0}, {scale: s.d, opacity: 1, duration: 0.95, ease: "back.out(1.4)"}, t0);
      sub.fromTo(shadow, {scale: 0.6, opacity: 0}, {scale: 1, opacity: 1, duration: 0.8, ease: "kfOut"}, t0 + 0.05);
      sub.fromTo(halo, {opacity: 0}, {opacity: 1, duration: 1.0, ease: "power1.out"}, t0);
      return {wrap, d: s.d, cross,
        x0: s.anchor[0], y0: cross ? 0.56 : s.anchor[1],
        ax: 0.012 + rnd() * 0.03, ay: 0.008 + rnd() * 0.02,
        w: 0.5 + rnd() * 0.6, ph: rnd() * Math.PI * 2, par: 0.25 + s.d * 1.1};
    });

    // camera glide: the near spheres travel further than the far ones (parallax), text least of all
    const cam = {x: 0, y: 0, pr: 0};
    sub.fromTo(cam, {x: 0, y: 0, pr: 0}, {x: -W * 0.018, y: H * 0.012, pr: 1, duration: dur, ease: "sine.inOut"}, 0);
    const st = {t: 0};
    sub.fromTo(st, {t: 0}, {t: dur, duration: dur, ease: "none"}, 0);
    after.push(() => {
      const t = st.t;
      spheres.forEach(s => {
        let x = (s.x0 + s.ax * Math.sin(t * s.w + s.ph)) * W + cam.x * s.par;
        let y = (s.y0 + s.ay * Math.cos(t * s.w * 0.83 + s.ph * 1.7)) * H + cam.y * s.par;
        if (s.cross) {   // one slow pass across the line, eased, sharp (nearest depth)
          const u = clamp((t - dur * 0.52) / (dur * 0.30), 0, 1), e = u * u * (3 - 2 * u);
          x = W * (0.16 + 0.68 * e);
          y = H * 0.56 + Math.sin(t * 0.6) * H * 0.01;
        }
        s.wrap.style.transform = `translate(-50%,-50%) translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`;
      });
      textCam.style.transform = `translate(${(cam.x * 0.4).toFixed(1)}px,${(cam.y * 0.4).toFixed(1)}px) scale(${(1 + 0.02 * cam.pr).toFixed(4)})`;
    });
    if (c.exit && ws) KF.hideWords(sub, ws, dur - 0.36);
    return sub;
  };

  // ---- 2. network: a centre node, labelled pills on an ellipse, curved links drawn on with travelling dots
  KF.SHOTS.network = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = c.dur || 3.6;
    const stage = el("div", "cam s-net", root);
    el("div", "s-net-glow", stage);
    const name = String(p.center || (KF.B.product && KF.B.product.name) || "Keepframe");
    const raw = (Array.isArray(p.nodes) ? p.nodes : []).map(String).map(s => s.trim()).filter(Boolean);
    const nodes = (raw.length ? raw : ["Students", "Staff", "Faculty", "Researchers"]).slice(0, 8);
    while (nodes.length < 3) nodes.push(["Students", "Staff", "Faculty"][nodes.length]);
    const n = nodes.length;
    const caption = p.caption == null ? "" : String(p.caption);
    const cx = W / 2, cy = H * (caption ? (PORTRAIT ? 0.45 : 0.43) : 0.5);

    const maxLen = Math.max(...nodes.map(s => s.length), 1);
    // pill type as large as the ellipse allows: shrink only when n wide labels would touch
    let nodeFsU = maxLen <= 8 ? 38 : maxLen <= 12 ? 34 : maxLen <= 15 ? 30 : 26;
    let estPill = maxLen * nodeFsU * U * 0.62 + 2 * 22 * U;
    let rx = clamp(W * 0.5 - estPill / 2 - W * 0.07, W * 0.19, W * (PORTRAIT ? 0.33 : 0.34));
    let ry = PORTRAIT ? H * (caption ? 0.235 : 0.25) : rx * 0.40;
    for (let k = 0; k < 5; k++) {
      const perim = Math.PI * (3 * (rx + ry) - Math.sqrt((3 * rx + ry) * (rx + 3 * ry)));
      if (estPill <= perim / n * 0.86 || nodeFsU <= 22) break;
      nodeFsU -= 2;
      estPill = maxLen * nodeFsU * U * 0.62 + 2 * 22 * U;
      rx = clamp(W * 0.5 - estPill / 2 - W * 0.07, W * 0.19, W * (PORTRAIT ? 0.33 : 0.34));
      ry = PORTRAIT ? H * (caption ? 0.235 : 0.25) : rx * 0.40;
    }

    // equal arc-length placement on the ellipse: pills stay evenly spaced however wide they are
    const STEPS = 720, per = [];
    let acc = 0, prev = [cx + rx, cy];
    for (let k = 0; k <= STEPS; k++) {
      const a = k / STEPS * Math.PI * 2, pt = [cx + rx * Math.cos(a), cy + ry * Math.sin(a)];
      if (k) acc += Math.hypot(pt[0] - prev[0], pt[1] - prev[1]);
      per.push(acc); prev = pt;
    }
    const total = acc || 1;
    const pointAt = u => {
      const target = (((u % 1) + 1) % 1) * total;
      let lo = 0, hi = STEPS;
      while (lo < hi) { const mid = (lo + hi) >> 1; if (per[mid] < target) lo = mid + 1; else hi = mid; }
      const k = Math.max(1, lo), seg = (per[k] - per[k - 1]) || 1, f = (target - per[k - 1]) / seg;
      const a0 = (k - 1) / STEPS * Math.PI * 2, a1 = k / STEPS * Math.PI * 2;
      return [cx + rx * Math.cos(a0 + (a1 - a0) * f), cy + ry * Math.sin(a0 + (a1 - a0) * f)];
    };

    const geo = [];
    let inner = `<svg width="100%" height="100%" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">`;
    nodes.forEach((lab, i) => {
      const u = 0.75 + 0.5 / n + i / n;   // half a step off the axes: no pill lands beside the centre pill
      let [x, y] = pointAt(u);
      const ang = Math.atan2(y - cy, x - cx);           // nudge alternate pills radially so neighbours never touch
      const off = (i % 2 ? 1 : -1) * 16 * U;
      x += Math.cos(ang) * off; y += Math.sin(ang) * off;
      const mx = (cx + x) / 2, my = (cy + y) / 2;
      const dx = x - cx, dy = y - cy, dist = Math.hypot(dx, dy) || 1;
      const bend = (i % 2 ? 1 : -1) * dist * 0.12;
      const d = `M ${cx.toFixed(1)} ${cy.toFixed(1)} Q ${(mx - dy / dist * bend).toFixed(1)} ${(my + dx / dist * bend).toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)}`;
      geo.push({x, y, d});
      inner += `<path class="s-net-ghost" d="${d}"/>`;
      inner += `<path class="s-net-line" d="${d}"/>`;
      inner += `<circle class="s-net-dot" r="${(5.5 * U).toFixed(1)}" cx="0" cy="0"/>`;
    });
    inner += `</svg>`;
    const svg = el("div", "s-net-svg", stage);
    svg.innerHTML = inner;

    // centre node: a glossy pill carrying the product name
    const core = el("div", "s-core", stage);
    Object.assign(core.style, {left: cx + "px", top: cy + "px"});
    const coreIn = el("div", "s-core-in", core);
    el("span", "", coreIn, esc(name));
    const cfsU = name.length <= 5 ? 46 : name.length <= 9 ? 40 : name.length <= 14 ? 34 : 29;
    coreIn.style.fontSize = KF.px(cfsU);
    const ring = el("i", "s-core-ring", core);

    // labelled pill nodes
    const pills = nodes.map((lab, i) => {
      const wrap = el("div", "s-node", stage);
      Object.assign(wrap.style, {left: geo[i].x + "px", top: geo[i].y + "px"});
      const inn = el("div", "s-node-in", wrap);
      el("i", "s-node-dot", inn);
      el("span", "", inn, esc(lab));
      inn.style.fontSize = KF.px(nodeFsU);
      return {wrap, inn};
    });

    sub.fromTo(coreIn, {scale: 0.6, opacity: 0}, {scale: 1, opacity: 1, duration: 0.7, ease: "back.out(1.7)"}, 0.04);
    sub.fromTo(ring, {scale: 0.9, opacity: 0.55}, {scale: 1.9, opacity: 0, duration: 1.1, ease: "power2.out"}, 0.12);
    c.ev(0.06, "pop", -8, 0);
    pills.forEach((pl, i) => {
      const t = 0.18 + i * 0.1;
      sub.fromTo(pl.inn, {scale: 0.5, opacity: 0}, {scale: 1, opacity: 1, duration: 0.55, ease: "back.out(1.8)"}, t);
      if (i < 5) c.ev(t + 0.04, "pop", -10, clamp((geo[i].x / W - 0.5) * 1.6, -0.5, 0.5));
    });

    const lines = [...svg.querySelectorAll(".s-net-line")];
    const dots = [...svg.querySelectorAll(".s-net-dot")];
    const lens = lines.map(ln => ln.getTotalLength ? ln.getTotalLength() : 1);
    lines.forEach((ln, i) => {
      ln.style.strokeDasharray = lens[i];
      ln.style.strokeDashoffset = lens[i];
      sub.fromTo(ln, {strokeDashoffset: lens[i]}, {strokeDashoffset: 0, duration: 0.6, ease: "power2.out"}, 0.16 + i * 0.07);
      if (i < 4) c.ev(0.2 + i * 0.07, "tick", -14, clamp((geo[i].x / W - 0.5) * 1.2, -0.4, 0.4));
    });

    // travelling dots: tweened clock state, positions read with getPointAtLength on every seek
    const st = {t: 0};
    sub.fromTo(st, {t: 0}, {t: dur, duration: dur, ease: "none"}, 0);
    after.push(() => {
      dots.forEach((dot, i) => {
        const u = ((st.t * (0.45 + 0.06 * (i % 3)) + i / Math.max(1, n)) % 1 + 1) % 1;
        const pt = lines[i].getPointAtLength(u * lens[i]);
        dot.setAttribute("cx", pt.x.toFixed(1));
        dot.setAttribute("cy", pt.y.toFixed(1));
        dot.style.opacity = (Math.min(1, st.t / 0.4) * Math.min(1, Math.sin(Math.PI * u) * 1.6)).toFixed(3);
      });
    });

    if (caption) {
      const capWrap = el("div", "s-net-cap", stage);
      const ws = KF.words(capWrap, caption, "s-net-cap-line", p.captionHighlight);
      ws.box.style.fontSize = KF.px(PORTRAIT ? 34 : 32);
      const t = clamp(0.8, 0.4, Math.max(0.4, dur - 0.8));
      KF.revealWords(sub, ws, t, {dur: 0.6, stagger: 0.05});
      c.ev(t, "shimmer", -14, 0.1);
    }

    // camera push: slight, so the field feels alive without moving text out of the safe area
    sub.fromTo(stage, {scale: 1, x: 0, y: 0}, {scale: 1.045, x: -W * 0.006, y: -H * 0.005, duration: dur, ease: "sine.inOut"}, 0);
    return sub;
  };
})();
