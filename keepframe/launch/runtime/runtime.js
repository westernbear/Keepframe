// Keepframe launch runtime: builds one paused GSAP timeline from window.BOARD and exposes the renderer contract
// (__ready, __seek(f) with fractional f for motion-blur sub-frames, __events for sound spotting).
(function () {
  const B = window.BOARD, T = B.theme, W = B.size[0], H = B.size[1], FPS = B.fps;
  // 9:16 is watched on a phone: type and spacing 1.3x (studio verticals fill ~26% of the frame; ours filled 6%)
  const PORTRAIT = H > W, U = Math.min(W, H) / 1080 * (PORTRAIT ? 1.3 : 1);
  const stage = document.getElementById("stage");
  const tl = gsap.timeline({paused: true});
  const events = [], after = [], loaded = [];
  gsap.registerPlugin(CustomEase);
  const TM = T.motion || {};
  CustomEase.create("kfOut", TM.ease_out || "M0,0 C0.16,1 0.3,1 1,1");          // expo-like settle used by most entrances
  CustomEase.create("kfInOut", TM.ease_inout || "M0,0 C0.7,0 0.2,1 1,1");          // camera moves: slow start, hard brake
  CustomEase.create("kfIn", TM.ease_in || "M0,0 C0.6,0 0.9,0.4 1,1");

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
    if (B.product.url) el("div", "urlpill", bar, esc(B.product.url.replace(/^https?:\/\//, "").replace(/\/$/, "")));
    const view = el("div", "winview", win);
    const ratio = shot.h && shot.w ? Math.min(shot.h / shot.w, 0.62) : 0.5625;
    view.style.height = (w * ratio) + "px";
    const img = el("img", "", view);
    img.src = shot.path;
    return {win, view, img, h: w * ratio + 38 * U};
  }
  const CURSOR = '<svg viewBox="0 0 24 24" width="100%" height="100%"><path d="M4 2l15 9.5-6.6 1.4 4 7.6-3 1.5-4-7.7L4 19z" fill="#fff" stroke="#111" stroke-width="1.3" stroke-linejoin="round"/></svg>';
  const ICONS = {
    bolt: "M13 2L4 14h7l-1 8 9-12h-7z", chart: "M4 20V10m6 10V4m6 16v-7m4 7H2", lock: "M6 10V7a6 6 0 0112 0v3M5 10h14v11H5z",
    spark: "M12 2l2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4z", users: "M9 11a4 4 0 100-8 4 4 0 000 8zm-7 10a7 7 0 0114 0m1-10a3 3 0 100-6m2 16a6 6 0 00-3-5",
    clock: "M12 22a10 10 0 100-20 10 10 0 000 20zm0-15v5l3 3", link: "M10 14a5 5 0 007 0l3-3a5 5 0 00-7-7l-1 1m-1 9a5 5 0 01-7 0 5 5 0 010-7l3-3a5 5 0 017 0",
    check: "M4 12l5 5L20 6", globe: "M12 22a10 10 0 100-20 10 10 0 000 20zM2 12h20M12 2a15 15 0 010 20 15 15 0 010-20",
  };
  const icon = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[name] || ICONS.spark}"/></svg>`;

  // camera: every shot drifts so nothing is ever fully static (a constant in professional edits)
  // camera glide: studio films move the whole frame (global motion share median 0.23 over 8 references, ours was
  // 0.03-0.21 with a 3% scale drift only); a slow pan + push per shot, direction alternating shot to shot
  let glideDir = 1, shotDriftFactor = 1;
  function drift(sub, cam, dur, amt = 0.035, panScale = 1) {
    const k = (T.drift ?? 1) * shotDriftFactor;
    if (k <= 0.05) return;
    glideDir = -glideDir;
    const pan = W * 0.025 * k * panScale * (PORTRAIT ? 0.6 : 1);   // left-anchored layouts pass a smaller pan
    sub.fromTo(cam, {scale: 1, x: glideDir * pan, y: H * 0.008 * k},
      {scale: 1 + amt * Math.max(1, k), x: -glideDir * pan, y: -H * 0.008 * k, duration: dur, ease: "sine.inOut"}, 0);
  }

  const SHOTS = {};

  SHOTS.title = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    if (p.kicker) {
      const k = el("div", "kicker", cam, esc(cased(p.kicker)));
      sub.fromTo(k, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.5, ease: "kfOut"}, 0.05);
    }
    const orient=B.shots.some(s=>s.id===root.id && s.role==="orient");
    if (orient && !p.sub && !p.kicker) {
      // A prose opening is read as one phrase. Fit after fonts load; a
      // long product term must not get clipped under a word mask.
      const phrase=el("div","words h1",cam,esc(p.text || ""));
      Object.assign(phrase.style,{width:"84%",textWrap:"balance",overflowWrap:"anywhere",lineHeight:"1.08"});
      loaded.push(()=>{
        let px=Math.min(W*.11,H*.137);
        phrase.style.fontSize=px+"px";
        while (px > Math.min(W,H)*.044 && (phrase.scrollHeight>H*.68 || phrase.scrollWidth>W*.85)) {
          px*=.95;
          phrase.style.fontSize=px+"px";
        }
      });
      sub.fromTo(phrase,{opacity:0,y:13*U},{opacity:1,y:0,duration:.16,ease:"kfOut"},0);
      if (c.exit) sub.to(phrase,{opacity:0,y:-9*U,duration:.14,ease:"kfIn"},Math.max(.16,c.dur-.14));
      sub.set({}, {}, c.dur);
      return sub;
    }
    const ws = words(cam, p.text, "h1", p.highlight);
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

  SHOTS.words = (root, p, c) => {   // cycling word: "Plan. → Build. → Ship."
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    const row = el("div", "h1 cycle", cam);
    if (p.prefix) el("span", "prefix", row, esc(cased(p.prefix)) + "&nbsp;");
    const slot = el("span", "slot", row);
    const n = p.words.length, step = c.dur / n;
    p.words.forEach((w, i) => {
      const m = el("span", "wm abs", slot), x = el("span", "wi" + (i === n - 1 ? " hl" : ""), m, esc(cased(w)));
      const t = i * step;
      sub.fromTo(x, {yPercent: 115}, {yPercent: 0, duration: 0.45, ease: "kfOut"}, i ? t - 0.04 : 0.02);
      if (i < n - 1) sub.to(x, {yPercent: -115, duration: 0.3, ease: "kfIn", immediateRender: false}, t + step - 0.12);
      c.ev(t + 0.02, i === n - 1 ? "pop" : "tick", -6);
    });
    slot.style.minWidth = Math.max(...p.words.map(w => w.length)) * 0.58 + "em";
    drift(sub, cam, c.dur, 0.05);
    return sub;
  };

  SHOTS.ui_hero = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center persp", root);
    const glow = el("div", "glow", cam);
    let head = null;
    if (p.headline) { head = words(cam, p.headline, "h2 above", p.highlight); revealWords(sub, head, 0.05, {dur: 0.6}); }
    const ratio = Math.min((p.shot.h || 9) / (p.shot.w || 16), 0.62);
    // headline + window must stay inside the 4% safe area (QC "unsafe" on tall screenshots)
    const w = Math.min(W * (PORTRAIT ? 0.9 : 0.66), (H * (p.headline ? 0.66 : 0.8)) / ratio);
    const b = browser(cam, p.shot, w);
    sub.fromTo(b.win, {rotationX: 38, y: H * 0.45, scale: 0.86, opacity: 0},
      {rotationX: 10, y: 0, scale: 1, opacity: 1, duration: 1.25, ease: "kfOut"}, 0.12);
    sub.to(b.win, {rotationX: 0, duration: c.dur - 1.2, ease: "power1.inOut", immediateRender: false}, 1.2);
    sub.fromTo(glow, {opacity: 0, scale: 0.6}, {opacity: 0.75, scale: 1, duration: 1.4, ease: "kfOut"}, 0.2);
    sub.fromTo(b.img, {y: 0}, {y: -Math.max(0, (p.shot.h / p.shot.w) * w - b.h + 38 * U) * 0.25, duration: c.dur, ease: "power1.inOut"}, 0);
    c.ev(0.12, "whoosh", -4); c.ev(1.0, "shimmer", -14);
    drift(sub, cam, c.dur, 0.05);
    return sub;
  };

  SHOTS.ui_zoom = (root, p, c) => {   // camera into a region of the UI, cursor clicks it, label pops
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    const w = W * (PORTRAIT ? 0.94 : 0.8);
    const b = browser(cam, p.shot, w);
    const ih = (p.shot.h / p.shot.w) * w;
    const [fx, fy, fw, fh] = p.focus || [0.3, 0.2, 0.4, 0.3];
    const ring = el("div", "focusring", b.view);
    Object.assign(ring.style, {left: fx * w + "px", top: fy * ih + "px", width: fw * w + "px", height: fh * ih + "px"});
    const cur = el("div", "cursor", b.view, CURSOR);
    const ripple = el("div", "ripple", b.view);
    const cx = (fx + fw / 2) * w, cy = (fy + fh / 2) * ih;
    Object.assign(ripple.style, {left: cx + "px", top: cy + "px"});
    // zoom so the focus box fills ~55% of the frame width, centred
    const zoom = Math.min(2.6, Math.max(1.4, (W * 0.55) / (fw * w)));
    const rect = {x: (w / 2 - cx), y: (b.h / 2 - (cy + 38 * U))};
    sub.fromTo(b.win, {y: H * 0.15, opacity: 0, scale: 0.94}, {y: 0, opacity: 1, scale: 1, duration: 0.7, ease: "kfOut"}, 0);
    const tz = 0.45;
    sub.fromTo(cam, {scale: 1, x: 0, y: 0}, {scale: zoom, x: rect.x * zoom, y: rect.y * zoom, duration: 1.0, ease: "kfInOut"}, tz);
    c.ev(tz + 0.1, "whoosh", -6, 0.2);
    const tc = Math.min(c.dur - 1.0, tz + 1.15);
    sub.fromTo(cur, {x: cx + w * 0.25, y: cy + ih * 0.3, opacity: 0}, {x: cx, y: cy, opacity: 1, duration: 0.6, ease: "power3.out"}, tc - 0.6);
    sub.to(cur, {scale: 0.82, duration: 0.07, yoyo: true, repeat: 1, ease: "power1.inOut", immediateRender: false}, tc);
    sub.fromTo(ripple, {scale: 0, opacity: 0.7}, {scale: 3, opacity: 0, duration: 0.6, ease: "power2.out"}, tc);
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
    if (p.title) { head = words(cam, p.title, "h2 above"); revealWords(sub, head, 0, {dur: 0.6}); }
    const grid = el("div", "grid", cam);
    const items = p.items.slice(0, PORTRAIT ? 3 : 4);
    const rate = Math.min(1, c.dur / 2.2);
    items.forEach((it, i) => {
      const card = el("div", "card", grid);
      el("div", "icon", card, icon(it.icon));
      el("div", "ctitle", card, esc(it.title));
      if (it.body) el("div", "cbody", card, esc(it.body));
      const t = (0.3 + i * 0.14) * rate, enter = 0.8 * rate;
      sub.fromTo(card, {y: 90 * U, opacity: 0, rotationX: -25, scale: 0.92},
        {y: 0, opacity: 1, rotationX: 0, scale: 1, duration: enter, ease: "back.out(1.3)"}, t);
      sub.to(card, {y: -10 * U * (i % 2 ? 1 : -1), duration: Math.max(0, c.dur - t - enter), ease: "sine.inOut", immediateRender: false}, t + enter);
      c.ev(t + 0.05, "pop", -9, (i / Math.max(1, items.length - 1) - 0.5) * 0.6);
    });
    drift(sub, cam, c.dur, 0.03);
    return sub;
  };
  SHOTS.grid_reveal = SHOTS.features; // director uses this name for its short-form grid

  SHOTS.stat = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    const num = el("div", "stat", cam);
    const lab = el("div", "sub", cam, esc(p.label || ""));
    const st = {v: 0}, dec = String(p.value).includes(".") ? 1 : 0;
    sub.fromTo(st, {v: 0}, {v: +p.value, duration: 1.3, ease: "expo.out"}, 0.1);
    after.push(() => { num.textContent = (p.prefix || "") + st.v.toFixed(dec) + (p.suffix || ""); });
    sub.fromTo(num, {scale: 0.7, opacity: 0}, {scale: 1, opacity: 1, duration: 0.7, ease: "back.out(1.6)"}, 0.05);
    sub.fromTo(lab, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.6, ease: "kfOut"}, 0.5);
    for (let k = 0; k < 6; k++) c.ev(0.1 + k * k * 0.03, "tick", -12 - k);
    c.ev(1.2, "pop", -6);
    drift(sub, cam, c.dur, 0.04);
    return sub;
  };

  SHOTS.split = (root, p, c) => {   // copy on one side, UI with floating crops on the other
    const sub = gsap.timeline();
    const cam = el("div", "cam split" + (PORTRAIT ? " stacked" : ""), root);
    const left = el("div", "col text", cam);
    const ws = words(left, p.title, "h2", p.highlight);
    revealWords(sub, ws, 0.05, {dur: 0.65});
    if (p.body) { const b = el("div", "sub left", left, esc(p.body)); sub.fromTo(b, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.6, ease: "kfOut"}, 0.4); }
    const right = el("div", "col visual persp", cam);
    const w = W * (PORTRAIT ? 0.86 : 0.5);
    const bw = browser(right, p.shot, w);
    sub.fromTo(bw.win, {x: 120 * U, rotationY: -18, opacity: 0}, {x: 0, rotationY: -8, opacity: 1, duration: 1.0, ease: "kfOut"}, 0.1);
    sub.to(bw.win, {rotationY: -3, duration: c.dur - 1.1, ease: "sine.inOut", immediateRender: false}, 1.1);
    c.ev(0.1, "swoosh", -6, 0.3);
    const ih = (p.shot.h / p.shot.w) * w;
    (p.crops || []).slice(0, 3).forEach((r, i) => {
      const [x, y, cw, ch] = r;
      const f = el("div", "float", right);
      const s = 1.25;
      Object.assign(f.style, {width: cw * w * s + "px", height: ch * ih * s + "px", backgroundImage: `url("${p.shot.path}")`,
        backgroundSize: `${w * s}px ${ih * s}px`, backgroundPosition: `${-x * w * s}px ${-y * ih * s}px`,
        left: (i % 2 ? 58 : -6) + "%", top: (18 + i * 26) + "%"});
      const t = 0.7 + i * 0.22;
      sub.fromTo(f, {opacity: 0, scale: 0.7, z: -200}, {opacity: 1, scale: 1, z: 80, duration: 0.7, ease: "back.out(1.5)"}, t);
      sub.to(f, {y: (i % 2 ? 12 : -12) * U, duration: c.dur - t - 0.7, ease: "sine.inOut", immediateRender: false}, t + 0.7);
      c.ev(t, "pop", -8, 0.4);
    });
    if (c.exit) hideWords(sub, ws, c.dur - 0.36);
    return sub;
  };

  SHOTS.mobile = (root, p, c) => {
    const sub = gsap.timeline();
    const cam = el("div", "cam persp " + (p.title && !PORTRAIT ? "split" : "center"), root);   // .center would force a column
    let ws = null;
    if (p.title) { const t = el("div", "col text", cam); ws = words(t, p.title, "h2", p.highlight); revealWords(sub, ws, 0.05, {dur: 0.65}); }
    const ph = el("div", "phone", cam), scr = el("div", "screen", ph), img = el("img", "", scr);
    img.src = p.shot.path;
    el("i", "notch", ph);
    const phH = H * (p.title && PORTRAIT ? 0.6 : 0.78), phW = phH * 0.47;
    Object.assign(ph.style, {width: phW + "px", height: phH + "px"});
    sub.fromTo(ph, {y: H * 0.6, rotation: 8, rotationY: -25}, {y: 0, rotation: 0, rotationY: -10, duration: 1.1, ease: "kfOut"}, 0.05);
    sub.to(ph, {rotationY: 6, duration: c.dur - 1.1, ease: "sine.inOut", immediateRender: false}, 1.1);
    const scroll = Math.max(0, (p.shot.h / p.shot.w) * phW - phH) * 0.6;
    sub.fromTo(img, {y: 0}, {y: -scroll, duration: c.dur - 1.0, ease: "power2.inOut"}, 0.9);
    c.ev(0.05, "whoosh", -5, -0.2);
    return sub;
  };

  SHOTS.prompt = (root, p, c) => {   // a recreated input: the prompt types on, Enter, results stream in
    const sub = gsap.timeline();
    const cam = el("div", "cam center persp", root);
    const panel = el("div", "pbox", cam);
    const row = el("div", "prow", panel);
    el("div", "picon", row, icon(p.icon || "spark"));
    const field = el("div", "pfield", row);
    const txt = el("span", "ptext", field), caret = el("i", "caret", field), ph = el("span", "pph", field, esc(p.placeholder || "Ask anything…"));
    const go = el("div", "pgo", row, icon("check"));
    const text = String(p.text || "");
    const st = {n: 0};
    // typing takes at most ~45% of the shot so the answer is on screen long enough to read
    const tType = Math.min(0.45, c.dur * 0.12), cps = Math.max(22, text.length / Math.max(0.6, c.dur * 0.45)), tEnd = tType + text.length / cps;
    sub.fromTo(panel, {y: 60 * U, opacity: 0, rotationX: 18}, {y: 0, opacity: 1, rotationX: 6, duration: 0.8, ease: "kfOut"}, 0);
    sub.to(panel, {rotationX: 0, duration: c.dur - 0.8, ease: "sine.inOut", immediateRender: false}, 0.8);
    sub.fromTo(st, {n: 0}, {n: text.length, duration: text.length / cps, ease: "none"}, tType);
    after.push(() => { const k = Math.round(st.n); txt.textContent = text.slice(0, k); ph.style.display = k ? "none" : ""; });
    for (let i = 0; i < 9; i++) sub.fromTo(caret, {opacity: 1}, {opacity: i % 2 ? 1 : 0, duration: 0.01, immediateRender: false}, tEnd + 0.25 + i * 0.27);
    for (let k = 0; k < text.length; k += 3) c.ev(tType + k / cps, "type", -12, 0.1);
    sub.fromTo(go, {scale: 1}, {scale: 0.85, duration: 0.08, yoyo: true, repeat: 1, immediateRender: false}, tEnd + 0.15);
    c.ev(tEnd + 0.15, "click", -4);
    const res = (p.results || []).slice(0, PORTRAIT ? 4 : 5);
    if (res.length) {
      const list = el("div", "plist", panel);
      // the panel grows as the answer arrives instead of reserving empty space while the prompt types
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
    drift(sub, cam, c.dur, 0.04);
    return sub;
  };

  SHOTS.ui_plane = (root, p, c) => {   // the UI lies on a tilted plane; the camera glides across it (calm, continuous)
    const sub = gsap.timeline();
    const cam = el("div", "cam plane3d", root);
    const plane = el("div", "plane", cam);
    const w = PORTRAIT ? H * 0.95 : W * 1.15, ih = (p.shot.h / p.shot.w) * w;   // portrait: the plane spans the tall frame
    Object.assign(plane.style, {width: w + "px", height: ih + "px", left: (W - w) / 2 + "px", top: (H - ih) / 2 + "px"});
    const img = el("img", "", plane); img.src = p.shot.path;
    el("div", "fog", root);
    const [fx, fy, fw, fh] = p.focus || [0.3, 0.25, 0.4, 0.3];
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

  function placeRecordedDetail(view, source, detail) {
    const [x,y,w,h] = detail.viewport;
    const [cx,cy,cw,ch] = detail.crop;
    Object.assign(view.style,{position:"absolute",left:`${x*W}px`,top:`${y*H}px`,
      width:`${w*W}px`,height:`${h*H}px`});
    Object.assign(source.style,{position:"absolute",left:`${-cx/cw*w*W}px`,top:`${-cy/ch*h*H}px`,
      width:`${w/cw*W}px`,height:`${h/ch*H}px`});
  }

  function recordedOutcomeClose(root, p, c, sub) {
    const detail = p.handoff.detail;
    const view = el("div", "kf-witness-carry kf-demo-media", root);
    const surface = el("div", "kf-demo-camera", view);
    const image = el("img", "", surface);
    image.src = p.handoff.frame;
    image.alt = "";
    image.dataset.witnessHandoff = "1";
    placeRecordedDetail(view,surface,detail);
    if (detail.heading_view) {
      const label=el("div","kf-demo-media",root);
      const im=el("img","",label);
      im.alt="";
      im.src=p.handoff.frame;
      Object.assign(label.style,{outline:"none",boxShadow:"none",borderRadius:Math.max(3,8*U)+"px"});
      placeRecordedDetail(label,im,detail.heading_view);
    }
    const stack = detail.layout === "stack";
    const words = el("div", "kf-detail-close", root);
    Object.assign(words.style,{position:"absolute",left:stack?"8%":"64%",right:stack?"8%":"5%",
      top:stack?`${Math.max(.51,detail.viewport[1]+detail.viewport[3]+.065)*100}%`:"19%",bottom:stack?"9%":"19%",display:"flex",flexDirection:"column",justifyContent:"center",
      gap:`${Math.max(8, 18*U)}px`,textAlign:stack?"center":"left"});
    if (detail.copy_viewport) {
      const [x,y,w,h] = detail.copy_viewport;
      Object.assign(words.style,{left:`${100*x}%`,top:`${100*y}%`,right:"",bottom:"",
        width:`${100*w}%`,height:`${100*h}%`});
    }
    let brand = null;
    if (p.name) {
      brand=el("div","kf-witness-brand",words);
      brand.textContent=p.name;
      Object.assign(brand.style,{fontFamily:"var(--fb)",fontWeight:"700",fontSize:`${Math.max(13,42*U)}px`,
        letterSpacing:".025em",color:"var(--fg)",opacity:".82",overflowWrap:"anywhere",flexShrink:0});
    }
    const line=el("div", "kf-witness-takeaway", words);
    line.textContent=p.payoff.editor_takeaway;
    line.dataset.witnessTakeaway="1";
    Object.assign(line.style,{fontFamily:"var(--fh)",fontWeight:"740",
      fontSize:`${Math.max(20, (stack?77:71)*U)}px`,lineHeight:"1.06",textWrap:"balance",overflowWrap:"anywhere",color:"var(--fg)",flexShrink:0});
    const integrated=detail.composition==="embedded_original_host";
    if (integrated) {
      // Keep the recorded result registered. Type occupies only blank margin
      // and scales with the canvas, including the half-size review pass.
      const [x,y,width,height]=detail.viewport;
      const available=1-y-height-.08;
      const column=Math.min(.86,Math.max(width,.64));
      const side=detail.side_read_box;
      const size=side ? Math.min(W*.043,H*.072) : Math.min(W*.055,H*.060);
      Object.assign(view.style,{boxShadow:"0 "+(3*U)+"px "+(18*U)+"px rgba(12,24,32,.075)",outline:"none"});
      Object.assign(words.style,{left:((1-column)*50)+"%",right:"",width:(column*100)+"%",
        top:((y+height+.032)*100)+"%",height:(available*100)+"%",bottom:"",
        gap:Math.min(W,H)*.015+"px",justifyContent:"flex-start",textAlign:"left"});
      if (side) {
        const [a,b,c,d]=side;
        Object.assign(words.style,{left:(a*100)+"%",top:(b*100)+"%",width:(c*100)+"%",
          height:(d*100)+"%",justifyContent:"center"});
      }
      if (brand) Object.assign(brand.style,{fontSize:(size*.66)+"px",opacity:".74",letterSpacing:".012em"});
      line.dataset.demoPhase="takeaway";
      Object.assign(line.style,{fontWeight:"640",fontSize:size+"px",letterSpacing:"-.02em",lineHeight:"1.13",textWrap:"pretty"});
      loaded.push(() => {
        for (const f of [1,.95,.90,.85,.80,.75]) {
          line.style.fontSize = size*f+"px";
          const total = line.getBoundingClientRect().height + (brand ? brand.getBoundingClientRect().height
            + parseFloat(getComputedStyle(words).gap) : 0);
          if (total <= words.getBoundingClientRect().height) break;
        }
      });
    }
    if (detail.copy_viewport && !integrated) loaded.push(() => {
      const originalLine = parseFloat(line.style.fontSize);
      const originalBrand = brand ? parseFloat(brand.style.fontSize) : 0;
      for (const f of [1, .96, .92, .88, .84, .80, .76]) {
        line.style.fontSize = `${Math.max(20,originalLine*f)}px`;
        if (brand) brand.style.fontSize = `${Math.max(13,originalBrand*f)}px`;
        const textH = line.getBoundingClientRect().height + (brand ? brand.getBoundingClientRect().height : 0);
        const gap = brand ? parseFloat(getComputedStyle(words).gap) : 0;
        if (textH + gap + 8*U <= words.getBoundingClientRect().height) break;
      }
    });
    sub.fromTo(words,{opacity:0,y:7*U},{opacity:1,y:0,duration:.22,ease:"kfOut"},.05);
    sub.set({}, {}, c.dur);
    return sub;
  }

  function recordedPairedClose(root,p,c,sub) {
    const layout = p.handoff.paired, design=p.closing_art;
    const typeU = U * (layout.copy_type_scale || 1);
    const placed = [];
    for (const pane of layout.panes) {
      const view = el("div","kf-demo-media",root);
      view.dataset.sourcePane = pane.role;
      const surface = el("div","kf-demo-camera",view);
      const img = el("img","",surface);
      img.src = p.handoff.frame;
      img.dataset.witnessHandoff = "1";
      img.alt = "";
      placeRecordedDetail(view,surface,pane);
      placed.push({pane,view,surface});
    }
    if (design?.focus) {
      const {pane:target,start_s:start,settle_s:settle}=design.focus;
      const clock={sec:0};
      sub.fromTo(clock,{sec:0},{sec:c.dur,duration:c.dur,ease:"none"},0);
      const proof=placed.find(v=>v.pane.role==="result");
      const support=placed.find(v=>v.pane.role==="control");
      after.push(() => {
        const amount=clamp((clock.sec-start)/Math.max(.05,settle-start),0,1);
        const move=amount*amount*(3-2*amount);
        const viewport=proof.pane.viewport.map((v,i)=>v+(target.viewport[i]-v)*move);
        placeRecordedDetail(proof.view,proof.surface,{crop:target.crop,viewport});
        const fade=clamp((clock.sec-start)/.20,0,1);
        if (support) support.view.style.opacity=String(1-fade*fade*(3-2*fade));
      });
    }

    const [x,y,w,h] = design?.copy?.viewport || layout.copy_viewport;
    const words = el("div","kf-detail-close",root);
    Object.assign(words.style,{position:"absolute",left:`${x*100}%`,top:`${y*100}%`,
       width:`${w*100}%`,height:`${h*100}%`,display:"flex",flexDirection:"column",
       justifyContent:"center",gap:`${design?.copy?.gap_px ?? Math.max(8,18*typeU)}px`,
       textAlign:design?"left":"center"});
    const mark=design?.copy?.brand ?? p.name;
    let brand = null;
    if (mark) {
      brand=el("div","kf-witness-brand",words);
      brand.textContent=mark;
      Object.assign(brand.style,{fontFamily:"var(--fb)",fontWeight:design?"620":"700",
         fontSize:`${design?.copy?.brand_px ?? Math.max(13,42*typeU)}px`,
         letterSpacing:design?".085em":".025em",color:"var(--fg)",opacity:design?".71":".82",
         overflowWrap:"anywhere",flexShrink:0});
    }
    const line=el("div","kf-witness-takeaway",words);
    line.textContent=design?.copy?.headline ?? p.payoff.editor_takeaway;
    line.dataset.witnessTakeaway="1";
    Object.assign(line.style,{fontFamily:"var(--fh)",fontWeight:design?"var(--hw)":"740",
       fontSize:`${design?.copy?.headline_px ?? Math.max(20,77*typeU)}px`,
       letterSpacing:design?"-.029em":"",lineHeight:"1.06",textWrap:design?"wrap":"balance",
       overflowWrap:"anywhere",color:"var(--fg)",flexShrink:0});
    if (design) loaded.push(() => {
      const baseHead=parseFloat(line.style.fontSize);
      const baseBrand=brand ? parseFloat(brand.style.fontSize) : 0;
      for (const f of [1,.96,.92,.88,.84,.80]) {
        line.style.fontSize=`${baseHead*f}px`;
        if (brand) brand.style.fontSize=`${baseBrand*f}px`;
        const pixels=line.getBoundingClientRect().height+(brand ? brand.getBoundingClientRect().height+design.copy.gap_px : 0);
        if (pixels<=words.getBoundingClientRect().height-2) break;
      }
    });
    sub.fromTo(words,{opacity:0,y:(design?4:7)*U},{opacity:1,y:0,duration:design?.focus?.settle_s ? .18 : .22,ease:"kfOut"},
      design?.focus ? Math.max(.09,design.focus.settle_s-.16) : .05);
    sub.set({}, {}, c.dur);
    return sub;
  }

  SHOTS.logo = (root, p, c) => {
    const sub = gsap.timeline();
    if (p.compact && p.handoff?.source === "recorded_frame" && p.payoff?.text
        && p.handoff.width > 0 && p.handoff.height > 0) {
      if (p.handoff.paired && p.payoff.editor_takeaway) {
        return recordedPairedClose(root,p,c,sub);
      }
      if (p.handoff.detail && p.payoff.editor_takeaway) {
        return recordedOutcomeClose(root,p,c,sub);
      }
      // Match the real last held frame, then let it recede before the
      // editorial takeaway becomes the focal text. No new product UI is drawn.
      const data = p.handoff;
      const a = data.width / data.height;
      const mw = Math.min(W * (PORTRAIT ? .92 : .88), H * .79 * a), mh = mw / a;
      const carry = el("div", "kf-witness-carry", root);
      Object.assign(carry.style, {position:"absolute", left:`${(W-mw)/2}px`, top:`${(H-mh)/2-30*U}px`,
        width:`${mw}px`, height:`${mh}px`, overflow:"hidden", borderRadius:`${18*U}px`,
        transformOrigin:"50% 50%", background:"var(--surface)"});
      const image = el("img", "", carry);
      image.src = data.frame;
      image.alt = "";
      image.dataset.witnessHandoff = "1";
      Object.assign(image.style,{display:"block",width:"100%",height:"100%",objectFit:"contain"});
      const trace = el("div", "kf-handoff-trace", root);
      trace.setAttribute("aria-hidden","true");
      const anchored = Array.isArray(data.result_rect) && data.result_rect.length === 4;
      const [rx, ry, rw, rh] = anchored ? data.result_rect : [0, 0, 1, 1];
      Object.assign(trace.style,{position:"absolute",left:`${(W-mw)/2 + rx*mw}px`,
        top:`${(H-mh)/2-30*U + ry*mh}px`,width:`${rw*mw}px`,height:`${rh*mh}px`,
        boxSizing:"border-box",border:`solid ${Math.max(1.5,3*U)}px var(--fg)`,
        borderRadius:`${(anchored ? 9 : 18)*U}px`,pointerEvents:"none",opacity:"0"});
      const words = el("div", "cam center", root);
      const brand = el("div", "kf-witness-brand", words);
      if (p.logo) {
        const mark = el("img", "", brand);
        mark.src = p.logo;
        mark.alt = p.name || "";
        mark.style.maxWidth = `${W * .24}px`;
        mark.style.maxHeight = `${58 * U}px`;
      } else if (p.name) {
        brand.textContent = p.name;
      } else {
        brand.style.display = "none";
      }
      Object.assign(brand.style,{fontFamily:"var(--fb)",fontWeight:"700",fontSize:`${Math.max(14, 48*U)}px`,
        color:"var(--fg)",opacity:".84",textAlign:"center",maxWidth:"82%"});
      const main = el("div", "kf-witness-takeaway", words);
      main.textContent = p.payoff.editor_takeaway || p.payoff.text;
      main.dataset.witnessTakeaway = "1";
      Object.assign(main.style,{fontFamily:"var(--fh)",fontWeight:"750",lineHeight:"1.03",
        fontSize:`${(PORTRAIT ? 74 : 82) * U}px`,maxWidth:"84%",textWrap:"balance",textAlign:"center",color:"var(--fg)"});
      if (p.cta || B.product.url) {
        const label = p.cta || B.product.url.replace(/^https?:\/\//, "").replace(/\/$/, "");
        el("div", "cta", words, esc(label));
      }
      const handoff = clamp(c.dur * .27, .26, .39);
      sub.fromTo(carry, {y:0,scale:1}, {y:-H*.055,scale:.95,duration:handoff,ease:"kfInOut"}, 0);
      sub.fromTo(carry, {opacity:1}, {opacity:0,duration:handoff*.92,ease:"power2.out"}, 0);
      // The product's frame becomes a brief graphic boundary, filling the
      // transition without putting two legible messages over each other.
      sub.to(trace, {opacity:.68,duration:handoff*.12,ease:"power1.out"}, handoff*.12);
      sub.to(trace, {left:W*.10,top:H*.35,width:W*.80,height:H*.30,rotation:0,
        duration:handoff*.87,ease:anchored ? "power2.out" : "kfInOut"}, handoff*.13);
      sub.to(trace, {opacity:0,duration:handoff*.24,ease:"power1.in"}, handoff*1.13);
      // By the time the takeaway can be read, the old UI text is already gone.
      sub.fromTo(words, {opacity:0,y:11*U}, {opacity:1,y:0,duration:Math.min(.23,c.dur * .24),ease:"kfOut"}, handoff*.84);
      c.ev(handoff*.75, "impact", -6);
      sub.set({}, {}, c.dur);
      return sub;
    }
    const cam = el("div", "cam center", root);
    const burst = el("div", "burst", cam);
    const lockup = el("div", "lockup", cam);
    let mark = null;
    if (p.logo) { mark = el("img", "logo", lockup); mark.src = p.logo; }
    const name = el("div", "brand", lockup);
    if (mark && p.wordmark) name.style.display = "none";   // a wordmark already spells the name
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
    if (p.compact) {
      // Size and readability have priority over the logo animation's default beat
      // grid. Keep the whole lockup visible and finish the small accent early.
      const cue = Math.min(.15, c.dur * .12);
      sub.set(burst, {opacity: 0}, 0);
      sub.fromTo(lockup, {opacity: .86, scale: .97}, {opacity: 1, scale: 1,
        duration: Math.min(.28, c.dur * .24), ease: "kfOut"}, 0);
      if (p.payoff?.source === "editor_annotation" && p.payoff.text) {
        const takeaway = el("div", "sub", cam, esc(p.payoff.text));
        takeaway.style.maxWidth = "84%";
        takeaway.style.fontWeight = "650";
        takeaway.style.color = "var(--fg)";
        sub.fromTo(takeaway, {opacity: .75, y: 7 * U}, {opacity: 1, y: 0,
          duration: Math.min(.24, c.dur * .19), ease: "kfOut"}, cue);
      }
      if (p.cta || B.product.url) {
        const label = p.cta || B.product.url.replace(/^https?:\/\//, "").replace(/\/$/, "");
        const pill = el("div", "cta", cam, esc(label));
        sub.fromTo(pill, {opacity: .72, y: 8 * U}, {opacity: 1, y: 0, duration: Math.min(.22, c.dur * .18), ease: "kfOut"}, cue);
      }
      c.ev(cue, "impact", -6);
      sub.set({}, {}, c.dur);
      return sub;
    }
    const hit = Math.max(0.3, c.beat0 + c.beat);   // one beat after the cut: on the grid, so the music's final hit can land on it
    sub.fromTo(burst, {scale: 0, opacity: 0.9}, {scale: 4, opacity: 0, duration: 1.1, ease: "expo.out"}, hit);
    if (mark) {
      const a0 = Math.max(0, c.beat0);   // anticipation from the cut to the hit, then a snap on the beat
      // visible from the cut (QC dead air: studio films have ~0 empty frames), growing into the hit
      sub.fromTo(mark, {scale: 0.72, rotation: -18, opacity: 0.85}, {scale: 0.9, rotation: -6, opacity: 1, duration: Math.max(0.15, hit - a0), ease: "power2.in"}, a0);
      sub.to(mark, {scale: 1, rotation: 0, duration: 0.7, ease: "back.out(2.2)", immediateRender: false}, hit);
    }
    sub.fromTo(chars, {yPercent: 100, opacity: 0}, {yPercent: 0, opacity: 1, duration: 0.55, ease: "kfOut", stagger: 0.03},
      mark ? Math.min(hit + 0.1, 0.55) : Math.max(0, c.beat0));
    c.ev(hit, "riser", -8); c.ev(hit, "impact", -2); c.ev(hit + 0.2, "shimmer", -12);
    if (p.tagline) { const t = el("div", "sub", cam, esc(p.tagline)); sub.fromTo(t, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.6, ease: "kfOut"}, hit + 0.55); }
    if (p.cta || B.product.url) {
      const pill = el("div", "cta", cam, esc(p.cta || B.product.url.replace(/^https?:\/\//, "").replace(/\/$/, "")));
      sub.fromTo(pill, {scale: 0.6, opacity: 0}, {scale: 1, opacity: 1, duration: 0.5, ease: "back.out(2)"}, hit + 0.85);
      c.ev(hit + 0.85, "blip", -10);
    }
    drift(sub, cam, c.dur, 0.03);
    return sub;
  };

  const overlay = document.getElementById("overlay");
  // each returns [time the incoming shot appears, time the outgoing shot disappears]
  const TRANS = {
    cut: (a, b, t) => { ev(t, "tick", -16); return [t, t]; },
    fade: (a, b, t, d) => {
      if (a) tl.fromTo(a, {opacity: 1}, {opacity: 0, duration: d * 0.45, ease: "power1.in", immediateRender: false}, t);
      tl.fromTo(b, {opacity: 0}, {opacity: 1, duration: d * 0.62, ease: "power1.out", immediateRender: false}, t + d * 0.38);
      return [t + d * 0.38, t + d];
    },
    whip: (a, b, t, d, dir) => {   // continuous pan: the next shot is already travelling in while the last one leaves
      const axis = (dir === "up" || dir === "down") ? "y" : "x";
      const span = axis === "y" ? H : W;
      const sign = (dir === "right" || dir === "down") ? 1 : -1;
      if (a) tl.fromTo(a, {[axis]: 0}, {[axis]: sign * span, duration: d, ease: "power2.in", immediateRender: false}, t);
      tl.fromTo(b, {[axis]: -sign * span}, {[axis]: 0, duration: d * 1.6, ease: "power3.out", immediateRender: false}, t + d * 0.55);
      ev(t + d * 0.6, "whoosh", -3, 0);
      return [t + d * 0.55, t + d];
    },
    zoom: (a, b, t, d, dir) => {
      const zoomOut = dir === "out";
      if (a) tl.fromTo(a, {scale: 1, opacity: 1}, {scale: zoomOut ? 0.58 : 1.8, opacity: 0, duration: d, ease: "power3.in", immediateRender: false}, t);
      tl.fromTo(b, {scale: zoomOut ? 1.5 : 0.6, opacity: 0}, {scale: 1, opacity: 1, duration: d * 1.4, ease: "power3.out", immediateRender: false}, t + d * 0.6);
      ev(t + d * 0.6, "swoosh", -4);
      return [t + d * 0.6, t + d];
    },
    slide: (a, b, t, d, dir) => {
      if (dir === "left" || dir === "right") {
        const s = dir === "right" ? 1 : -1;
        if (a) tl.fromTo(a, {x: 0, opacity: 1}, {x: s * W * 0.25, opacity: 0, duration: d, ease: "power3.in", immediateRender: false}, t);
        tl.fromTo(b, {x: -s * W}, {x: 0, duration: d * 1.5, ease: "power4.out", immediateRender: false}, t + d * 0.3);
      } else {
        const s = dir === "down" ? 1 : -1;
        if (a) tl.fromTo(a, {y: 0, opacity: 1}, {y: s * H * 0.25, opacity: 0, duration: d, ease: "power3.in", immediateRender: false}, t);
        tl.fromTo(b, {y: -s * H}, {y: 0, duration: d * 1.5, ease: "power4.out", immediateRender: false}, t + d * 0.3);
      }
      ev(t + d * 0.3, "swoosh", -5);
      return [t + d * 0.3, t + d];
    },
    iris: (a, b, t, d) => {
      tl.fromTo(b, {clipPath: "circle(0% at 50% 50%)"}, {clipPath: "circle(75% at 50% 50%)", duration: d * 2, ease: "kfInOut", immediateRender: false}, t);
      ev(t + 0.1, "swoosh", -6);
      return [t, t + d * 2];
    },
    panel: (a, b, t, d) => {   // a brand-coloured panel sweeps across and uncovers the next shot
      const pnl = el("div", "panel", overlay);
      tl.set(pnl, {display: "block"}, t);
      tl.fromTo(pnl, {scaleX: 0, transformOrigin: "0% 50%"}, {scaleX: 1, duration: d, ease: "power3.in", immediateRender: false}, t);
      tl.set(pnl, {transformOrigin: "100% 50%"}, t + d);
      tl.to(pnl, {scaleX: 0, duration: d * 1.2, ease: "power3.out", immediateRender: false}, t + d);
      tl.set(pnl, {display: "none"}, t + d * 2.2);
      ev(t + d, "whoosh", -4);
      return [t + d, t + d];
    },
  };

  const bg = document.getElementById("bg");
  if (T.background === "mesh" || T.background === "grid") {
    (T.blobs || [T.primary, T.accent || T.primary, T.primary]).forEach((col, i) => {
      const blob = el("div", "blob", bg);
      blob.style.background = `radial-gradient(circle, ${col} 0%, transparent 65%)`;
      tl.fromTo(blob, {xPercent: [-30, 40, 10][i], yPercent: [-20, 10, 50][i]},
        {xPercent: [20, -10, -30][i], yPercent: [10, -30, 0][i], duration: B.duration, ease: "sine.inOut"}, 0);
    });
  }
  if (T.background === "grid") el("div", "gridlines", bg);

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
    g2.fillStyle = tiles[Math.round(f) % tiles.length];   // sub-frames share their frame's grain
    g2.fillRect(0, 0, grain.width, grain.height);
  }

  // templates in other files register here before KF.build() (see runtime/shots_more.js)
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const COLORS = /^#[0-9a-f]{3,8}$|^rgba?\([\d\s.,%]+\)$|^var\(--[\w-]+\)$|^linear-gradient\(/i;
  const col = (v, d) => (typeof v === "string" && COLORS.test(v.trim()) ? v.trim() : d);
  const num = (v, d) => (Number.isFinite(+v) ? +v : d);
  // GSAP does not render sets scheduled at exactly t=0 when the playhead starts there.
  const showAtZero = (root, c) => { if (!c.t0) { root.style.opacity = "1"; root.style.visibility = "visible"; } };
  window.KF = {B, W, H, placeRecordedDetail, FPS, U, PORTRAIT, SHOTS, el, esc, px, cased, words, revealWords, hideWords,
               icon, CURSOR, drift, after, clamp, showAtZero, col, num};
  window.KF.build = function () {
    const sections = B.shots.map((s, i) => {
      const sec = el("section", "shot", stage.querySelector("#shots")); sec.id = s.id;
      const pal = s.theme || (T.shot_bgs && T.shot_bgs[i % T.shot_bgs.length]);   // per-shot or colourful polarity palette
      if (T.photo && (s.params || {}).photo) {   // licensed photo ground (images.py) with a slow push and a scrim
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
        if (pcol) { sec.style.setProperty("--primary", pcol); sec.style.setProperty("--brand", pcol); }   // a highlight in the shot's own colour would vanish
      }
      return sec;
    });
    // transitions first: they decide when each shot appears; a shot's own entrance starts then, so the incoming
    // content is already moving while the transition carries it in (one continuous move, never an empty frame)
    const spans = sections.map(() => [0, B.duration + 1]);
    B.shots.forEach((s, i) => {
      gsap.set(sections[i], {autoAlpha: 0});
      if (!i) return;
      const td = s.in === "cut" ? 0 : (s.td ?? 0.3);
      const [show, hide] = (TRANS[s.in] || TRANS.cut)(sections[i - 1], sections[i], s.start - td, td, s.dir);
      spans[i][0] = show; spans[i - 1][1] = hide;
    });
    sections.forEach((sec, i) => { tl.set(sec, {autoAlpha: 1}, spans[i][0]); tl.set(sec, {autoAlpha: 0}, spans[i][1]); });
    B.shots.forEach((s, i) => {
      const next = B.shots[i + 1], t0 = spans[i][0], lead = Math.max(0, s.lead || 0);
      const cs = s.motion && Number.isFinite(s.motion.camera_share) ? s.motion.camera_share : null;
      shotDriftFactor = cs == null ? 1 : Math.max(0.35, Math.min(1.6, cs / 0.22));
      // lead (set by the QC repair): the shot's own timeline is already `lead` seconds in when it appears
      const c = {t0, beat0: s.start - t0 + lead, beat: B.beat || 0.5, dur: s.start + s.dur - t0 + lead, motion: s.motion || null, exit: !!next && (next.in || "cut") === "cut",
                 ev: (t, k, g, p) => { if (t >= lead) ev(t0 + t - lead, k, g, p, {shot: s.id}); }};
      let sub;
      if (!SHOTS[s.template]) window.__messages.push({code: "unknown_template", text: s.template + " in shot " + s.id});
      try { sub = (SHOTS[s.template] || SHOTS.title)(sections[i], s.params || {}, c); }
      catch (e) { console.error(e); sub = gsap.timeline(); window.__messages.push({code: "shot_failed", text: s.id + ": " + e.message}); }
      shotDriftFactor = 1;
      tl.add(lead > 0 ? sub.pause().tweenFromTo(lead, Math.max(lead + 0.01, sub.duration()), {ease: "none"}) : sub, t0);
    });
    tl.set({}, {}, B.duration);

  window.__events = events;
    window.__duration = tl.duration();
    // layout QC at the current time: visible text that leaves the safe area, is too small to read, or collides
    window.__qc = (safe = 0.04, minPx = 22) => {
      const sr = stage.getBoundingClientRect(), out = [], boxes = [], seen = [];
      window.__qcN = window.__qcN || 0;
      const shown = n => { let a = 1; for (let e = n; e && e !== stage; e = e.parentElement) {
        const cs = getComputedStyle(e); if (cs.display === "none" || cs.visibility === "hidden") return 0; a *= +cs.opacity; } return a; };
      document.querySelectorAll("#shots *").forEach(n => {
        if (![...n.childNodes].some(c => c.nodeType === 3 && c.textContent.trim())) return;
        if (shown(n) < 0.6) return;
        const r = n.getBoundingClientRect();
        if (r.width < 2 || r.height < 2) return;
        if (r.right < sr.left || r.left > sr.right || r.bottom < sr.top || r.top > sr.bottom) return;   // off-frame: moving in/out
        const px = parseFloat(getComputedStyle(n).fontSize) * (r.height / Math.max(1, n.offsetHeight || r.height));
        const txt = n.textContent.trim().slice(0, 40), shot = n.closest("section")?.id;
        if (r.left < sr.left + W * safe || r.right > sr.right - W * safe || r.top < sr.top + H * safe || r.bottom > sr.bottom - H * safe)
          if (!n.closest(".winview,.screen,.plane,.float,.bleed")) out.push({code: "unsafe", shot, txt});
        if (px * (1080 / Math.min(W, H)) < minPx && !n.closest(".winview,.screen,.plane,.float,.urlpill")) out.push({code: "small", shot, txt, px: +px.toFixed(1)});
        boxes.push({r, shot, txt, n});
        if (!n.dataset.qc) n.dataset.qc = String(++window.__qcN);
        if (shown(n) >= 0.9 && !n.closest(".urlpill,.screen,.plane,.float"))   // callout chips inside a zoomed window are copy too
          seen.push({id: n.dataset.qc, shot, phase: n.dataset.demoPhase || null,
                     words: n.textContent.trim().split(/\s+/).length});
      });
      for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i], b = boxes[j];
        if (a.n.contains(b.n) || b.n.contains(a.n)) continue;
        const ix = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), iy = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
        if (ix > 4 && iy > 4 && ix * iy > 0.25 * Math.min(a.r.width * a.r.height, b.r.width * b.r.height)) out.push({code: "overlap", shot: a.shot, txt: a.txt + " | " + b.txt});
      }
      out.seen = seen;
      return {issues: out, seen};
    };
    const fx = document.getElementById("fx");
    const nativeRanges = B.shots.filter(s=>s.params?.direction?.editorial_stage || s.params?.handoff?.source==="recorded_frame")
      .map(s=>[s.start,s.start+s.dur]);
    window.__seek = f => {
      const sec=Math.max(0, f) / FPS;
      tl.seek(sec, false);
      // Do not composite a dark-reference vignette over genuine app pixels.
      fx.style.opacity=nativeRanges.some(([a,b])=>sec>=a-1e-6 && sec<b-1e-6) ? "0" : "1";
      after.forEach(fn => fn());
      drawGrain(f);
      return true;
    };
    const clipLoads = [];
    const clipCache = (window.__clipCache = []);
    B.shots.forEach(s => {
      const cl = s.params && s.params.clip;
      if (s.template !== "ui_clip" && cl && Array.isArray(cl.frames)) {
        cl.frames.forEach(src => {
          const im = new Image();
          im.src = src;
          clipCache.push(im);
          clipLoads.push(im.decode().catch(() => {}));
        });
      }
    });
    const imgs = [...document.images].map(im => im.decode().catch(() => window.__messages.push({code: "image_failed", text: im.src})));
    Promise.all([document.fonts.ready, ...imgs, ...clipLoads]).then(() => {
      loaded.forEach(fn => fn());
      window.__seek(0);
      window.__ready = true;
    });
  };
})();
