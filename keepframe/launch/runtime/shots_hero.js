// shots_hero.js — hero-moment templates (device3d, layers, spotlight, orbit), registered before KF.build().
// Same contract as shots_more.js: (root, p, c) => GSAP sub-timeline, deterministic under __seek(),
// state-driven bits via KF.after, sound cues via c.ev(localTime, kind, gain_db, pan).
(function () {
  const KF = window.KF;
  if (!KF) return;
  const {el, esc, U, W, H, FPS, PORTRAIT, after} = KF;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const shotOf = p => (p && p.shot && p.shot.path ? p.shot : {path: "", w: 16, h: 9});
  const aspectOf = s => (s.w && s.h ? s.w / s.h : 16 / 9);

  const css = `
.h-stage{position:absolute;inset:0}
.h-persp{perspective:calc(2400px*var(--U))}
/* ---- device3d ---- */
.h-device-title{font-size:calc(72px*var(--U));text-align:center}
#stage.portrait .h-device-title{font-size:calc(60px*var(--U))}
.h-lap-scene{position:relative;transform-style:preserve-3d}
.h-laptop{position:absolute;inset:0;transform-style:preserve-3d;will-change:transform,opacity}
.h-lid{position:absolute;inset:0;border-radius:calc(20px*var(--U));box-sizing:border-box;
  padding:calc(15px*var(--U));transform-origin:50% 100%;transform:rotateX(-8deg);
  background:linear-gradient(148deg,#33363d 0%,#141519 42%,#23252b 72%,#101114 100%);
  box-shadow:inset 0 0 0 1px rgba(255,255,255,.16),inset 0 calc(2px*var(--U)) calc(3px*var(--U)) rgba(255,255,255,.18),0 calc(36px*var(--U)) calc(90px*var(--U)) rgba(0,0,0,.45)}
.h-lid::after{content:"";position:absolute;left:12%;right:12%;bottom:calc(4px*var(--U));height:calc(5px*var(--U));
  border-radius:99px;background:rgba(255,255,255,.10)}
.h-cam-dot{position:absolute;left:50%;top:calc(4px*var(--U));width:calc(7px*var(--U));height:calc(7px*var(--U));
  transform:translateX(-50%);border-radius:50%;background:#454b54;box-shadow:inset 0 0 calc(2px*var(--U)) #000,0 0 0 calc(1px*var(--U)) rgba(0,0,0,.6)}
.h-screen{position:relative;width:100%;height:100%;border-radius:calc(10px*var(--U));overflow:hidden;background:#0b0b0d;
  box-shadow:inset 0 0 0 1px rgba(0,0,0,.8)}
.h-screen img{width:100%;height:100%;object-fit:cover;display:block}
.h-sweep{position:absolute;top:-25%;bottom:-25%;width:52%;left:0;pointer-events:none;mix-blend-mode:screen;
  background:linear-gradient(100deg,transparent 0%,rgba(255,255,255,.13) 34%,rgba(255,255,255,.36) 50%,rgba(255,255,255,.13) 66%,transparent 100%)}
.h-base{position:absolute;left:1.5%;right:1.5%;top:100%;transform-origin:50% 0;transform:rotateX(80deg);
  border-radius:0 0 calc(16px*var(--U)) calc(16px*var(--U));
  background:linear-gradient(180deg,rgba(255,255,255,.55) 0%,rgba(255,255,255,0) 26%),
    linear-gradient(180deg,#d4d7dd 0%,#a9adb6 48%,#9298a1 82%,#7e848e 100%);
  box-shadow:inset 0 calc(2px*var(--U)) calc(2px*var(--U)) rgba(255,255,255,.75),inset 0 calc(-3px*var(--U)) calc(5px*var(--U)) rgba(0,0,0,.28)}
.h-base::before{content:"";position:absolute;left:5%;right:5%;top:15%;height:42%;border-radius:calc(10px*var(--U));
  background:repeating-linear-gradient(90deg,rgba(20,22,26,.07) 0 calc(18px*var(--U)),rgba(20,22,26,0) calc(18px*var(--U)) calc(26px*var(--U))),
    linear-gradient(180deg,rgba(20,22,26,.06),rgba(20,22,26,.02));
  box-shadow:inset 0 0 0 1px rgba(20,22,26,.06)}
.h-base::after{content:"";position:absolute;left:38%;right:38%;bottom:9%;height:20%;border-radius:calc(8px*var(--U));
  background:linear-gradient(180deg,rgba(20,22,26,.16),rgba(20,22,26,.07));box-shadow:inset 0 0 0 1px rgba(20,22,26,.12)}
.h-lap-notch{position:absolute;left:50%;bottom:calc(-1px*var(--U));width:calc(120px*var(--U));height:calc(9px*var(--U));
  transform:translateX(-50%);border-radius:0 0 calc(10px*var(--U)) calc(10px*var(--U));background:rgba(30,32,38,.35)}
.h-lap-glow{position:absolute;left:50%;top:52%;width:76%;height:70%;transform:translate(-50%,-50%);border-radius:50%;
  background:radial-gradient(ellipse,var(--primary) 0%,transparent 68%);filter:blur(calc(70px*var(--U)));opacity:.34;pointer-events:none}
.h-lap-shadow{position:absolute;left:50%;transform:translateX(-50%);border-radius:50%;pointer-events:none;
  background:radial-gradient(ellipse at center,rgba(0,0,0,.55) 0%,rgba(0,0,0,.28) 45%,transparent 72%);filter:blur(calc(14px*var(--U)))}
/* ---- layers ---- */
.h-layers-persp{perspective:calc(3000px*var(--U))}
.h-layers-board{position:absolute;transform-style:preserve-3d;will-change:transform,opacity}
.h-layer-base{position:absolute;inset:0;border-radius:calc(20px*var(--U));overflow:hidden;background:var(--surface);
  box-shadow:0 0 0 1px var(--line),0 calc(46px*var(--U)) calc(110px*var(--U)) rgba(0,0,0,.42)}
.h-layer-base img{width:100%;height:100%;object-fit:cover;display:block;filter:brightness(1.1)}
.h-layer-crop{position:absolute;border-radius:calc(14px*var(--U));background-repeat:no-repeat;
  border:1px solid rgba(255,255,255,.75);opacity:0;will-change:transform,opacity,box-shadow}
/* ---- spotlight ---- */
.h-spot-panel{position:absolute;border-radius:calc(20px*var(--U));background:var(--surface);
  box-shadow:0 0 0 1px var(--line),0 calc(46px*var(--U)) calc(110px*var(--U)) rgba(0,0,0,.42)}
.h-spot-view{position:absolute;inset:0;border-radius:inherit;overflow:hidden}
.h-spot-view img{width:100%;height:100%;object-fit:cover;display:block}
.h-spot-hole{position:absolute;border-radius:calc(16px*var(--U));border:calc(2px*var(--U)) solid var(--brand);
  box-shadow:0 0 0 9999px rgba(7,8,11,.64),0 0 calc(38px*var(--U)) var(--brand),inset 0 0 calc(26px*var(--U)) rgba(255,255,255,.14)}
.h-spot-clone{position:absolute;border-radius:calc(16px*var(--U));background-repeat:no-repeat;
  border:calc(2px*var(--U)) solid var(--brand);opacity:0;will-change:transform,opacity}
.h-spot-svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:visible}
.h-spot-card{position:absolute;border-radius:calc(20px*var(--U));background:var(--surface);color:var(--ink);
  border:1px solid var(--line);box-shadow:0 calc(34px*var(--U)) calc(84px*var(--U)) rgba(0,0,0,.42);
  padding:calc(32px*var(--U)) calc(34px*var(--U));box-sizing:border-box;will-change:transform,opacity}
.h-spot-bar{width:calc(48px*var(--U));height:calc(6px*var(--U));border-radius:99px;background:var(--brand);margin-bottom:calc(20px*var(--U))}
.h-spot-label{font-family:var(--fh);font-weight:var(--hw);font-size:calc(40px*var(--U));letter-spacing:-.02em;line-height:1.14;color:var(--fg)}
.h-spot-body{margin-top:calc(14px*var(--U));font-size:calc(28px*var(--U));line-height:1.45;color:var(--muted)}
/* ---- orbit ---- */
.h-orbit-glow{position:absolute;left:50%;top:50%;width:62%;height:52%;transform:translate(-50%,-50%);border-radius:50%;
  background:radial-gradient(ellipse,var(--primary) 0%,transparent 66%);filter:blur(calc(80px*var(--U)));opacity:.30}
.h-orbit-ring{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);pointer-events:none}
.h-orbit-center{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);text-align:center;white-space:nowrap}
.h-orbit-pill{position:absolute;left:50%;top:50%;will-change:transform}
.h-orbit-pill-in{display:flex;align-items:center;justify-content:center;gap:calc(14px*var(--U));white-space:nowrap;
  padding:calc(18px*var(--U)) calc(28px*var(--U));border-radius:999px;background:var(--surface);color:var(--ink);
  border:1px solid var(--line);box-shadow:0 calc(18px*var(--U)) calc(44px*var(--U)) rgba(0,0,0,.30);
  font-family:var(--fh);font-weight:600;font-size:calc(30px*var(--U));letter-spacing:-.01em;will-change:transform,opacity}
.h-orbit-icon{width:calc(30px*var(--U));height:calc(30px*var(--U));color:var(--brand);flex:0 0 auto;display:flex}
.h-orbit-icon svg{width:100%;height:100%;display:block}
`;
  const styleEl = document.createElement("style");
  styleEl.textContent = css;
  document.head.appendChild(styleEl);

  // GSAP does not render sets scheduled at exactly t=0 when the playhead starts there (see shots_more.js).
  function showAtZero(root, c) { if (!c.t0) { root.style.opacity = "1"; root.style.visibility = "visible"; } }

  // ---- 1. device3d: CSS-3D laptop, dramatic angle into a 3/4 hero view, light sweep across the screen --------
  KF.SHOTS.device3d = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = c.dur || 3;
    const shot = shotOf(p);
    const cam = el("div", "cam center persp", root);
    el("div", "h-lap-glow", cam);
    let ws = null;
    if (p.title) { ws = KF.words(cam, p.title, "h-device-title", p.highlight); KF.revealWords(sub, ws, 0.12, {dur: 0.7}); }
    const aspect = aspectOf(shot);
    const bezel = 30 * U;
    const maxW = W * (PORTRAIT ? 0.9 : 0.78);   // hero product fills the frame (pro reveals run 70-85% width)
    const maxH = H * (p.title ? 0.5 : 0.66);   // title + lid + base stay inside the safe area (QC: unsafe)
    let lidW = maxW, lidH = lidW / aspect + bezel;
    if (lidH > maxH) { lidH = maxH; lidW = Math.max(280 * U, (lidH - bezel) * aspect); }
    const scene = el("div", "h-lap-scene", cam);
    Object.assign(scene.style, {width: lidW + "px", height: lidH + "px"});
    const shadow = el("div", "h-lap-shadow", scene);
    const baseDepth = lidW * 0.64, baseProj = baseDepth * 0.34;
    Object.assign(shadow.style, {width: lidW * 0.94 + "px", height: (52 * U) + "px", top: (lidH + baseProj * 0.42) + "px"});
    const laptop = el("div", "h-laptop", scene);
    const lid = el("div", "h-lid", laptop);
    el("i", "h-cam-dot", lid);
    const screen = el("div", "h-screen", lid);
    if (shot.path) { const img = el("img", "", screen); img.src = shot.path; }
    const sweep = el("div", "h-sweep", screen);
    const base = el("div", "h-base", laptop);
    base.style.height = baseDepth + "px";
    el("i", "h-lap-notch", base);
    const moveDur = clamp(dur * 0.42, 0.9, 1.5);
    sub.fromTo(laptop, {rotationY: -35, rotationX: 20, scale: 0.74, y: 64 * U, opacity: 0, transformOrigin: "50% 55%"},
      {rotationY: -17, rotationX: 11, scale: 1, y: 0, opacity: 1, duration: moveDur, ease: "kfOut"}, 0.05);
    const tail = Math.max(0, dur - moveDur - 0.1);
    if (tail > 0.3) sub.to(laptop, {rotationY: -13, rotationX: 9, duration: tail, ease: "sine.inOut", immediateRender: false}, 0.05 + moveDur);
    sub.fromTo(shadow, {opacity: 0, scale: 0.7}, {opacity: 0.85, scale: 1, duration: moveDur, ease: "kfOut"}, 0.05);
    const sweepW = lidW * 0.6;
    sub.fromTo(sweep, {x: -sweepW * 1.15, skewX: -12}, {x: lidW * 1.3, skewX: -12, duration: 1.05, ease: "power2.inOut"}, 0.72);
    c.ev(0.08, "whoosh", -4, -0.2);
    c.ev(0.74, "shimmer", -13, 0.1);
    KF.drift(sub, cam, dur, 0.018);
    if (c.exit && ws) KF.hideWords(sub, ws, dur - 0.36);
    return sub;
  };

  // ---- 2. layers: flat screenshot tilts isometric, crops lift off as slabs, then settle back ----------------
  KF.SHOTS.layers = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = c.dur || 3.4;
    const shot = shotOf(p);
    const aspect = aspectOf(shot);
    const crops = (Array.isArray(p.crops) ? p.crops : []).slice(0, 5)
      .filter(r => Array.isArray(r) && r.length === 4 && r.every(Number.isFinite))
      .map(r => [clamp(r[0], 0, 0.95), clamp(r[1], 0, 0.95), clamp(r[2], 0.03, 1), clamp(r[3], 0.03, 1)]);
    const stage = el("div", "cam h-stage h-persp h-layers-persp", root);
    let pw = W * (PORTRAIT ? 0.82 : 0.66);
    let ph = pw / aspect;
    const maxPh = H * 0.62;
    if (ph > maxPh) { ph = maxPh; pw = ph * aspect; }
    const board = el("div", "h-layers-board", stage);
    Object.assign(board.style, {width: pw + "px", height: ph + "px", left: ((W - pw) / 2) + "px", top: ((H - ph) / 2) + "px"});
    const base = el("div", "h-layer-base", board);
    if (shot.path) { const img = el("img", "", base); img.src = shot.path; }
    const layers = crops.map((r, i) => {
      const [x, y, cw, ch] = r;
      const d = el("div", "h-layer-crop", board);
      Object.assign(d.style, {
        left: (x * pw) + "px", top: (y * ph) + "px", width: (cw * pw) + "px", height: (ch * ph) + "px",
        backgroundImage: shot.path ? `url("${shot.path}")` : "none",
        backgroundSize: `${pw}px ${ph}px`, backgroundPosition: `${-x * pw}px ${-y * ph}px`,
        boxShadow: `0 ${(10 * U).toFixed(1)}px ${(26 * U).toFixed(1)}px rgba(0,0,0,.32), inset 0 0 0 1px rgba(255,255,255,.20)`,
      });
      return d;
    });
    const tTilt = clamp(dur * 0.16, 0.35, 0.65);
    const tiltDur = 0.85;
    const liftDur = dur < 3 ? 0.55 : 0.75;
    const liftStart0 = tTilt + tiltDur + 0.08;
    const settleStart = Math.max(liftStart0 + layers.length * 0.16 + liftDur * 0.5, dur - 1.1);
    sub.fromTo(board, {opacity: 0, scale: 0.96}, {opacity: 1, scale: 1, duration: 0.5, ease: "power2.out"}, 0);
    sub.to(board, {rotationX: 55, rotationZ: -35, scale: 1.06, duration: tiltDur, ease: "kfInOut", immediateRender: false}, tTilt);
    c.ev(tTilt + 0.06, "whoosh", -5, -0.15);
    layers.forEach((d, i) => {
      const t = liftStart0 + i * 0.16;
      const lift = (150 + i * 48) * U;
      sub.fromTo(d, {z: 0, y: 0, opacity: 0, scale: 1}, {z: lift, y: -(26 + i * 9) * U, opacity: 1, scale: 1.04, duration: liftDur, ease: "back.out(1.35)"}, t);
      sub.to(d, {boxShadow: `0 ${(36 * U).toFixed(1)}px ${(68 * U).toFixed(1)}px rgba(0,0,0,.48), inset 0 0 0 1px rgba(255,255,255,.34)`,
        duration: liftDur, ease: "power2.out", immediateRender: false}, t);
      sub.to(d, {z: 0, y: 0, scale: 1, duration: 0.7, ease: "power2.inOut", immediateRender: false}, settleStart + (layers.length - 1 - i) * 0.07);
      sub.to(d, {opacity: 0, duration: 0.3, ease: "power1.out", immediateRender: false}, settleStart + 0.5);
      c.ev(t + 0.05, "pop", -9, (i / Math.max(1, layers.length - 1) - 0.5) * 0.7);
    });
    sub.to(board, {rotationX: 0, rotationZ: 0, scale: 1, duration: 0.95, ease: "kfInOut", immediateRender: false}, settleStart);
    KF.drift(sub, stage, dur, 0.012);
    return sub;
  };

  // ---- 3. spotlight: UI dims except the focus box, which lifts toward camera; callout card + connector -------
  KF.SHOTS.spotlight = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = c.dur || 3.2;
    const shot = shotOf(p);
    const aspect = aspectOf(shot);
    const fdef = [0.3, 0.25, 0.4, 0.3];
    const fr = Array.isArray(p.focus) && p.focus.length === 4 && p.focus.every(Number.isFinite) ? p.focus : fdef;
    const fx = clamp(fr[0], 0, 0.92), fy = clamp(fr[1], 0, 0.92);
    const fw = clamp(fr[2], 0.06, 1 - fx), fh = clamp(fr[3], 0.06, 1 - fy);
    const stage = el("div", "cam h-stage", root);
    const cardW = PORTRAIT ? W * 0.84 : Math.min(420 * U, W * 0.24);
    const gap = 40 * U;
    let pw, ph, panelX, panelY, cardX, cardY, side;
    if (PORTRAIT) {
      side = "below";
      pw = W * 0.86; ph = pw / aspect;
      const maxPh = H * 0.44;
      if (ph > maxPh) { ph = maxPh; pw = ph * aspect; }
      const estCardH = 250 * U;
      panelX = (W - pw) / 2;
      panelY = Math.max(72 * U, (H - ph - estCardH - 64 * U) / 2);
      cardX = (W - cardW) / 2; cardY = panelY + ph + 64 * U;
    } else {
      pw = W * 0.58; ph = pw / aspect;
      const maxPh = H * 0.78;
      if (ph > maxPh) { ph = maxPh; pw = ph * aspect; }
      const totalW = pw + gap + cardW;
      const groupX = Math.max(W * 0.06, (W - totalW) / 2);
      side = (fx + fw / 2) > 0.58 ? "left" : "right";
      if (side === "right") { panelX = groupX; cardX = panelX + pw + gap; }
      else { cardX = groupX; panelX = cardX + cardW + gap; }
      panelY = (H - ph) / 2;
      cardY = panelY + fy * ph + fh * ph / 2 - 120 * U;
    }
    const panel = el("div", "h-spot-panel", stage);
    Object.assign(panel.style, {width: pw + "px", height: ph + "px", left: panelX + "px", top: panelY + "px"});
    const view = el("div", "h-spot-view", panel);
    if (shot.path) { const img = el("img", "", view); img.src = shot.path; }
    const hole = el("div", "h-spot-hole", panel);
    const clone = el("div", "h-spot-clone", panel);
    [hole, clone].forEach(d => Object.assign(d.style, {
      left: (fx * pw) + "px", top: (fy * ph) + "px", width: (fw * pw) + "px", height: (fh * ph) + "px",
    }));
    Object.assign(clone.style, {
      backgroundImage: shot.path ? `url("${shot.path}")` : "none",
      backgroundSize: `${pw}px ${ph}px`, backgroundPosition: `${-fx * pw}px ${-fy * ph}px`,
      boxShadow: `0 0 ${(46 * U).toFixed(1)}px var(--brand), 0 ${(26 * U).toFixed(1)}px ${(54 * U).toFixed(1)}px rgba(0,0,0,.45)`,
    });
    // callout card (measured after insert so the connector endpoint lands on its real edge)
    const card = el("div", "h-spot-card", stage);
    Object.assign(card.style, {width: cardW + "px", left: cardX + "px", top: cardY + "px"});
    el("div", "h-spot-bar", card);
    el("div", "h-spot-label", card, esc(p.label || ""));
    if (p.body) el("div", "h-spot-body", card, esc(p.body));
    const cardH = card.offsetHeight || 240 * U;
    if (!PORTRAIT) {
      cardY = clamp(panelY + fy * ph + fh * ph / 2 - cardH / 2, 64 * U, H - cardH - 64 * U);
      card.style.top = cardY + "px";
    }
    // connector line: focus edge -> card edge, drawn with stroke-dashoffset
    const fcx = panelX + (fx + fw / 2) * pw, fcy = panelY + (fy + fh / 2) * ph;
    let x1, y1, x2, y2;
    if (PORTRAIT) { x1 = fcx; y1 = panelY + (fy + fh) * ph; x2 = fcx; y2 = cardY; }
    else if (side === "right") { x1 = panelX + (fx + fw) * pw; y1 = fcy; x2 = cardX; y2 = cardY + cardH / 2; }
    else { x1 = panelX + fx * pw; y1 = fcy; x2 = cardX + cardW; y2 = cardY + cardH / 2; }
    const svg = el("div", "h-spot-svg", stage,
      `<svg width="100%" height="100%" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">` +
      `<path d="M ${x1} ${y1} L ${x2} ${y2}" fill="none" stroke="var(--brand)" stroke-width="${Math.max(2, 2.5 * U)}" stroke-linecap="round"/>` +
      `<circle cx="${x1}" cy="${y1}" r="${Math.max(4, 6 * U)}" fill="var(--brand)"/></svg>`);
    const path = svg.querySelector("path"), dot = svg.querySelector("circle");
    const len = path.getTotalLength ? path.getTotalLength() : Math.hypot(x2 - x1, y2 - y1);
    path.style.strokeDasharray = len;
    path.style.strokeDashoffset = len;
    const tHole = clamp(dur * 0.22, 0.4, 0.85);
    const tClone = tHole + 0.3;
    const tCard = tClone + 0.28;
    sub.fromTo(panel, {y: 44 * U, opacity: 0, scale: 0.97}, {y: 0, opacity: 1, scale: 1, duration: 0.65, ease: "kfOut"}, 0);
    sub.fromTo(hole, {opacity: 0, scale: 0.985, transformOrigin: "50% 50%"}, {opacity: 1, scale: 1, duration: 0.55, ease: "kfOut"}, tHole);
    c.ev(tHole + 0.12, "blip", -9, 0.15);
    sub.fromTo(clone, {opacity: 0, scale: 1, transformOrigin: "50% 50%"}, {opacity: 1, scale: 1.15, duration: 0.7, ease: "back.out(1.25)"}, tClone);
    c.ev(tClone + 0.05, "blip", -7, 0.2);
    const cardFrom = PORTRAIT ? {y: 44 * U, opacity: 0} : {x: (side === "right" ? 32 : -32) * U, opacity: 0};
    const cardTo = PORTRAIT ? {y: 0, opacity: 1} : {x: 0, opacity: 1};
    sub.fromTo(card, cardFrom, Object.assign({}, cardTo, {duration: 0.65, ease: "kfOut"}), tCard);
    sub.fromTo(path, {strokeDashoffset: len}, {strokeDashoffset: 0, duration: 0.5, ease: "power2.out"}, tCard + 0.08);
    sub.fromTo(dot, {opacity: 0}, {opacity: 1, duration: 0.25, ease: "power1.out"}, tCard + 0.45);
    c.ev(tCard + 0.05, "swoosh", -7, side === "right" ? 0.3 : -0.3);
    KF.drift(sub, stage, dur, 0.008);
    return sub;
  };

  // ---- 4. orbit: product name centre-stage, feature pills circling on an ellipse with depth -----------------
  KF.SHOTS.orbit = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = c.dur || 3.4;
    const rawItems = (Array.isArray(p.items) ? p.items : []).slice(0, 8);
    const items = rawItems.length ? rawItems : [{title: "", icon: "spark"}];
    const n = items.length;
    const stage = el("div", "cam h-stage", root);
    const rx = W * (PORTRAIT ? 0.30 : 0.335);
    const ry = PORTRAIT ? H * 0.255 : rx * 0.40;
    el("div", "h-orbit-glow", stage);
    const ring = el("div", "h-orbit-ring", stage);
    Object.assign(ring.style, {width: (rx * 2) + "px", height: (ry * 2) + "px"});
    ring.innerHTML = `<svg width="100%" height="100%" viewBox="0 0 ${rx * 2} ${ry * 2}">` +
      `<ellipse cx="${rx}" cy="${ry}" rx="${rx}" ry="${ry}" fill="none" stroke="var(--line)" stroke-width="${Math.max(1, 1.5 * U)}" stroke-dasharray="${(10 * U).toFixed(1)} ${(12 * U).toFixed(1)}"/></svg>`;
    const centre = el("div", "h-orbit-center", stage);
    const centerName = String(p.center || "");
    const clen = Math.max(1, centerName.length);
    const cfs = (clen <= 6 ? 116 : clen <= 10 ? 94 : clen <= 16 ? 74 : 58) * U * (PORTRAIT ? 0.8 : 1);
    const ws = KF.words(centre, centerName, "", p.highlight);
    ws.box.querySelectorAll(".wi").forEach(w => { w.style.fontSize = cfs.toFixed(1) + "px"; });
    ws.box.style.fontSize = cfs.toFixed(1) + "px";
    KF.revealWords(sub, ws, 0.08, {dur: 0.65});
    const pills = items.map((it, i) => {
      const title = String(it.title || it.name || "");
      const outer = el("div", "h-orbit-pill", stage);
      const depthEl = el("div", "", outer);
      const inn = el("div", "h-orbit-pill-in", depthEl);
      el("span", "h-orbit-icon", inn, KF.icon(it.icon || "spark"));
      el("span", "", inn, esc(title));
      if (title.length > 16) inn.style.fontSize = KF.px(28);
      else if (title.length > 12) inn.style.fontSize = KF.px(29);
      const t = 0.3 + i * 0.09;
      sub.fromTo(inn, {scale: 0.55, opacity: 0}, {scale: 1, opacity: 1, duration: 0.55, ease: "back.out(1.6)"}, t);
      return {outer, depthEl, base: -Math.PI / 2 + (i * 2 * Math.PI) / n};
    });
    const startA = 0;
    const total = Math.PI * 0.9 * clamp(dur / 3.5, 0.45, 1.25);
    const st = {a: startA};
    sub.fromTo(st, {a: startA}, {a: startA + total, duration: dur, ease: "none"}, 0);
    after.push(() => {
      pills.forEach(pl => {
        const ang = st.a + pl.base;
        const px = rx * Math.cos(ang), py = ry * Math.sin(ang);
        const depth = (Math.sin(ang) + 1) / 2;            // 1 at the front (bottom of the ellipse)
        const scale = 0.86 + 0.22 * depth;
        pl.outer.style.transform = `translate(-50%,-50%) translate(${px.toFixed(1)}px,${py.toFixed(1)}px) scale(${scale.toFixed(3)})`;
        pl.outer.style.zIndex = String(10 + Math.round(depth * 20));
        const blur = (1 - depth) * 3.0 * U;
        pl.depthEl.style.filter = blur > 0.4 ? `blur(${blur.toFixed(1)}px)` : "";
        pl.depthEl.style.opacity = (0.66 + 0.34 * depth).toFixed(3);
      });
    });
    c.ev(0.35, "shimmer", -12);
    KF.drift(sub, stage, dur, 0.016);
    return sub;
  };

  // ---- 5. ui_clip: live user-uploaded video clip played deterministically in a 3D-tilting browser frame ---
  KF.SHOTS.ui_clip = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(0.8, c.dur || 3);
    const cam = el("div", "cam center persp", root);
    el("div", "glow", cam);
    if (p.headline) {
      const head = KF.words(cam, p.headline, "h2 above", p.highlight);
      KF.revealWords(sub, head, 0.04, {dur: 0.55});
    }
    const clip = p.clip || {};
    const frames = Array.isArray(clip.frames) && clip.frames.length ? clip.frames : [clip.poster || ""];
    const cw = clip.w || 1280, ch = clip.h || 720;
    const ratio = Math.min(ch / Math.max(1, cw), 0.62);
    const w = Math.min(W * (PORTRAIT ? 0.90 : 0.70), (H * (p.headline ? 0.64 : 0.78)) / ratio);
    const b = KF.browser(cam, {path: frames[0], w: cw, h: ch}, w);
    b.img.style.height = "100%";
    b.img.style.objectFit = "cover";
    sub.fromTo(b.win, {rotationX: 28, y: H * 0.32, scale: 0.88, opacity: 0},
      {rotationX: 6, y: 0, scale: 1, opacity: 1, duration: Math.min(1.0, dur * 0.45), ease: "kfOut"}, 0.04);
    if (dur > 1.1) {
      sub.to(b.win, {rotationX: 0, duration: dur - 1.0, ease: "power1.inOut", immediateRender: false}, 1.0);
    }
    const st = {idx: 0};
    sub.fromTo(st, {idx: 0}, {idx: Math.max(0, frames.length - 1), duration: dur, ease: "none"}, 0);
    let lastShown = frames[0];
    after.push(() => {
      const k = clamp(Math.round(st.idx), 0, frames.length - 1);
      const src = frames[k];
      if (src && src !== lastShown) {
        lastShown = src;
        b.img.src = src;
      }
    });
    if (p.label) {
      const chip = el("div", "chip", b.view, `<span class="chipdot"></span>${esc(p.label)}`);
      Object.assign(chip.style, {right: (22 * U) + "px", bottom: (22 * U) + "px", left: "auto"});
      sub.fromTo(chip, {scale: 0.6, opacity: 0}, {scale: 1, opacity: 1, duration: 0.45, ease: "back.out(1.8)"}, Math.min(dur * 0.35, 0.55));
      c.ev(Math.min(dur * 0.35, 0.55), "pop", -7, 0.25);
    }
    c.ev(0.06, "whoosh", -5, 0);
    KF.drift(sub, cam, dur, 0.035);
    return sub;
  };
})();
