// Keepframe launch runtime: builds one paused GSAP timeline from window.BOARD and exposes the renderer contract
// (__ready, __seek(f) with fractional f for motion-blur sub-frames, __events for sound spotting, __qc for layout & continuity).
(function () {
  const B = window.BOARD, T = B.theme, W = B.size[0], H = B.size[1], FPS = B.fps;
  // 9:16 is watched on a phone: type and spacing 1.3x (studio verticals fill ~26% of the frame; ours filled 6%)
  const PORTRAIT = H > W, U = Math.min(W, H) / 1080 * (PORTRAIT ? 1.3 : 1);
  const stage = document.getElementById("stage");
  const tl = gsap.timeline({paused: true});
  const events = [], after = [];
  gsap.registerPlugin(CustomEase);
  const TM = T.motion || {};
  CustomEase.create("kfOut", TM.ease_out || "M0,0 C0.16,1 0.3,1 1,1");
  CustomEase.create("kfInOut", TM.ease_inout || "M0,0 C0.7,0 0.2,1 1,1");
  CustomEase.create("kfIn", TM.ease_in || "M0,0 C0.6,0 0.9,0.4 1,1");

  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const COLORS = /^#[0-9a-f]{3,8}$|^rgba?\([\d\s.,%]+\)$|^var\(--[\w-]+\)$|^linear-gradient\(/i;
  const col = (v, d) => (typeof v === "string" && COLORS.test(v.trim()) ? v.trim() : d);
  const num = (v, d) => (Number.isFinite(+v) ? +v : d);
  const showAtZero = (root, c) => { if (!c.t0) { root.style.opacity = "1"; root.style.visibility = "visible"; } };

  const el = (tag, cls, parent, html) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    if (parent) parent.appendChild(n);
    return n;
  };
  const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  const ev = (t, kind, gain_db = 0, pan = 0, extra = {}) => events.push(Object.assign({t: +t.toFixed(4), kind, gain_db, pan}, extra));
  const px = v => (v * U).toFixed(1) + "px";
  const cased = s => T.case === "upper" ? String(s).toUpperCase() : String(s);

  // Measure an element's resting bounding box in stage coordinates [0..W, 0..H] before GSAP transforms distort it.
  function measureBox(node) {
    if (!node || !node.getBoundingClientRect) return null;
    const sr = stage.getBoundingClientRect();
    const r = node.getBoundingClientRect();
    if (!r || r.width < 1 || r.height < 1) return null;
    const cs = getComputedStyle(node);
    const rad = parseFloat(cs.borderTopLeftRadius) || 14 * U;
    const x = r.left - sr.left, y = r.top - sr.top, w = r.width, h = r.height;
    return {x, y, w, h, cx: x + w / 2, cy: y + h / 2, r: rad};
  }

  function words(parent, text, cls, highlight) {
    const box = el("div", "words " + (cls || ""), parent);
    const hl = (highlight || "").toLowerCase().split(/\s+/).filter(Boolean);
    const inner = [];
    String(text).split(/\n/).forEach((line, li) => {
      if (li) el("br", "", box);
      line.split(/\s+/).filter(Boolean).forEach(w => {
        const m = el("span", "wm", box);
        const i = el("span", "wi", m, esc(cased(w)));
        if (hl.includes(w.toLowerCase().replace(/[^\p{L}\p{N}]/gu, ""))) i.classList.add("hl");
        inner.push(i);
        box.appendChild(document.createTextNode(" "));
      });
    });
    return {box, inner};
  }
  function revealWords(sub, ws, t, opt = {}) {
    sub.fromTo(ws.inner, {yPercent: 115, rotate: opt.rot ?? 4}, {yPercent: 0, rotate: 0, duration: opt.dur ?? 0.75,
      ease: "kfOut", stagger: opt.stagger ?? 0.055}, t);
  }
  function hideWords(sub, ws, t) {
    sub.to(ws.inner, {yPercent: -115, duration: 0.32, ease: "kfIn", stagger: 0.025, immediateRender: false}, t);
  }

  function browser(parent, shot, w) {
    const win = el("div", "win", parent);
    win.style.width = w + "px";
    const bar = el("div", "winbar", win);
    for (let i = 0; i < 3; i++) el("i", "dot", bar);
    if (B.product && B.product.url) el("div", "urlpill", bar, esc(B.product.url.replace(/^https?:\/\//, "").replace(/\/$/, "")));
    const view = el("div", "winview", win);
    const ratio = shot.h && shot.w ? Math.min(shot.h / shot.w, 0.62) : 0.5625;
    view.style.height = (w * ratio) + "px";
    const img = el("img", "", view);
    if (shot.path) img.src = shot.path;
    return {win, view, img, h: w * ratio + 38 * U};
  }

  const CURSOR = '<svg class="cur-arrow" viewBox="0 0 28 28" width="100%" height="100%"><path d="M4.5 2.5L22.5 13.2l-7.8 1.8 4.4 8.2-3.4 1.8-4.4-8.3-6.8 5.3z" fill="#111216" stroke="#ffffff" stroke-width="2.1" stroke-linejoin="round"/></svg>';
  const HAND_CURSOR = '<svg class="cur-hand" viewBox="0 0 28 28" width="100%" height="100%" style="opacity:0"><path d="M11 3.5a2.2 2.2 0 014.4 0v7.2h1.1a2.1 2.1 0 012.1 1.7l.4 0a2.1 2.1 0 012.2 1.9l.8 4.5a6.5 6.5 0 01-6.4 7.6h-3.1a6.2 6.2 0 01-5.4-3.2l-2.6-4.7a2.1 2.1 0 013.5-2.3l3 2.7V3.5z" fill="#ffffff" stroke="#111216" stroke-width="1.9" stroke-linejoin="round"/></svg>';

  const ICONS = {
    bolt: "M13 2L4 14h7l-1 8 9-12h-7z", chart: "M4 20V10m6 10V4m6 16v-7m4 7H2", lock: "M6 10V7a6 6 0 0112 0v3M5 10h14v11H5z",
    spark: "M12 2l2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4z", users: "M9 11a4 4 0 100-8 4 4 0 000 8zm-7 10a7 7 0 0114 0m1-10a3 3 0 100-6m2 16a6 6 0 00-3-5",
    clock: "M12 22a10 10 0 100-20 10 10 0 000 20zm0-15v5l3 3", link: "M10 14a5 5 0 007 0l3-3a5 5 0 00-7-7l-1 1m-1 9a5 5 0 01-7 0 5 5 0 010-7l3-3a5 5 0 017 0",
    check: "M4 12l5 5L20 6", globe: "M12 22a10 10 0 100-20 10 10 0 000 20zM2 12h20M12 2a15 15 0 010 20 15 15 0 010-20",
    search: "M11 19a8 8 0 100-16 8 8 0 000 16zm10 2l-4.35-4.35", bell: "M18 8A6 6 0 006 8c0 7-3 9-3 9h18s-3-2-3-9M13.73 21a2 2 0 01-3.46 0",
    refresh: "M23 4v6h-6M1 20v-6h6M3.51 9a9 9 0 0114.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0020.49 15",
  };
  const icon = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[name] || ICONS.spark}"/></svg>`;

  let glideDir = 1, shotDriftFactor = 1;
  function drift(sub, cam, dur, amt = 0.035, panScale = 1) {
    const k = (T.drift ?? 1) * shotDriftFactor;
    if (k <= 0.05) return;
    glideDir = -glideDir;
    const pan = W * 0.022 * k * panScale * (PORTRAIT ? 0.55 : 1);
    sub.fromTo(cam, {scale: 1, x: glideDir * pan, y: H * 0.007 * k},
      {scale: 1 + amt * Math.max(1, k), x: -glideDir * pan, y: -H * 0.007 * k, duration: dur, ease: "sine.inOut"}, 0);
  }

  const SHOTS = {};

  SHOTS.title = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    if (p.kicker) {
      const k = el("div", "kicker", cam, esc(cased(p.kicker)));
      sub.fromTo(k, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.5, ease: "kfOut"}, 0.05);
    }
    const ws = words(cam, p.text || "", "h1", p.highlight);
    revealWords(sub, ws, 0.1);
    c.ev(0.08, "swoosh", -6);
    const hl = ws.box.querySelectorAll(".hl");
    if (hl.length) {
      const t = 0.1 + 0.055 * ws.inner.indexOf(hl[0]) + 0.35;
      hl.forEach(h => { const u = el("i", "uline", h.parentNode); sub.fromTo(u, {scaleX: 0}, {scaleX: 1, duration: 0.55, ease: "kfOut"}, t); });
      c.ev(t, "pop", -8);
    }
    if (p.sub) {
      const s = el("div", "sub", cam, esc(p.sub));
      sub.fromTo(s, {opacity: 0, y: 24 * U}, {opacity: 1, y: 0, duration: 0.6, ease: "kfOut"}, 0.45);
    }
    drift(sub, cam, c.dur);
    if (c.exit) hideWords(sub, ws, c.dur - 0.36);
    return sub;
  };

  SHOTS.words = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    const row = el("div", "h1 cycle", cam);
    if (p.prefix) el("span", "prefix", row, esc(cased(p.prefix)) + "&nbsp;");
    const slot = el("span", "slot", row);
    const list = Array.isArray(p.words) && p.words.length ? p.words : [""];
    const n = list.length, step = c.dur / n;
    list.forEach((w, i) => {
      const m = el("span", "wm abs", slot), x = el("span", "wi" + (i === n - 1 ? " hl" : ""), m, esc(cased(w)));
      const t = i * step;
      sub.fromTo(x, {yPercent: 115}, {yPercent: 0, duration: 0.45, ease: "kfOut"}, i ? t - 0.04 : 0.02);
      if (i < n - 1) sub.to(x, {yPercent: -115, duration: 0.3, ease: "kfIn", immediateRender: false}, t + step - 0.12);
      c.ev(t + 0.02, i === n - 1 ? "pop" : "tick", -6);
    });
    slot.style.minWidth = Math.max(...list.map(w => String(w).length)) * 0.58 + "em";
    drift(sub, cam, c.dur, 0.05);
    return sub;
  };

  SHOTS.ui_hero = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center persp", root);
    const glow = el("div", "glow", cam);
    let head = null;
    if (p.headline) { head = words(cam, p.headline, "h2 above", p.highlight); }
    const ratio = Math.min((p.shot.h || 9) / (p.shot.w || 16), 0.62);
    const w = Math.min(W * (PORTRAIT ? 0.9 : 0.66), (H * (p.headline ? 0.66 : 0.8)) / ratio);
    const b = browser(cam, p.shot, w);
    c.shell(b.win);
    if (c.actorActive) {
      const wb = measureBox(b.view);
      if (wb) c.way({x: wb.x + wb.w * 0.62, y: wb.y + wb.h * 0.42, t: clamp(c.dur * 0.72, 0.75, c.dur - 0.22), action: "click", cursor: "hand"});
    }
    if (head) revealWords(sub, head, 0.05, {dur: 0.6});
    sub.fromTo(b.win, {rotationX: 38, y: H * 0.45, scale: 0.86, opacity: 0},
      {rotationX: 10, y: 0, scale: 1, opacity: 1, duration: 1.25, ease: "kfOut"}, 0.12);
    sub.to(b.win, {rotationX: 0, duration: Math.max(0.2, c.dur - 1.2), ease: "power1.inOut", immediateRender: false}, 1.2);
    sub.fromTo(glow, {opacity: 0, scale: 0.6}, {opacity: 0.75, scale: 1, duration: 1.4, ease: "kfOut"}, 0.2);
    sub.fromTo(b.img, {y: 0}, {y: -Math.max(0, (p.shot.h / p.shot.w) * w - b.h + 38 * U) * 0.25, duration: c.dur, ease: "power1.inOut"}, 0);
    c.ev(0.12, "whoosh", -4); c.ev(1.0, "shimmer", -14);
    drift(sub, cam, c.dur, 0.04);
    return sub;
  };

  SHOTS.ui_zoom = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    const w = W * (PORTRAIT ? 0.94 : 0.8);
    const b = browser(cam, p.shot, w);
    c.shell(b.win);
    const ih = (p.shot.h / p.shot.w) * w;
    const [fx, fy, fw, fh] = p.focus || [0.3, 0.2, 0.4, 0.3];
    const ring = el("div", "focusring", b.view);
    Object.assign(ring.style, {left: fx * w + "px", top: fy * ih + "px", width: fw * w + "px", height: fh * ih + "px"});
    const cx = (fx + fw / 2) * w, cy = (fy + fh / 2) * ih;
    const zoom = Math.min(2.6, Math.max(1.4, (W * 0.55) / (fw * w)));
    const rect = {x: (w / 2 - cx), y: (b.h / 2 - (cy + 38 * U))};
    const tz = 0.45;
    const tc = Math.min(c.dur - 0.55, tz + 1.05);

    if (c.actorActive) {
      // At tc, camera zoom centers (cx, cy) right on (W/2, H/2)
      c.way({x: W * 0.5, y: H * 0.5, t: tc, action: "click", cursor: "hand", noSfx: true,
        box: {x: W * 0.26, y: H * 0.32, w: W * 0.48, h: H * 0.36, r: 14 * U}});
    } else {
      const cur = el("div", "cursor", b.view, CURSOR);
      const ripple = el("div", "ripple", b.view);
      Object.assign(ripple.style, {left: cx + "px", top: cy + "px"});
      sub.fromTo(cur, {x: cx + w * 0.25, y: cy + ih * 0.3, opacity: 0}, {x: cx, y: cy, opacity: 1, duration: 0.6, ease: "power3.out"}, Math.max(0.05, tc - 0.6));
      sub.to(cur, {scale: 0.82, duration: 0.07, yoyo: true, repeat: 1, ease: "power1.inOut", immediateRender: false}, tc);
      sub.fromTo(ripple, {scale: 0, opacity: 0.7}, {scale: 3, opacity: 0, duration: 0.6, ease: "power2.out"}, tc);
    }

    sub.fromTo(b.win, {y: H * 0.15, opacity: 0, scale: 0.94}, {y: 0, opacity: 1, scale: 1, duration: 0.7, ease: "kfOut"}, 0);
    sub.fromTo(cam, {scale: 1, x: 0, y: 0}, {scale: zoom, x: rect.x * zoom, y: rect.y * zoom, duration: 0.95, ease: "kfInOut"}, tz);
    c.ev(tz + 0.1, "whoosh", -6, 0.2);
    sub.fromTo(ring, {opacity: 0, scale: 1.08}, {opacity: 1, scale: 1, duration: 0.4, ease: "kfOut"}, tc + 0.02);
    c.ev(tc, "click", -2, 0.3);
    if (p.label) {
      const chip = el("div", "chip", b.view, `<span class="chipdot"></span>${esc(p.label)}`);
      Object.assign(chip.style, {left: (fx + fw) * w + 14 * U + "px", top: fy * ih + "px"});
      if ((fx + fw) > 0.62) Object.assign(chip.style, {left: "auto", right: (1 - fx) * w + 14 * U + "px"});
      sub.fromTo(chip, {scale: 0.6, opacity: 0, transformOrigin: "0% 50%"}, {scale: 1 / zoom * 1.6, opacity: 1, duration: 0.45, ease: "back.out(2)"}, tc + 0.15);
      c.ev(tc + 0.15, "pop", -7, 0.3);
    }
    return sub;
  };

  SHOTS.features = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center persp", root);
    let head = null;
    if (p.title) { head = words(cam, p.title, "h2 above"); }
    const grid = el("div", "grid", cam);
    const items = (p.items || []).slice(0, PORTRAIT ? 3 : 4);
    const cards = [];
    items.forEach(it => {
      const card = el("div", "card", grid);
      el("div", "icon", card, icon(it.icon));
      el("div", "ctitle", card, esc(it.title));
      if (it.body) el("div", "cbody", card, esc(it.body));
      cards.push(card);
    });
    if (cards.length) {
      const pick = cards[Math.min(1, cards.length - 1)];
      c.shell(grid);
      if (c.actorActive) c.way({node: pick, t: clamp(c.dur * 0.72, 0.85, c.dur - 0.22), action: "click", cursor: "hand"});
    }
    if (head) revealWords(sub, head, 0, {dur: 0.6});
    cards.forEach((card, i) => {
      const t = 0.26 + i * 0.12;
      sub.fromTo(card, {y: 80 * U, opacity: 0, rotationX: -20, scale: 0.93},
        {y: 0, opacity: 1, rotationX: 0, scale: 1, duration: 0.75, ease: "back.out(1.3)"}, t);
      sub.to(card, {y: -8 * U * (i % 2 ? 1 : -1), duration: Math.max(0.2, c.dur - t - 0.75), ease: "sine.inOut", immediateRender: false}, t + 0.75);
      c.ev(t + 0.05, "pop", -9, (i / Math.max(1, items.length - 1) - 0.5) * 0.6);
    });
    drift(sub, cam, c.dur, 0.025);
    return sub;
  };

  SHOTS.stat = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    const numEl = el("div", "stat", cam);
    const lab = el("div", "sub", cam, esc(p.label || ""));
    const st = {v: 0}, dec = String(p.value).includes(".") ? 1 : 0;
    sub.fromTo(st, {v: 0}, {v: +p.value, duration: 1.3, ease: "expo.out"}, 0.1);
    after.push(() => { numEl.textContent = (p.prefix || "") + st.v.toFixed(dec) + (p.suffix || ""); });
    sub.fromTo(numEl, {scale: 0.7, opacity: 0}, {scale: 1, opacity: 1, duration: 0.7, ease: "back.out(1.6)"}, 0.05);
    sub.fromTo(lab, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.6, ease: "kfOut"}, 0.5);
    for (let k = 0; k < 6; k++) c.ev(0.1 + k * k * 0.03, "tick", -12 - k);
    c.ev(1.2, "pop", -6);
    drift(sub, cam, c.dur, 0.04);
    return sub;
  };

  SHOTS.split = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam split" + (PORTRAIT ? " stacked" : ""), root);
    const left = el("div", "col text", cam);
    const ws = words(left, p.title || "", "h2", p.highlight);
    let bodyEl = null;
    if (p.body) bodyEl = el("div", "sub left", left, esc(p.body));
    const right = el("div", "col visual persp", cam);
    const w = W * (PORTRAIT ? 0.86 : 0.5);
    const bw = browser(right, p.shot, w);
    c.shell(bw.win);
    const ih = (p.shot.h / p.shot.w) * w;
    const floats = [];
    (p.crops || []).slice(0, 3).forEach((r, i) => {
      const [x, y, cw, ch] = r;
      const f = el("div", "float", right);
      const s = 1.25;
      Object.assign(f.style, {width: cw * w * s + "px", height: ch * ih * s + "px", backgroundImage: `url("${p.shot.path}")`,
        backgroundSize: `${w * s}px ${ih * s}px`, backgroundPosition: `${-x * w * s}px ${-y * ih * s}px`,
        left: (i % 2 ? 58 : -6) + "%", top: (18 + i * 26) + "%"});
      floats.push(f);
    });
    if (c.actorActive) {
      const targetNode = floats[0] || bw.view;
      c.way({node: targetNode, t: clamp(c.dur * 0.72, 0.75, c.dur - 0.22), action: "click", cursor: "hand"});
    }
    revealWords(sub, ws, 0.05, {dur: 0.65});
    if (bodyEl) sub.fromTo(bodyEl, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.6, ease: "kfOut"}, 0.4);
    sub.fromTo(bw.win, {x: 120 * U, rotationY: -18, opacity: 0}, {x: 0, rotationY: -8, opacity: 1, duration: 1.0, ease: "kfOut"}, 0.1);
    sub.to(bw.win, {rotationY: -3, duration: Math.max(0.2, c.dur - 1.1), ease: "sine.inOut", immediateRender: false}, 1.1);
    c.ev(0.1, "swoosh", -6, 0.3);
    floats.forEach((f, i) => {
      const t = 0.65 + i * 0.2;
      sub.fromTo(f, {opacity: 0, scale: 0.7, z: -200}, {opacity: 1, scale: 1, z: 80, duration: 0.68, ease: "back.out(1.5)"}, t);
      sub.to(f, {y: (i % 2 ? 12 : -12) * U, duration: Math.max(0.2, c.dur - t - 0.68), ease: "sine.inOut", immediateRender: false}, t + 0.68);
      c.ev(t, "pop", -8, 0.4);
    });
    if (c.exit) hideWords(sub, ws, c.dur - 0.36);
    return sub;
  };

  SHOTS.mobile = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam persp " + (p.title && !PORTRAIT ? "split" : "center"), root);
    let ws = null;
    if (p.title) { const t = el("div", "col text", cam); ws = words(t, p.title, "h2", p.highlight); }
    const ph = el("div", "phone", cam), scr = el("div", "screen", ph), img = el("img", "", scr);
    img.src = p.shot.path;
    el("i", "notch", ph);
    const phH = H * (p.title && PORTRAIT ? 0.6 : 0.78), phW = phH * 0.47;
    Object.assign(ph.style, {width: phW + "px", height: phH + "px"});
    c.shell(ph);
    if (ws) revealWords(sub, ws, 0.05, {dur: 0.65});
    sub.fromTo(ph, {y: H * 0.6, rotation: 8, rotationY: -25}, {y: 0, rotation: 0, rotationY: -10, duration: 1.1, ease: "kfOut"}, 0.05);
    sub.to(ph, {rotationY: 6, duration: Math.max(0.2, c.dur - 1.1), ease: "sine.inOut", immediateRender: false}, 1.1);
    const scroll = Math.max(0, (p.shot.h / p.shot.w) * phW - phH) * 0.6;
    sub.fromTo(img, {y: 0}, {y: -scroll, duration: Math.max(0.2, c.dur - 1.0), ease: "power2.inOut"}, 0.9);
    c.ev(0.05, "whoosh", -5, -0.2);
    return sub;
  };

  SHOTS.prompt = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center persp", root);
    const panel = el("div", "pbox", cam);
    const row = el("div", "prow", panel);
    el("div", "picon", row, icon(p.icon || "spark"));
    const field = el("div", "pfield", row);
    const txt = el("span", "ptext", field), caret = el("i", "caret", field), ph = el("span", "pph", field, esc(p.placeholder || "Ask anything…"));
    const go = el("div", "pgo", row, icon("check"));
    c.shell(panel);
    const text = String(p.text || "");
    const st = {n: 0};
    const tType = Math.min(0.45, c.dur * 0.12), cps = Math.max(22, text.length / Math.max(0.6, c.dur * 0.45)), tEnd = tType + text.length / cps;
    if (c.actorActive) {
      c.way({node: field, rx: 0.18, ry: 0.5, t: Math.max(0.18, tType), action: "click", cursor: "arrow"});
      c.way({node: go, t: Math.min(c.dur - 0.18, tEnd + 0.15), action: "click", cursor: "hand", noSfx: true});
    }
    sub.fromTo(panel, {y: 60 * U, opacity: 0, rotationX: 18}, {y: 0, opacity: 1, rotationX: 6, duration: 0.8, ease: "kfOut"}, 0);
    sub.to(panel, {rotationX: 0, duration: Math.max(0.2, c.dur - 0.8), ease: "sine.inOut", immediateRender: false}, 0.8);
    sub.fromTo(st, {n: 0}, {n: text.length, duration: Math.max(0.1, text.length / cps), ease: "none"}, tType);
    after.push(() => { const k = Math.round(st.n); txt.textContent = text.slice(0, k); ph.style.display = k ? "none" : ""; });
    for (let i = 0; i < 9; i++) sub.fromTo(caret, {opacity: 1}, {opacity: i % 2 ? 1 : 0, duration: 0.01, immediateRender: false}, tEnd + 0.25 + i * 0.27);
    for (let k = 0; k < text.length; k += 3) c.ev(tType + k / cps, "type", -12, 0.1);
    sub.fromTo(go, {scale: 1}, {scale: 0.85, duration: 0.08, yoyo: true, repeat: 1, immediateRender: false}, tEnd + 0.15);
    c.ev(tEnd + 0.15, "click", -4);
    const res = (p.results || []).slice(0, PORTRAIT ? 4 : 5);
    if (res.length) {
      const list = el("div", "plist", panel);
      sub.fromTo(list, {height: 0, paddingTop: 0, paddingBottom: 0}, {height: "auto", paddingTop: 18 * U, paddingBottom: 26 * U,
        duration: 0.5, ease: "kfOut", immediateRender: false}, tEnd + 0.25);
      gsap.set(list, {height: 0, paddingTop: 0, paddingBottom: 0});
      if (p.answer) {
        const a = el("div", "pans", list, esc(p.answer));
        sub.fromTo(a, {opacity: 0, y: 12 * U}, {opacity: 1, y: 0, duration: 0.4, ease: "kfOut"}, tEnd + 0.35);
      }
      res.forEach((r, i) => {
        const it = el("div", "pitem", list, `<span class="pdot" style="background:${["var(--primary)", "var(--accent)", "#f5a524", "#22c55e", "var(--muted)"][i % 5]}"></span><span>${esc(r)}</span>`);
        const t = tEnd + 0.5 + i * 0.12;
        sub.fromTo(it, {opacity: 0, x: -24 * U}, {opacity: 1, x: 0, duration: 0.45, ease: "kfOut"}, t);
        if (i < 3) c.ev(t, "tick", -14);
      });
    }
    drift(sub, cam, c.dur, 0.03);
    return sub;
  };

  SHOTS.ui_plane = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam plane3d", root);
    const plane = el("div", "plane", cam);
    const w = PORTRAIT ? H * 0.95 : W * 1.15, ih = (p.shot.h / p.shot.w) * w;
    Object.assign(plane.style, {width: w + "px", height: ih + "px", left: (W - w) / 2 + "px", top: (H - ih) / 2 + "px"});
    const img = el("img", "", plane); img.src = p.shot.path;
    el("div", "fog", root);
    const [fx, fy, fw, fh] = p.focus || [0.3, 0.25, 0.4, 0.3];
    if (c.actorActive) {
      c.way({x: W * clamp(fx + fw * 0.5, 0.22, 0.78), y: H * clamp(fy + fh * 0.5, 0.24, 0.72),
        t: clamp(c.dur * 0.72, 0.75, c.dur - 0.22), action: "click", cursor: "hand"});
    }
    const px0 = (0.5 - (fx + fw / 2)) * w, py0 = (0.5 - (fy + fh / 2)) * ih;
    sub.fromTo(plane, {rotationX: 52, rotationZ: -28, scale: 0.9, x: px0 * 0.3 + 160 * U, y: py0 * 0.3 + 120 * U},
      {rotationX: 46, rotationZ: -24, scale: 1.25, x: px0, y: py0, duration: c.dur, ease: "power2.inOut"}, 0);
    sub.fromTo(plane, {opacity: 0}, {opacity: 1, duration: 0.8, ease: "power1.out"}, 0);
    c.ev(0.05, "whoosh", -12, -0.2);
    if (p.caption) {
      const ws = words(cam.parentNode, p.caption, "h2 planecap", p.highlight);
      revealWords(sub, ws, 0.6, {dur: 0.7});
    }
    return sub;
  };

  SHOTS.logo = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    const burst = el("div", "burst", cam);
    const lockup = el("div", "lockup", cam);
    let mark = null;
    if (p.logo) { mark = el("img", "logo", lockup); mark.src = p.logo; }
    const name = el("div", "brand", lockup);
    if (mark && p.wordmark) name.style.display = "none";
    const rawName = cased(p.name || "");
    const cjk = (rawName.match(/[\uac00-\ud7af\u3000-\u9fff]/g) || []).length;
    const visLen = Math.max(1, (rawName.length - cjk) + cjk * 1.65);
    const showName = !(mark && p.wordmark) && rawName.length > 0;
    const stacked = PORTRAIT && !!mark && showName && visLen > 7;
    if (stacked) {
      lockup.style.flexDirection = "column";
      lockup.style.gap = (22 * U).toFixed(1) + "px";
    }
    const maxLockW = W * 0.78;
    const markBudget = mark && showName && !stacked ? Math.min(150 * U, W * 0.16) + 28 * U : 0;
    const baseBrandFs = (PORTRAIT ? 96 : 130) * U;
    const fitBrandFs = showName ? Math.min(baseBrandFs, Math.max(40 * U, (maxLockW - markBudget) / (visLen * 0.62))) : baseBrandFs;
    name.style.fontSize = fitBrandFs.toFixed(1) + "px";
    if (mark) {
      const mh = Math.min(150 * U, stacked ? W * 0.22 : fitBrandFs * 1.15);
      mark.style.height = mh.toFixed(1) + "px";
      mark.style.maxWidth = (W * (p.wordmark ? 0.72 : 0.36)).toFixed(1) + "px";
    }
    const chars = [...rawName].map(ch => el("span", "ch", name, ch === " " ? "&nbsp;" : esc(ch)));
    if (showName && lockup.scrollWidth > maxLockW) {
      const k = maxLockW / Math.max(1, lockup.scrollWidth);
      name.style.fontSize = (fitBrandFs * k).toFixed(1) + "px";
      if (mark) mark.style.height = (parseFloat(mark.style.height) * k).toFixed(1) + "px";
    }
    const hit = Math.max(0.3, c.beat0 + c.beat);
    sub.fromTo(burst, {scale: 0, opacity: 0.9}, {scale: 4, opacity: 0, duration: 1.1, ease: "expo.out"}, hit);
    if (mark) {
      const a0 = Math.max(0, c.beat0);
      sub.fromTo(mark, {scale: 0.72, rotation: -18, opacity: 0.85}, {scale: 0.9, rotation: -6, opacity: 1, duration: Math.max(0.15, hit - a0), ease: "power2.in"}, a0);
      sub.to(mark, {scale: 1, rotation: 0, duration: 0.7, ease: "back.out(2.2)", immediateRender: false}, hit);
    }
    sub.fromTo(chars, {yPercent: 100, opacity: 0}, {yPercent: 0, opacity: 1, duration: 0.55, ease: "kfOut", stagger: 0.03},
      mark ? Math.min(hit + 0.1, 0.55) : Math.max(0, c.beat0));
    c.ev(hit, "riser", -8); c.ev(hit, "impact", -2); c.ev(hit + 0.2, "shimmer", -12);
    if (p.tagline) { const t = el("div", "sub", cam, esc(p.tagline)); sub.fromTo(t, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.6, ease: "kfOut"}, hit + 0.55); }
    if (p.cta || (B.product && B.product.url)) {
      const pill = el("div", "cta", cam, esc(p.cta || B.product.url.replace(/^https?:\/\//, "").replace(/\/$/, "")));
      sub.fromTo(pill, {scale: 0.6, opacity: 0}, {scale: 1, opacity: 1, duration: 0.5, ease: "back.out(2)"}, hit + 0.85);
      c.ev(hit + 0.85, "blip", -10);
    }
    drift(sub, cam, c.dur, 0.03);
    return sub;
  };

  const bg = document.getElementById("bg");
  const bgShift = el("div", "", bg);
  Object.assign(bgShift.style, {position: "absolute", inset: "-12%", willChange: "transform"});
  if (T.background === "mesh" || T.background === "grid") {
    (T.blobs || [T.primary, T.accent || T.primary, T.primary]).forEach((colHex, i) => {
      const blob = el("div", "blob", bgShift);
      blob.style.background = `radial-gradient(circle, ${colHex} 0%, transparent 65%)`;
      tl.fromTo(blob, {xPercent: [-30, 40, 10][i], yPercent: [-20, 10, 50][i]},
        {xPercent: [20, -10, -30][i], yPercent: [10, -30, 0][i], duration: B.duration, ease: "sine.inOut"}, 0);
    });
  }
  if (T.background === "grid") el("div", "gridlines", bgShift);

  const overlay = document.getElementById("overlay");
  const bridgeRoot = document.getElementById("bridge") || overlay;
  const actorRoot = document.getElementById("actor") || overlay;
  const camBus = {panX: 0, panY: 0, dollyZ: 0, roll: 0};
  const flareEl = el("div", "anamorphic-flare", overlay);

  function fireFlare(t, x, y, strength = 0.62) {
    tl.set(flareEl, {x, y, scaleX: 0.22, scaleY: 0.7, opacity: 0}, t);
    tl.to(flareEl, {scaleX: 1.25, scaleY: 1.1, opacity: strength, duration: 0.13, ease: "power2.out", immediateRender: false}, t);
    tl.to(flareEl, {scaleX: 1.75, scaleY: 0.4, opacity: 0, duration: 0.24, ease: "power2.in", immediateRender: false}, t + 0.13);
  }

  // Global protagonist cursor DOM (#actor)
  const actorTrail = el("div", "actor-trail", actorRoot);
  const actorRipples = [0, 1, 2].map(() => el("div", "actor-ripple", actorRoot));
  const actorCur = el("div", "actor-cur", actorRoot, CURSOR + HAND_CURSOR);
  const actorArrowSvg = actorCur.querySelector(".cur-arrow");
  const actorHandSvg = actorCur.querySelector(".cur-hand");
  const actorState = {x: W * 0.5, y: H * 0.5, hand: 0, vis: 0, scale: 1};

  after.push(() => {
    const isVis = actorState.vis > 0.02;
    actorCur.style.visibility = isVis ? "visible" : "hidden";
    actorCur.style.opacity = clamp(actorState.vis, 0, 1).toFixed(3);
    if (isVis) {
      actorCur.style.transform = `translate(${actorState.x.toFixed(1)}px,${actorState.y.toFixed(1)}px) scale(${actorState.scale.toFixed(3)})`;
      const h = clamp(actorState.hand, 0, 1);
      if (actorArrowSvg) actorArrowSvg.style.opacity = (1 - h).toFixed(3);
      if (actorHandSvg) actorHandSvg.style.opacity = h.toFixed(3);
    }
  });

  const grain = document.getElementById("grain"), g2 = grain.getContext("2d");
  const tiles = [];
  if (T.grain > 0) {
    let seed = 1234567;
    const rnd = () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff;
    for (let k = 0; k < 6; k++) {
      const c = document.createElement("canvas"); c.width = c.height = 256;
      const x = c.getContext("2d"), d = x.createImageData(256, 256);
      for (let i = 0; i < d.data.length; i += 4) { const v = rnd() * 255; d.data[i] = d.data[i + 1] = d.data[i + 2] = v; d.data[i + 3] = 255; }
      x.putImageData(d, 0, 0); tiles.push(x.createPattern(c, "repeat"));
    }
    grain.style.opacity = T.grain;
  }
  function drawGrain(f) {
    if (!tiles.length) return;
    g2.fillStyle = tiles[Math.round(f) % tiles.length];
    g2.fillRect(0, 0, grain.width, grain.height);
  }

  // Compute exact [showTime, hideTime, transStart, effTd] before building DOMs so shot durations are exact.
  function computeSpans(shots) {
    const spans = shots.map(() => [0, B.duration + 1]);
    const tmeta = shots.map(() => ({tStart: 0, td: 0, tr: "cut"}));
    shots.forEach((s, i) => {
      if (!i) return;
      const cont = s.continuity || {};
      let tr = s.in || "cut";
      let td = tr === "cut" ? 0 : (s.td ?? 0.3);
      if (tr === "cut" && (cont.mode === "portal_zoom" || cont.mode === "shared_morph" || cont.mode === "object_morph")) {
        td = cont.bridge_s || 0.22;
      }
      const t = Math.max(0.02, s.start - td);
      let show = s.start, hide = s.start;
      if (tr === "cut" && td > 0) {
        show = t + td * 0.48; hide = t + td;
      } else if (tr === "fade") {
        show = t + td * 0.38; hide = t + td;
      } else if (tr === "whip") {
        show = t + td * 0.52; hide = t + td;
      } else if (tr === "zoom") {
        show = t + td * 0.55; hide = t + td;
      } else if (tr === "slide") {
        show = t + td * 0.30; hide = t + td;
      } else if (tr === "iris") {
        show = t; hide = t + td * 2;
      } else if (tr === "panel") {
        show = t + td; hide = t + td;
      }
      spans[i][0] = show;
      spans[i - 1][1] = hide;
      tmeta[i] = {tStart: t, td, tr};
    });
    return {spans, tmeta};
  }

  function normBoxToPx(b, fallback) {
    if (!Array.isArray(b) || b.length < 4) return fallback;
    return {x: b[0] * W, y: b[1] * H, w: b[2] * W, h: b[3] * H, cx: (b[0] + b[2] / 2) * W, cy: (b[1] + b[3] / 2) * H, r: 16 * U};
  }

  // object_morph cards: deterministic geometry = f(timeline time, boxes measured once after fonts are ready).
  const morphs = [];
  const morphEase = gsap.parseEase("kfInOut");
  const morphFs = (b, fs) => fs || Math.max(14 * U, Math.min(b.h * 0.42, 72 * U));
  after.push(() => {
    const T = tl.time();
    morphs.forEach(m => {
      if (T < m.t - 1e-4 || T > m.t + m.d + 0.2) return;
      const k = morphEase(clamp((T - m.t) / m.d, 0, 1)), L = (p, q) => p + (q - p) * k;
      const f = m.from, g = m.to, rf = Math.min(f.r || 16 * U, f.w / 2, f.h / 2), rg = Math.min(g.r || 18 * U, g.w / 2, g.h / 2);
      Object.assign(m.card.style, {
        transform: `translate(${L(f.x, g.x).toFixed(2)}px,${L(f.y, g.y).toFixed(2)}px)`,
        width: L(f.w, g.w).toFixed(2) + "px", height: L(f.h, g.h).toFixed(2) + "px",
        borderRadius: L(rf, rg).toFixed(2) + "px", fontSize: L(morphFs(f, m.fromFs), morphFs(g, m.toFs)).toFixed(2) + "px",
      });
      // labels shrink to fit the object while it is still narrower than its text (no clipped words)
      const inner = L(f.w, g.w) * 0.9;
      m.card.querySelectorAll("i").forEach(i => { i.style.transform = `scale(${Math.min(1, inner / Math.max(1, i.offsetWidth)).toFixed(3)})`; });
    });
  });
  function calibrateMorphs() {
    const fsOf = n => { const l = n && (n.querySelector(".fx-lbl") || n); const v = l ? parseFloat(getComputedStyle(l).fontSize) : 0; return v > 4 ? v : null; };
    morphs.forEach(m => {
      tl.seek(m.t, false); after.forEach(fn => fn());
      m.from = measureBox(m.exitNode) || m.from; m.fromFs = fsOf(m.exitNode);
      tl.seek(m.t + m.d, false); after.forEach(fn => fn());
      m.to = measureBox(m.entryNode) || m.to; m.toFs = fsOf(m.entryNode);
    });
  }

  // Schedule gaze-guided / portal / shared-element transitions using measured DOM anchors.
  let bgPanX = 0, bgPanY = 0;
  function scheduleTransition(a, b, s, tm, prevMeta, currMeta) {
    const {tStart: t, td: d, tr} = tm;
    const cont = s.continuity || {};
    const mode = cont.mode || "";
    const anchorPx = prevMeta.exitAnchor || (Array.isArray(cont.anchor) ? [cont.anchor[0] * W, cont.anchor[1] * H] : [W * 0.5, H * 0.5]);
    const ox = clamp(anchorPx[0] / W * 100, 8, 92).toFixed(1) + "%";
    const oy = clamp(anchorPx[1] / H * 100, 8, 92).toFixed(1) + "%";
    const origin = `${ox} ${oy}`;

    // Story object chain (spec 2026-12-21 §2): ONE filled object travels from the outgoing state element to the
    // incoming control over exactly bridge_s, its label crossfading from_label -> to_label. The incoming shot's own
    // entrance plays under it; only the outgoing section is faded here (the incoming one is shown by its span).
    if (mode === "object_morph" && d > 0.05) {
      const fromB = prevMeta.exitBox || normBoxToPx(cont.from_box, {x: anchorPx[0] - 60 * U, y: anchorPx[1] - 60 * U, w: 120 * U, h: 120 * U, r: 60 * U});
      const toB = currMeta.entryBox || normBoxToPx(cont.to_box, {x: W * 0.3, y: H * 0.42, w: W * 0.4, h: H * 0.16, r: 28 * U});
      const obj = cont.object || {};
      const card = el("div", "bridge-card bridge-obj", bridgeRoot);
      const fromL = el("span", "bo-from", card, "<i>" + esc(obj.from_label || "") + "</i>");
      const toL = el("span", "bo-to", card, "<i>" + esc(obj.to_label || "") + "</i>");
      // Geometry is driven per frame from boxes re-measured after fonts load (calibrateMorphs); gsap owns visibility.
      morphs.push({card, t, d, from: fromB, to: toB, exitNode: prevMeta.exitNode, entryNode: currMeta.entryNode,
        fromFs: null, toFs: null});
      tl.set(card, {visibility: "visible", opacity: 1}, t);
      if (prevMeta.exitNode) tl.set(prevMeta.exitNode, {opacity: 0}, t);   // the object leaves; no copy stays behind
      tl.set([fromL, toL], {opacity: (i) => i ? 0 : 1}, t);
      tl.to(fromL, {opacity: 0, duration: d * 0.34, ease: "power1.in", immediateRender: false}, t);
      tl.to(toL, {opacity: 1, duration: d * 0.34, ease: "power1.out", immediateRender: false}, t + d * 0.44);
      tl.set(card, {visibility: "hidden"}, t + d + 0.5 / FPS);   // the incoming object swaps in at the same instant (c.beat0)
      if (a) tl.fromTo(a, {opacity: 1}, {opacity: 0, duration: d * 0.46, ease: "power2.in", immediateRender: false}, t);
      ev(t + d * 0.3, "swoosh", -5, clamp((toB.cx - fromB.cx) / W, -0.5, 0.5));
      return;
    }

    // Shared-element container transform (#bridge morphs outgoing clicked box -> incoming UI container)
    if (mode === "shared_morph" && d > 0.05 && (tr === "cut" || tr === "fade")) {
      const fromB = prevMeta.exitBox || normBoxToPx(cont.from_box, {x: anchorPx[0] - 110 * U, y: anchorPx[1] - 48 * U, w: 220 * U, h: 96 * U, r: 18 * U});
      const toB = currMeta.entryBox || normBoxToPx(cont.to_box, {x: W * 0.16, y: H * 0.16, w: W * 0.68, h: H * 0.68, r: 18 * U});
      const card = el("div", "bridge-card", bridgeRoot);
      const mDur = Math.max(0.20, d * 1.15);
      tl.set(card, {visibility: "visible", x: fromB.x, y: fromB.y, width: fromB.w, height: fromB.h, borderRadius: fromB.r || 16 * U, opacity: 0}, t);
      tl.to(card, {opacity: 0.94, duration: mDur * 0.28, ease: "power2.out", immediateRender: false}, t);
      tl.to(card, {x: toB.x, y: toB.y, width: toB.w, height: toB.h, borderRadius: toB.r || 18 * U, duration: mDur, ease: "kfInOut", immediateRender: false}, t);
      tl.to(card, {opacity: 0, duration: mDur * 0.34, ease: "power2.in", immediateRender: false}, t + mDur * 0.72);
      tl.set(card, {visibility: "hidden"}, t + mDur * 1.08);
      if (a) tl.fromTo(a, {opacity: 1, scale: 1, transformOrigin: origin}, {opacity: 0, scale: 1.08, duration: d * 0.48, ease: "power2.in", immediateRender: false}, t);
      tl.fromTo(b, {opacity: 0, scale: 0.95, transformOrigin: "50% 50%"}, {opacity: 1, scale: 1, duration: d * 0.62, ease: "kfOut", immediateRender: false}, t + d * 0.46);
      tl.to(camBus, {dollyZ: "+=0.65", panX: clamp(camBus.panX + (0.5 - anchorPx[0] / W) * 0.45, -1.8, 1.8), duration: mDur, ease: "kfInOut", immediateRender: false}, t);
      ev(t + d * 0.35, "swoosh", -5);
      return;
    }

    // Click-anchored Portal Zoom (works on explicit `zoom` transitions AND `portal_zoom` continuity cuts/fades)
    if (tr === "zoom" || (mode === "portal_zoom" && d > 0.05 && (tr === "cut" || tr === "fade"))) {
      const zoomOut = s.dir === "out";
      const outScale = zoomOut ? 0.62 : (tr === "zoom" ? 1.95 : 1.48);
      const inScale = zoomOut ? 1.42 : (tr === "zoom" ? 0.56 : 0.74);
      const showOffset = tr === "fade" ? d * 0.38 : (tr === "cut" ? d * 0.48 : d * 0.55);
      if (a) tl.fromTo(a, {scale: 1, opacity: 1, transformOrigin: origin},
        {scale: outScale, opacity: 0, duration: d * 0.50, ease: "power2.in", immediateRender: false}, t);
      tl.fromTo(b, {scale: inScale, opacity: 0, transformOrigin: origin},
        {scale: 1, opacity: 1, duration: d * 1.25, ease: "kfOut", immediateRender: false}, t + showOffset);
      tl.to(camBus, {dollyZ: zoomOut ? "-=1.05" : "+=1.25", panX: clamp(camBus.panX + (anchorPx[0] / W - 0.5) * 0.6, -2.0, 2.0),
        panY: clamp(camBus.panY - (anchorPx[1] / H - 0.5) * 0.4, -1.4, 1.4), duration: d * 1.2, ease: "kfInOut", immediateRender: false}, t);
      if (T.energy >= 0.009) fireFlare(t + showOffset * 0.7, anchorPx[0], anchorPx[1], 0.52);
      ev(t + showOffset, "swoosh", -4, clamp((anchorPx[0] / W - 0.5) * 0.9, -0.5, 0.5));
      return;
    }

    if (tr === "cut") {
      ev(s.start, "tick", -16);
      return;
    }
    if (tr === "fade") {
      if (a) tl.fromTo(a, {opacity: 1}, {opacity: 0, duration: d * 0.45, ease: "power1.in", immediateRender: false}, t);
      tl.fromTo(b, {opacity: 0}, {opacity: 1, duration: d * 0.62, ease: "power1.out", immediateRender: false}, t + d * 0.38);
      return;
    }
    if (tr === "whip") {
      const dir = s.dir || "left";
      const axis = (dir === "up" || dir === "down") ? "y" : "x";
      const span = axis === "y" ? H : W;
      const sign = (dir === "right" || dir === "down") ? 1 : -1;
      if (a) tl.fromTo(a, {[axis]: 0, opacity: 1}, {[axis]: sign * span, opacity: 0.2, duration: d, ease: "power2.in", immediateRender: false}, t);
      tl.fromTo(b, {[axis]: -sign * span, opacity: 0.45}, {[axis]: 0, opacity: 1, duration: d * 1.45, ease: "power3.out", immediateRender: false}, t + d * 0.52);
      // Parallax background shift so adjacent shots sit in one connected spatial plane
      if (axis === "x") bgPanX = clamp(bgPanX + sign * W * 0.045, -W * 0.10, W * 0.10);
      else bgPanY = clamp(bgPanY + sign * H * 0.045, -H * 0.10, H * 0.10);
      tl.to(bgShift, {x: bgPanX, y: bgPanY, duration: d * 1.5, ease: "power2.out", immediateRender: false}, t);
      tl.to(camBus, {panX: clamp(camBus.panX - sign * (axis === "x" ? 0.95 : 0), -2.2, 2.2),
        panY: clamp(camBus.panY + sign * (axis === "y" ? 0.75 : 0), -1.6, 1.6),
        roll: axis === "x" ? sign * 0.028 : 0, duration: d * 0.75, ease: "power2.out", immediateRender: false}, t);
      tl.to(camBus, {roll: 0, duration: d * 0.9, ease: "sine.out", immediateRender: false}, t + d * 0.75);
      ev(t + d * 0.55, "whoosh", -3, 0);
      return;
    }
    if (tr === "slide") {
      const dir = s.dir || "up";
      if (dir === "left" || dir === "right") {
        const sign = dir === "right" ? 1 : -1;
        if (a) tl.fromTo(a, {x: 0, opacity: 1}, {x: sign * W * 0.28, opacity: 0, duration: d * 0.78, ease: "power2.in", immediateRender: false}, t);
        tl.fromTo(b, {x: -sign * W, opacity: 0.45}, {x: 0, opacity: 1, duration: d * 1.35, ease: "power4.out", immediateRender: false}, t + d * 0.30);
        bgPanX = clamp(bgPanX + sign * W * 0.035, -W * 0.10, W * 0.10);
      } else {
        const sign = dir === "down" ? 1 : -1;
        if (a) tl.fromTo(a, {y: 0, opacity: 1}, {y: sign * H * 0.28, opacity: 0, duration: d * 0.78, ease: "power2.in", immediateRender: false}, t);
        tl.fromTo(b, {y: -sign * H, opacity: 0.45}, {y: 0, opacity: 1, duration: d * 1.35, ease: "power4.out", immediateRender: false}, t + d * 0.30);
        bgPanY = clamp(bgPanY + sign * H * 0.035, -H * 0.10, H * 0.10);
      }
      tl.to(bgShift, {x: bgPanX, y: bgPanY, duration: d * 1.4, ease: "power2.out", immediateRender: false}, t);
      ev(t + d * 0.3, "swoosh", -5);
      return;
    }
    if (tr === "iris") {
      const iOrigin = `${ox} ${oy}`;
      tl.fromTo(b, {clipPath: `circle(0% at ${iOrigin})`}, {clipPath: `circle(115% at ${iOrigin})`, duration: d * 2, ease: "kfInOut", immediateRender: false}, t);
      ev(t + 0.1, "swoosh", -6);
      return;
    }
    if (tr === "panel") {
      const pnl = el("div", "panel", overlay);
      tl.set(pnl, {display: "block"}, t);
      tl.fromTo(pnl, {scaleX: 0, transformOrigin: "0% 50%"}, {scaleX: 1, duration: d, ease: "power3.in", immediateRender: false}, t);
      tl.set(pnl, {transformOrigin: "100% 50%"}, t + d);
      tl.to(pnl, {scaleX: 0, duration: d * 1.2, ease: "power3.out", immediateRender: false}, t + d);
      tl.set(pnl, {display: "none"}, t + d * 2.2);
      ev(t + d, "whoosh", -4);
    }
  }

  // Compile one continuous protagonist cursor timeline across multi-shot arcs (#actor).
  function buildActorTimeline(shots, spans, tmeta, shotMeta) {
    if (!B.actor_enabled) return;
    let rippleIdx = 0;
    let arcFlip = 1;

    const fireClick = (t, x, y, shotId, emitSfx) => {
      const rp = actorRipples[rippleIdx++ % actorRipples.length];
      tl.set(rp, {x, y, scale: 0.25, opacity: 0.88}, t);
      tl.to(rp, {scale: 2.75, opacity: 0, duration: 0.50, ease: "power2.out", immediateRender: false}, t);
      tl.to(actorState, {scale: 0.84, duration: 0.065, ease: "power2.in", immediateRender: false}, t);
      tl.to(actorState, {scale: 1.0, duration: 0.15, ease: "back.out(2.1)", immediateRender: false}, t + 0.065);
      if (emitSfx) ev(t, "click", -3.5, clamp((x / W - 0.5) * 1.1, -0.55, 0.55), {shot: shotId});
    };

    // Collect global waypoints per shot, ensuring transition-trigger handoff points exist at continuity cuts.
    const allWaypoints = [];
    shots.forEach((s, i) => {
      const act = s.actor || {};
      const meta = shotMeta[i];
      if (!act.active && !meta.ways.length) return;

      const sStart = spans[i][0], sEnd = spans[i][1];
      let ways = meta.ways.slice().sort((a, b) => a.t - b.t);
      if (!ways.length) {
        const fout = meta.exitAnchor || (Array.isArray(s.focal_out) ? [s.focal_out[0] * W, s.focal_out[1] * H] : [W * 0.56, H * 0.50]);
        ways.push({
          x: fout[0], y: fout[1],
          t: clamp(sStart + (sEnd - sStart) * 0.65, sStart + 0.25, sEnd - 0.18),
          action: "click", cursor: "hand", shotId: s.id, noSfx: false,
        });
      }

      // If this shot hands off the protagonist cursor into Shot i+1, guarantee an intentional transition action near the cut
      const next = shots[i + 1];
      const nextCont = next && next.continuity;
      if (next && nextCont && nextCont.cursor_handoff) {
        const tCut = tmeta[i + 1].tStart;
        const last = ways[ways.length - 1];
        if (nextCont.mode === "cursor_lead_pan") {
          const dir = next.dir || "left";
          const leadX = dir === "left" ? clamp(last.x + W * 0.14, W * 0.2, W * 0.86)
            : dir === "right" ? clamp(last.x - W * 0.14, W * 0.14, W * 0.80) : last.x;
          const leadY = dir === "up" ? clamp(last.y + H * 0.14, H * 0.2, H * 0.84)
            : dir === "down" ? clamp(last.y - H * 0.14, H * 0.16, H * 0.80) : last.y;
          if (tCut - last.t > 0.24) {
            ways.push({x: leadX, y: leadY, t: Math.max(last.t + 0.18, tCut - 0.04), action: "hover", cursor: "arrow", shotId: s.id, noSfx: true});
          }
        } else if (tCut - last.t > 0.34) {
          const ax = meta.exitAnchor ? meta.exitAnchor[0] : last.x;
          const ay = meta.exitAnchor ? meta.exitAnchor[1] : last.y;
          ways.push({x: ax, y: ay, t: Math.max(last.t + 0.22, tCut + 0.02), action: "click", cursor: "hand", shotId: s.id, noSfx: false});
        }
      }

      ways.forEach((wp, wi) => {
        allWaypoints.push(Object.assign({}, wp, {
          shotIdx: i,
          enterArc: wi === 0 && (act.enter || !allWaypoints.length || allWaypoints[allWaypoints.length - 1].retireArc),
          retireArc: wi === ways.length - 1 && (act.retire || !(next && next.actor && next.actor.active)),
          shotEnd: sEnd,
        }));
      });
    });

    if (!allWaypoints.length) return;

    let prevWp = null;
    allWaypoints.forEach(wp => {
      const tx = clamp(wp.x, W * 0.05, W * 0.95);
      const ty = clamp(wp.y, H * 0.06, H * 0.93);
      const wantHand = wp.cursor === "hand" ? 1 : 0;

      if (wp.enterArc || !prevWp) {
        const startX = clamp(tx + W * 0.15, W * 0.08, W * 0.92);
        const startY = clamp(ty + H * 0.20, H * 0.10, H * 0.90);
        const settle = wp.action === "click" ? 0.15 : 0.04;
        const durMove = 0.42;
        const t0 = Math.max(0.02, wp.t - settle - durMove);
        tl.set(actorState, {x: startX, y: startY, hand: 0, scale: 1}, t0);
        tl.to(actorState, {vis: 1, duration: 0.18, ease: "power2.out", immediateRender: false}, t0);
        tl.to(actorState, {x: tx, y: ty, duration: Math.max(0.18, wp.t - settle - t0), ease: "power3.out", immediateRender: false}, t0);
        tl.to(actorState, {hand: wantHand, duration: 0.12, ease: "power1.out", immediateRender: false}, Math.max(t0 + 0.1, wp.t - settle - 0.06));
      } else {
        const dx = tx - prevWp.x, dy = ty - prevWp.y;
        const dist = Math.hypot(dx, dy);
        const isScrub = wp.action === "scrub";
        const settle = wp.action === "click" ? 0.15 : (isScrub ? 0.0 : 0.05);
        const avail = Math.max(0.12, wp.t - settle - (prevWp.t + (prevWp.action === "click" ? 0.11 : 0.02)));
        const idealDur = isScrub ? avail : clamp(dist / (W * 0.90), 0.24, 0.62);
        const moveDur = Math.min(avail, idealDur);
        const tMove = Math.max(prevWp.t + 0.04, wp.t - settle - moveDur);

        if (dist > 18 * U && !isScrub && moveDur >= 0.20) {
          // Curved 2-segment human arc trajectory (accelerate out -> decelerate into target)
          arcFlip = -arcFlip;
          const nx = -dy / dist, ny = dx / dist;
          const bow = Math.min(64 * U, dist * 0.11) * arcFlip;
          const mx = clamp((prevWp.x + tx) * 0.5 + nx * bow, W * 0.05, W * 0.95);
          const my = clamp((prevWp.y + ty) * 0.5 + ny * bow, H * 0.06, H * 0.93);
          tl.to(actorState, {keyframes: [
            {x: mx, y: my, duration: moveDur * 0.46, ease: "power2.in"},
            {x: tx, y: ty, duration: moveDur * 0.54, ease: "power3.out"},
          ], immediateRender: false}, tMove);
          // Subtle motion wake trail during fast sweeps across the stage
          if (dist > W * 0.20) {
            tl.set(actorTrail, {x: mx, y: my, scale: 0.7, opacity: 0}, tMove + moveDur * 0.2);
            tl.to(actorTrail, {opacity: 0.55, scale: 1.35, duration: moveDur * 0.3, ease: "power1.out", immediateRender: false}, tMove + moveDur * 0.25);
            tl.to(actorTrail, {opacity: 0, scale: 0.6, duration: moveDur * 0.4, ease: "power2.in", immediateRender: false}, tMove + moveDur * 0.55);
          }
        } else {
          tl.to(actorState, {x: tx, y: ty, duration: Math.max(0.08, moveDur), ease: isScrub ? "sine.inOut" : "power3.out", immediateRender: false}, tMove);
        }
        tl.to(actorState, {hand: wantHand, duration: 0.12, ease: "power1.out", immediateRender: false}, Math.max(tMove, wp.t - settle - 0.08));
      }

      if (wp.action === "click") {
        fireClick(wp.t, tx, ty, wp.shotId, !wp.noSfx);
      }

      if (wp.retireArc) {
        const tOut = Math.min(wp.shotEnd - 0.04, wp.t + 0.38);
        if (tOut > wp.t + 0.08) {
          tl.to(actorState, {vis: 0, hand: 0, duration: 0.26, ease: "power2.in", immediateRender: false}, tOut);
        } else {
          tl.set(actorState, {vis: 0, hand: 0}, wp.shotEnd);
        }
      }
      prevWp = {x: tx, y: ty, t: wp.t, action: wp.action};
    });
  }

  window.KF = {B, T, W, H, FPS, U, PORTRAIT, SHOTS, el, esc, px, cased, words, revealWords, hideWords,
               browser, icon, CURSOR, HAND_CURSOR, drift, after, clamp, showAtZero, col, num, measureBox, camBus, fireFlare};

  window.KF.build = function () {
    if (window.KF.GL && window.KF.GL.mountStageBg) window.KF.GL.mountStageBg(bg);
    const sections = B.shots.map((s, i) => {
      const sec = el("section", "shot", stage.querySelector("#shots")); sec.id = s.id;
      const pal = s.theme || (T.shot_bgs && T.shot_bgs[i % T.shot_bgs.length]);
      if (T.photo && (s.params || {}).photo) {
        const ph = el("img", "bgphoto", sec); ph.src = T.photo;
        el("div", "bgscrim", sec);
        sec.style.setProperty("--fg", "#ffffff"); sec.style.setProperty("--muted", "rgba(255,255,255,.78)"); sec.style.color = "#fff";
        tl.fromTo(ph, {scale: 1.12}, {scale: 1.0, duration: s.dur + 1, ease: "sine.out"}, Math.max(0, s.start - 0.5));
      }
      if (pal) {
        if (pal.bg && !pal.transparent_bg) sec.style.background = pal.bg;
        if (pal.bg) sec.style.setProperty("--bg", pal.bg);
        if (pal.fg) { sec.style.color = pal.fg; sec.style.setProperty("--fg", pal.fg); sec.style.setProperty("--ink", pal.fg); }
        if (pal.muted) { sec.style.setProperty("--muted", pal.muted); sec.style.setProperty("--ink-muted", pal.muted); }
        if (pal.surface) sec.style.setProperty("--surface", pal.surface);
        if (pal.line) sec.style.setProperty("--line", pal.line);
        const pcol = pal.primary || pal.hl;
        if (pcol) { sec.style.setProperty("--primary", pcol); sec.style.setProperty("--brand", pcol); }
      }
      gsap.set(sec, {autoAlpha: 0});
      return sec;
    });

    // 1. Compute exact show/hide spans
    const {spans, tmeta} = computeSpans(B.shots);
    const shotMeta = B.shots.map(() => ({ways: [], entryBox: null, exitBox: null, exitAnchor: null, sub: null}));

    // 2. Build each shot's DOM & sub-timeline so real UI control coordinates are measured cleanly
    B.shots.forEach((s, i) => {
      const next = B.shots[i + 1], t0 = spans[i][0], lead = Math.max(0, s.lead || 0);
      const cs = s.motion && Number.isFinite(s.motion.camera_share) ? s.motion.camera_share : null;
      shotDriftFactor = cs == null ? 1 : Math.max(0.35, Math.min(1.6, cs / 0.22));
      const meta = shotMeta[i];
      const actorActive = Boolean(B.actor_enabled && s.actor && s.actor.active);

      const c = {
        t0, beat0: s.start - t0 + lead, beat: B.beat || 0.5, dur: s.start + s.dur - t0 + lead,
        motion: s.motion || null, continuity: s.continuity || null, actorActive,
        exit: !!next && (next.in || "cut") === "cut" && !((next.continuity || {}).mode === "shared_morph" || (next.continuity || {}).mode === "portal_zoom"),
        ev: (t, k, g, p) => { if (t >= lead) ev(t0 + t - lead, k, g, p, {shot: s.id}); },
        shell: (domNode, rad) => {
          const mb = domNode && domNode.getBoundingClientRect ? measureBox(domNode) : domNode;
          if (mb && mb.w > 8) {
            if (rad != null) mb.r = rad;
            meta.entryBox = mb;
            meta.entryNode = domNode;
          }
        },
        // Exit box for an object_morph: the element holding the shot's final state (no cursor waypoint).
        handoff: (domNode) => {
          const mb = measureBox(domNode);
          if (mb && mb.w > 4) { meta.exitBox = mb; meta.exitNode = domNode; meta.exitAnchor = [mb.cx, mb.cy]; }
        },
        way: (spec) => {
          if (!spec) return;
          let x = spec.x, y = spec.y, box = spec.box || null;
          if (spec.node) {
            const mb = measureBox(spec.node);
            if (mb) {
              x = x != null ? x : mb.x + mb.w * (spec.rx != null ? spec.rx : 0.5);
              y = y != null ? y : mb.y + mb.h * (spec.ry != null ? spec.ry : 0.5);
              if (!box) box = mb;
            }
          }
          if (!Number.isFinite(x) || !Number.isFinite(y)) return;
          const localT = Number.isFinite(spec.t) ? spec.t : c.dur * 0.5;
          if (localT < lead) return;
          const gT = clamp(t0 + localT - lead, spans[i][0] + 0.05, spans[i][1] - 0.04);
          meta.ways.push({
            x, y, t: gT,
            action: spec.action || "click",
            cursor: spec.cursor || "hand",
            noSfx: Boolean(spec.noSfx),
            shotId: s.id,
          });
          meta.exitAnchor = [x, y];
          if (box && box.w > 4) meta.exitBox = box;
        },
      };

      let sub;
      if (!SHOTS[s.template]) window.__messages.push({code: "unknown_template", text: s.template + " in shot " + s.id});
      try { sub = (SHOTS[s.template] || SHOTS.title)(sections[i], s.params || {}, c); }
      catch (e) { console.error(e); sub = gsap.timeline(); window.__messages.push({code: "shot_failed", text: s.id + ": " + e.message}); }
      shotDriftFactor = 1;
      meta.sub = {sub, lead, t0};

      if (!meta.entryBox && Array.isArray(s.continuity && s.continuity.to_box)) {
        meta.entryBox = normBoxToPx(s.continuity.to_box, null);
      }
      if (!meta.exitAnchor && Array.isArray(s.focal_out)) {
        meta.exitAnchor = [s.focal_out[0] * W, s.focal_out[1] * H];
      }
    });

    // 3. Schedule continuity transitions, section visibility, and shot sub-timelines
    B.shots.forEach((s, i) => {
      if (i > 0) scheduleTransition(sections[i - 1], sections[i], s, tmeta[i], shotMeta[i - 1], shotMeta[i]);
    });
    sections.forEach((sec, i) => {
      tl.set(sec, {autoAlpha: 1}, spans[i][0]);
      tl.set(sec, {autoAlpha: 0}, spans[i][1]);
    });
    shotMeta.forEach(m => {
      const {sub, lead, t0} = m.sub;
      tl.add(lead > 0 ? sub.pause().tweenFromTo(lead, Math.max(lead + 0.01, sub.duration()), {ease: "none"}) : sub, t0);
    });

    // 4. Build persistent protagonist cursor (#actor) across multi-shot arcs
    buildActorTimeline(B.shots, spans, tmeta, shotMeta);
    tl.set({}, {}, B.duration);

    window.__events = events;
    window.__duration = tl.duration();
    window.__actorState = () => ({
      visible: actorState.vis > 0.25,
      opacity: +actorState.vis.toFixed(3),
      x: +actorState.x.toFixed(1),
      y: +actorState.y.toFixed(1),
      hand: +actorState.hand.toFixed(2),
    });

    window.__qc = (safe = 0.04, minPx = 22) => {
      const sr = stage.getBoundingClientRect(), out = [], boxes = [], seen = [];
      window.__qcN = window.__qcN || 0;
      (window.__messages || []).forEach(m => {
        if (m && (m.code === "unknown_template" || m.code === "shot_failed")) {
          out.push({code: m.code, shot: "runtime", txt: m.text});
        }
      });
      const shown = n => { let a = 1; for (let e = n; e && e !== stage; e = e.parentElement) {
        const cs = getComputedStyle(e); if (cs.display === "none" || cs.visibility === "hidden") return 0; a *= +cs.opacity; } return a; };
      document.querySelectorAll("#shots *").forEach(n => {
        if (![...n.childNodes].some(c => c.nodeType === 3 && c.textContent.trim())) return;
        if (shown(n) < 0.6) return;
        const r = n.getBoundingClientRect();
        if (r.width < 2 || r.height < 2) return;
        if (r.right < sr.left || r.left > sr.right || r.bottom < sr.top || r.top > sr.bottom) return;
        const pxSize = parseFloat(getComputedStyle(n).fontSize) * (r.height / Math.max(1, n.offsetHeight || r.height));
        const txt = n.textContent.trim().slice(0, 40), shot = n.closest("section")?.id;
        if (r.left < sr.left + W * safe || r.right > sr.right - W * safe || r.top < sr.top + H * safe || r.bottom > sr.bottom - H * safe)
          if (!n.closest(".winview,.screen,.plane,.float,.bleed,.ux-clip")) out.push({code: "unsafe", shot, txt});
        if (pxSize * (1080 / Math.min(W, H)) < minPx && !n.closest(".winview,.screen,.plane,.float,.urlpill,.ux-chrome"))
          out.push({code: "small", shot, txt, px: +pxSize.toFixed(1)});
        // overlap uses what is on screen: a word rising inside its .wm reveal mask is clipped to that mask
        const m = n.parentElement && n.parentElement.closest(".wm"), mr = m && m.getBoundingClientRect();
        const vr = mr ? {left: Math.max(r.left, mr.left), right: Math.min(r.right, mr.right),
                         top: Math.max(r.top, mr.top), bottom: Math.min(r.bottom, mr.bottom)} : r;
        vr.width = Math.max(0, vr.right - vr.left); vr.height = Math.max(0, vr.bottom - vr.top);
        boxes.push({r: vr, shot, txt, n});
        if (!n.dataset.qc) n.dataset.qc = String(++window.__qcN);
        if (shown(n) >= 0.9 && !n.closest(".urlpill,.screen,.plane,.float,.ux-chrome"))
          seen.push({id: n.dataset.qc, shot, words: n.textContent.trim().split(/\s+/).length});
      });
      for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i], b = boxes[j];
        if (a.n.contains(b.n) || b.n.contains(a.n)) continue;
        const ix = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), iy = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
        if (ix > 4 && iy > 4 && ix * iy > 0.25 * Math.min(a.r.width * a.r.height, b.r.width * b.r.height))
          out.push({code: "overlap", shot: a.shot, txt: a.txt + " | " + b.txt});
      }
      out.seen = seen;
      return {issues: out, seen, actor: window.__actorState()};
    };

    window.__seek = f => {
      const t = Math.max(0, f) / FPS;
      tl.seek(t, false);
      after.forEach(fn => fn());
      if (window.KF && window.KF.GL) window.KF.GL.renderAll(t);
      drawGrain(f);
      return true;
    };

    const clipLoads = [];
    const clipCache = (window.__clipCache = []);
    B.shots.forEach(s => {
      const cl = s.params && s.params.clip;
      if (cl && Array.isArray(cl.frames)) {
        cl.frames.forEach(src => {
          const im = new Image();
          im.src = src;
          clipCache.push(im);
          clipLoads.push(im.decode().catch(() => {}));
        });
      }
    });
    const imgs = [...document.images].map(im => im.decode().catch(() => window.__messages.push({code: "image_failed", text: im.src})));
    const glLoads = window.__glLoads || [];
    Promise.all([document.fonts.ready, ...imgs, ...clipLoads, ...glLoads]).then(() => { calibrateMorphs(); window.__seek(0); window.__ready = true; });
  };
})();
