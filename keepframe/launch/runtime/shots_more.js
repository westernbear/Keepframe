// shots_more.js — extra launch templates, registered before KF.build() (see runtime.js).
// Each template is (root, p, c) => gsap timeline, animated only with GSAP tweens on the returned
// sub-timeline so it stays deterministic under __seek(); text that changes over time is driven by a
// tweened state object plus a KF.after callback. Sound cues go through c.ev(localTime, kind, gain, pan).
(function () {
  const KF = window.KF;
  if (!KF) return;
  const {el, esc, U, W, H, FPS, PORTRAIT, after, clamp, showAtZero} = KF;

  const css = `
.m-flash-bg{position:absolute;inset:0;background:var(--bg)}
.m-flash-row{display:flex;align-items:center;gap:calc(44px*var(--U));width:min(calc(1420px*var(--U)),86%)}
.m-flash-label{flex:0 0 auto;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:calc(25px*var(--U));
  letter-spacing:.18em;text-transform:uppercase;color:var(--primary);font-weight:600;border:1px solid var(--line);
  border-radius:999px;padding:calc(12px*var(--U)) calc(22px*var(--U));white-space:nowrap;background:var(--surface)}
.m-flash-div{width:1px;align-self:stretch;background:var(--line)}
.m-flash-right{flex:1 1 auto;min-width:0;display:flex;flex-direction:column}
.m-flash-items{position:relative;height:1.25em;font-family:var(--fh);font-weight:var(--hw);letter-spacing:-.03em;color:var(--fg);line-height:1.15;text-align:left}
.m-flash-item{position:absolute;left:0;top:0;white-space:nowrap;opacity:0;visibility:hidden}
.m-flash-segs{display:flex;gap:calc(8px*var(--U));margin-top:calc(24px*var(--U))}
.m-seg{width:calc(46px*var(--U));height:calc(4px*var(--U));background:var(--line);border-radius:99px;overflow:hidden}
.m-seg-fill{display:block;width:100%;height:100%;background:var(--primary);transform:scaleX(0);transform-origin:0 50%}
.m-flash-row.is-portrait{flex-direction:column;align-items:flex-start;width:82%;gap:calc(28px*var(--U))}
.m-flash-row.is-portrait .m-flash-div{width:100%;height:1px;align-self:auto}
.m-blur-title{font-family:var(--fh);font-weight:var(--hw);color:var(--fg);line-height:1.02;text-align:center;max-width:92%;will-change:filter,opacity}
.m-blur-sub{font-size:calc(46px*var(--U));color:var(--muted);font-family:var(--fb);text-align:center;min-height:1.5em;line-height:1.3}
.m-blur-sub.is-portrait{font-size:calc(38px*var(--U))}
.m-caret{display:inline-block;width:.075em;height:.82em;margin-left:.07em;background:var(--primary);border-radius:2px;vertical-align:-.1em;opacity:0}
.m-dof-row{position:absolute;left:0;top:50%;display:flex;width:max-content;will-change:transform}
.m-dof-card{position:relative;flex:0 0 auto;box-sizing:border-box;border-radius:var(--radius);background:var(--surface);
  border:1px solid var(--line);box-shadow:0 calc(34px*var(--U)) calc(80px*var(--U)) rgba(0,0,0,.28);
  padding:calc(42px*var(--U));will-change:transform,filter}
.m-dof-idx{position:absolute;top:calc(26px*var(--U));right:calc(30px*var(--U));font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  font-size:calc(20px*var(--U));letter-spacing:.12em;color:var(--muted)}
.m-dof-icon{width:calc(88px*var(--U));height:calc(88px*var(--U));border-radius:calc(22px*var(--U));display:flex;align-items:center;justify-content:center;
  background:var(--primary);color:var(--fg);margin-bottom:calc(34px*var(--U))}
.m-dof-icon svg{width:55%;height:55%}
.m-dof-title{font-family:var(--fh);font-weight:var(--hw);font-size:calc(50px*var(--U));letter-spacing:-.02em;color:var(--fg);line-height:1.12}
.m-dof-body{margin-top:calc(16px*var(--U));font-size:calc(26px*var(--U));line-height:1.5;color:var(--muted)}
.m-dof-skel{margin-top:calc(30px*var(--U));display:flex;flex-direction:column;gap:calc(12px*var(--U))}
.m-dof-bar{height:calc(10px*var(--U));border-radius:99px;background:var(--line);overflow:hidden}
.m-dof-fill{height:100%;width:100%;background:linear-gradient(90deg,var(--primary),var(--accent));transform-origin:0 50%}
.m-grid-wrap{width:min(calc(1280px*var(--U)),86vw);display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:calc(22px*var(--U))}
#stage.portrait .m-grid-wrap{grid-template-columns:1fr;width:86vw}
.m-gcard{position:relative;display:flex;align-items:center;gap:calc(18px*var(--U));padding:calc(24px*var(--U)) calc(26px*var(--U));
  border-radius:calc(18px*var(--U));background:var(--surface);border:1.5px solid var(--line);
  box-shadow:0 calc(24px*var(--U)) calc(56px*var(--U)) rgba(0,0,0,.3);will-change:transform,opacity}
.m-gcard.is-pick{border-color:var(--primary);background:color-mix(in srgb,var(--primary) 12%,var(--surface));
  box-shadow:0 0 calc(36px*var(--U)) color-mix(in srgb,var(--primary) 32%,transparent),0 calc(26px*var(--U)) calc(60px*var(--U)) rgba(0,0,0,.38)}
.m-gico{width:calc(56px*var(--U));height:calc(56px*var(--U));border-radius:calc(15px*var(--U));background:var(--primary);color:#fff;
  display:flex;align-items:center;justify-content:center;flex:none}
.m-gico svg{width:56%;height:56%}
.m-gtxt{display:flex;flex-direction:column;gap:calc(6px*var(--U));min-width:0;text-align:left}
.m-gtitle{font-family:var(--fh);font-weight:700;font-size:calc(28px*var(--U));color:var(--fg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.m-gbody{font-size:calc(23px*var(--U));color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.m-dof-ring{position:absolute;inset:calc(-10px*var(--U));border:calc(3px*var(--U)) solid var(--primary);
  border-radius:calc(var(--radius) + 12px*var(--U));box-shadow:0 0 calc(30px*var(--U)) var(--primary);opacity:0;pointer-events:none}
.m-type-wrap{position:relative;text-align:left;font-family:var(--fh);font-weight:var(--hw);letter-spacing:-.03em;line-height:1.12;color:var(--fg);white-space:nowrap}
.m-type-char{color:inherit}
.m-type-char.hl{color:var(--primary)}
`;
  const styleEl = document.createElement("style");
  styleEl.textContent = css;
  document.head.appendChild(styleEl);

  // GSAP does not render sets scheduled at exactly t=0 when the playhead starts there, so a shot that
  // opens the board must show its section with a plain inline style or frame 0 renders blank.

  // caret blink driven by tl.set toggles (never CSS animation, so seeking stays deterministic)
  function blink(sub, node, t0, t1) {
    const period = 0.53;
    sub.set(node, {opacity: 1}, t0);
    let on = true, t = t0;
    while (t + period < t1) { t += period; on = !on; sub.set(node, {opacity: on ? 1 : 0}, t); }
  }

  KF.SHOTS.flash = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const items = (p.items || []).map(String).filter(Boolean);
    const list = items.length ? items : [""];
    const n = list.length, step = c.dur / n;
    el("div", "m-flash-bg", root);
    const cam = el("div", "cam center", root);
    const row = el("div", "m-flash-row" + (PORTRAIT ? " is-portrait" : ""), cam);
    el("div", "m-flash-label", row, esc(KF.cased(p.label || "NEW")));
    el("div", "m-flash-div", row);
    const right = el("div", "m-flash-right", row);
    const wrap = el("div", "m-flash-items", right);
    const cjk = s => (String(s).match(/[\uac00-\ud7af\u3000-\u9fff]/g) || []).length;
    const maxLen = Math.max(...list.map(s => (s.length - cjk(s)) + cjk(s) * 1.7), 1);
    const fsU = PORTRAIT
      ? (maxLen <= 12 ? 86 : maxLen <= 18 ? 70 : maxLen <= 26 ? 58 : 46)
      : (maxLen <= 12 ? 108 : maxLen <= 18 ? 92 : maxLen <= 26 ? 76 : 62);
    wrap.style.fontSize = KF.px(fsU);
    const segs = el("div", "m-flash-segs", right);
    const fills = list.map(() => {
      const seg = el("span", "m-seg", segs);
      return el("span", "m-seg-fill", seg);
    });
    list.forEach((txt, i) => {
      const span = el("span", "m-flash-item", wrap, esc(KF.cased(txt)));
      if (!i) { span.style.opacity = "1"; span.style.visibility = "visible"; fills[0].style.transform = "scaleX(1)"; }
      const t = i * step;
      const off = (i % 2 ? -1 : 1) * 12 * U;
      sub.set(span, {autoAlpha: 1, x: off}, t);                       // hard switch, no tween
      sub.set(span, {x: 0}, t + 1 / FPS);                            // glitch lasts exactly one frame
      if (i < n - 1) sub.set(span, {autoAlpha: 0, x: 0}, t + step);
      sub.set(fills[i], {scaleX: 1}, t);
      c.ev(t, "tick", i ? -9 : -12, 0);
    });
    KF.drift(sub, cam, c.dur, 0.025);   // gentle camera glide staying inside the 4% safe area on portrait canvases
    return sub;
  };

  KF.SHOTS.blur_title = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    const text = String(p.text || "");
    const main = el("div", "m-blur-title", cam, esc(KF.cased(text)));
    const base = text.length <= 6 ? 196 : text.length <= 10 ? 168 : text.length <= 16 ? 124 : 86;
    main.style.fontSize = KF.px(PORTRAIT ? base * 0.78 : base);
    sub.fromTo(main,
      {filter: `blur(${(26 * U).toFixed(1)}px)`, opacity: 0, letterSpacing: "0.10em", scale: 1.05},
      {filter: "blur(0px)", opacity: 1, letterSpacing: "-0.035em", scale: 1, duration: 0.9, ease: "kfOut"}, 0.05);
    c.ev(0.22, "shimmer", -12);
    const subText = String(p.sub || "");
    const wrap = el("div", "m-blur-sub" + (PORTRAIT ? " is-portrait" : ""), cam);
    const subNode = el("span", "", wrap, "");
    const caret = el("span", "m-caret", wrap);
    const start = clamp(c.dur * 0.42, 0.3, 1.05);
    const avail = Math.max(0.2, c.dur - start - 0.35);
    const charDur = clamp(avail / Math.max(1, subText.length), 0.03, 0.085);
    const st = {n: 0};
    sub.fromTo(st, {n: 0}, {n: subText.length, duration: charDur * subText.length, ease: "none"}, start);
    after.push(() => { subNode.textContent = subText.slice(0, Math.round(st.n)); });
    blink(sub, caret, start, c.dur);
    for (let i = 0; i < subText.length; i += 3) c.ev(start + i * charDur, "type", -11, 0);
    KF.drift(sub, cam, c.dur, 0.02);
    return sub;
  };

  KF.SHOTS.cards_dof = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const items = (p.items || []).slice(0, 7);
    const list = items.length ? items : [{title: "", icon: "spark"}];
    const cam = el("div", "cam", root);
    const cardW = PORTRAIT ? W * 0.64 : Math.min(520 * U, W * 0.30);
    const cardH = PORTRAIT ? Math.min(H * 0.26, 480 * U) : 440 * U;
    const gapPx = 36 * U, stride = cardW + gapPx;
    const row = el("div", "m-dof-row bleed", cam);   // the row runs past the frame on purpose (QC skips .bleed)
    row.style.gap = gapPx + "px";
    row.style.marginTop = (-cardH / 2) + "px";
    const cards = [], rings = [];
    list.forEach((it, i) => {
      const card = el("div", "m-dof-card", row);
      Object.assign(card.style, {width: cardW + "px", height: cardH + "px"});
      rings.push(el("div", "m-dof-ring", card));
      el("div", "m-dof-icon", card, KF.icon(it.icon || "spark"));
      const title = el("div", "m-dof-title", card, esc(it.title || ""));
      if (String(it.title || "").length > 13) title.style.fontSize = KF.px(PORTRAIT ? 40 : 44);
      if (it.body) el("div", "m-dof-body", card, esc(it.body));
      const skel = el("div", "m-dof-skel", card);
      [0.88, 0.64].forEach((wFrac, bi) => {
        const bar = el("div", "m-dof-bar", skel);
        const fill = el("div", "m-dof-fill", bar);
        sub.fromTo(fill, {scaleX: 0.2}, {scaleX: wFrac, duration: 0.75, ease: "kfOut"}, 0.16 + i * 0.08 + bi * 0.10);
      });
      cards.push(card);
    });
    if (c.actorActive) {
      c.way({x: W * 0.5, y: H * 0.5, t: clamp(c.dur * 0.68, 0.55, c.dur - 0.20), action: "click", cursor: "hand",
        box: {x: (W - cardW) * 0.5, y: (H - cardH) * 0.5, w: cardW, h: cardH, r: 18 * U}});
    }
    const STEP = 0.65, MOVE = 0.42;
    const startIdx = list.length > 2 ? 1 : 0;
    const focusCount = Math.max(1, Math.min(list.length - startIdx, Math.floor(c.dur / STEP) || 1));
    const centreX = f => W / 2 - (f * stride + cardW / 2);
    const pan = f => clamp((f - (list.length - 1) / 2) / Math.max(1, list.length - 1), -0.5, 0.5);
    sub.set(row, {x: centreX(startIdx)}, 0);
    sub.fromTo(row, {opacity: 0}, {opacity: 1, duration: 0.4, ease: "power1.out"}, 0);
    let lastArrival = 0;
    for (let k = 0; k < focusCount; k++) {
      const f = startIdx + k;
      const arrival = k === 0 ? 0.12 : k * STEP + MOVE;
      lastArrival = arrival;
      if (k > 0) {
        const moveStart = k * STEP;
        sub.to(row, {x: centreX(f), duration: MOVE, ease: "kfInOut", immediateRender: false}, moveStart);
        sub.to(cards[f - 1], {scale: 1, duration: 0.3, ease: "power2.out", immediateRender: false}, moveStart);
        c.ev(moveStart + 0.05, "tick", -12, pan(f));
      }
      sub.to(cards[f], {scale: 1.08, duration: 0.38, ease: "back.out(1.7)", immediateRender: false}, arrival);
      sub.fromTo(rings[f], {opacity: 0, scale: 1.16}, {opacity: 1, scale: 1, duration: 0.38, ease: "back.out(1.8)"}, arrival);
      if (k > 0) sub.to(rings[f - 1], {opacity: 0, scale: 1.1, duration: 0.2, ease: "power2.in", immediateRender: false}, arrival);
      c.ev(arrival, "pop", -8, pan(f));
    }
    const tailStart = lastArrival + 0.38;
    const remaining = c.dur - tailStart;
    if (remaining > 0.25) {
      sub.to(row, {x: "-=" + Math.min(320 * U, remaining * 90 * U).toFixed(1)}, {duration: remaining, ease: "none", immediateRender: false}, tailStart);
    }
    // depth of field: blur + dim grows with distance from frame centre, recomputed on every seek
    after.push(() => {
      const rx = gsap.getProperty(row, "x") || 0;
      cards.forEach((card, i) => {
        const d = Math.abs(rx + i * stride + cardW / 2 - W / 2);
        const blur = clamp((d - 170 * U) * 0.02, 0, Math.max(6, 15 * U));
        const bright = 1 - clamp(d / (W * 2.2), 0, 0.32);
        card.style.filter = blur > 0.3
          ? `blur(${blur.toFixed(1)}px) brightness(${bright.toFixed(2)})`
          : (bright < 0.99 ? `brightness(${bright.toFixed(2)})` : "");
      });
    });
    return sub;
  };

  KF.SHOTS.typewriter_hero = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const cam = el("div", "cam center", root);
    const text = String(p.text || "");
    const cjkCount = (text.match(/[\uac00-\ud7af\u3000-\u9fff]/g) || []).length;
    const visualLen = Math.max(1, (text.length - cjkCount) + cjkCount * 1.85);
    const len = Math.max(1, text.length);
    const wrap = el("div", "m-type-wrap", cam);
    const maxFs = (PORTRAIT ? 104 : 148) * U;
    const fs = Math.min(maxFs, (W * 0.8) / (visualLen * 0.50));   // room for the camera glide inside the 4% safe area
    wrap.style.fontSize = fs.toFixed(1) + "px";
    wrap.style.width = Math.min(W * 0.84, fs * visualLen * 0.52).toFixed(1) + "px";
    const hlText = String(p.highlight || "").toLowerCase();
    const hlStart = hlText ? text.toLowerCase().indexOf(hlText) : -1;
    const hlWords = hlText.split(/\s+/).filter(Boolean);
    const wordRanges = [...text.matchAll(/\S+/g)]
      .filter(m => hlWords.includes(m[0].toLowerCase().replace(/[^\p{L}\p{N}]/gu, "")))
      .map(m => [m.index, m.index + m[0].length]);
    const spans = [...text].map((ch, i) => {
      let hl = i >= hlStart && hlStart >= 0 && i < hlStart + hlText.length;
      if (!hl) hl = wordRanges.some(([a, b]) => i >= a && i < b);
      return el("span", "m-type-char" + (hl ? " hl" : ""), wrap, ch === " " ? "\u00A0" : esc(ch));
    });
    const caret = el("span", "m-caret", wrap);
    const start = 0.35;
    const avail = Math.max(0.3, c.dur - start - 0.7);
    const charDur = clamp(avail / len, 0.015, 0.085);
    const st = {n: 0};
    sub.fromTo(st, {n: 0}, {n: text.length, duration: charDur * text.length, ease: "none"}, start);
    after.push(() => {
      const n = Math.round(st.n);
      spans.forEach((s, i) => { s.style.display = i < n ? "" : "none"; });
    });
    blink(sub, caret, 0, c.dur);
    for (let i = 2; i < text.length; i += 3) c.ev(start + i * charDur, "type", -10, 0);
    KF.drift(sub, cam, c.dur, 0.05, 0.25);   // camera glide: studio films move the whole frame (prometrics)
    return sub;
  };

  KF.SHOTS.grid_reveal = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(0.9, c.dur || 2.0);
    const cam = el("div", "cam center", root);
    let head = null;
    if (p.title) {
      head = KF.words(cam, p.title, "h2 above");
    }
    const wrap = el("div", "m-grid-wrap", cam);
    const items = (Array.isArray(p.items) && p.items.length ? p.items : [{title: p.title || "", icon: "spark"}]).slice(0, PORTRAIT ? 3 : 4);
    const cards = items.map(it => {
      const card = el("div", "m-gcard", wrap);
      el("div", "m-gico", card, KF.icon(it.icon || "spark"));
      const tbox = el("div", "m-gtxt", card);
      el("div", "m-gtitle", tbox, esc(it.title || ""));
      if (it.body) el("div", "m-gbody", tbox, esc(it.body));
      return card;
    });
    const pickCard = cards[0];
    const tPick = clamp(dur * 0.62, 0.45, dur - 0.18);
    c.shell(wrap);
    if (pickCard && c.actorActive) {
      c.way({node: pickCard, t: tPick, action: "click", cursor: "hand"});
    }
    if (head) KF.revealWords(sub, head, 0.02, {dur: 0.48});
    cards.forEach((card, i) => {
      const t = 0.08 + i * 0.08;
      sub.fromTo(card, {opacity: 0, y: 28 * U, scale: 0.94}, {opacity: 1, y: 0, scale: 1, duration: 0.44, ease: "kfOut"}, t);
      c.ev(t + 0.04, "pop", -10, (i % 2 ? 0.25 : -0.25));
    });
    const st = {on: 0};
    sub.fromTo(st, {on: 0}, {on: 1, duration: 0.02, ease: "none"}, tPick);
    if (pickCard) {
      sub.to(pickCard, {scale: 1.03, duration: 0.24, ease: "back.out(1.7)", immediateRender: false}, tPick);
      after.push(() => pickCard.classList.toggle("is-pick", st.on >= 0.5));
    }
    KF.drift(sub, cam, dur, 0.02, 0.35);
    return sub;
  };

})();
