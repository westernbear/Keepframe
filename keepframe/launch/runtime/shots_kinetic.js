// shots_kinetic.js — kinetic_sentence (word-by-word sentences, huge cropped mode) and macro_ui
// (extreme close-up of one control, giant cursor clicks/types). Registered before KF.build().
// Contract: (root, p, c) => GSAP sub-timeline, deterministic under __seek(); state-driven text/icon
// state via KF.after; sound cues via c.ev(localTime, kind, gain, pan).
//   kinetic_sentence: {lines:["Every day, ideas are born","But most never become anything real"],
//     emphasis:["born","real"] (one word per line, optional), style:"serif"|"color"|"script"|"weight"
//     (default serif), size:"big"|"huge", icon (accent, default "spark"), accent:"icon"|"cursor"|"none"}
//   macro_ui: {ui (optional ui.json object), target:"input"|"button" (default input),
//     text (typed or shown), placeholder, icon (KF.icon name, default "spark")}
(function () {
  const KF = window.KF;
  if (!KF) return;
  const {el, esc, U, W, H, PORTRAIT, after} = KF;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const COLORS = /^#[0-9a-f]{3,8}$|^rgba?\([\d\s.,%]+\)$|^var\(--[\w-]+\)$|^linear-gradient\(/i;
  const col = (v, d) => (typeof v === "string" && COLORS.test(v.trim()) ? v.trim() : d);
  const num = (v, d) => (Number.isFinite(+v) ? +v : d);
  const strip = s => String(s).toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  // ponytail: the bundled Fraunces/Cormorant files are the upright faces; Chromium synthesises the
  // oblique for italic emphasis. Upgrade path: ship real italic faces and declare them here.
  // Fraunces and Cormorant are embedded by compose.py (always-on families), so no file paths live here

  const css = `
.k-stage{position:absolute;inset:0}
.k-line{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;will-change:filter,opacity,transform}
.k-sentence{font-family:var(--fh);font-weight:var(--hw);color:var(--fg);line-height:1.14;letter-spacing:-.025em;max-width:88%;will-change:filter,opacity}
.k-word{display:inline-block;will-change:transform,opacity,filter}
.k-inner{display:inline-block}
.k-em-serif{font-family:'Fraunces','Cormorant','Noto Serif KR',Georgia,serif;font-style:italic;font-weight:500;font-size:1.16em;letter-spacing:-.01em;padding-right:.04em}
.k-em-script{font-family:'Fraunces','Cormorant','Noto Serif KR',Georgia,serif;font-style:italic;font-weight:560;font-size:1.22em;color:var(--primary);transform:rotate(-3deg);padding-right:.05em}
.k-em-color{background:linear-gradient(92deg,var(--primary) 0%,var(--accent) 100%);-webkit-background-clip:text;background-clip:text;color:transparent;font-size:1.07em}
.k-em-weight{font-weight:850;font-size:1.09em;letter-spacing:-.04em}
.k-accent{display:inline-flex;align-items:center;justify-content:center;vertical-align:baseline;margin-left:.28em;width:1.15em;height:1.15em;border-radius:50%;
  background:linear-gradient(135deg,var(--primary),var(--accent));color:#fff;box-shadow:0 calc(10px*var(--U)) calc(26px*var(--U)) rgba(0,0,0,.35);will-change:transform,opacity}
.k-accent svg{width:58%;height:58%;display:block}
.k-accent-cursor{display:inline-block;vertical-align:baseline;margin-left:.22em;width:1.5em;height:1.5em;filter:drop-shadow(0 calc(8px*var(--U)) calc(16px*var(--U)) rgba(0,0,0,.4));will-change:transform,opacity}
.k-accent-cursor svg{width:100%;height:100%;display:block}
.k-huge-track{white-space:nowrap;max-width:none;will-change:transform,filter,opacity}
.k-huge-track .k-sentence{max-width:none}
/* ---- macro_ui ---- */
.k-ghost{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);border-radius:calc(var(--radius)*1.4);background:var(--surface);
  border:1px solid var(--line);box-shadow:0 calc(30px*var(--U)) calc(80px*var(--U)) rgba(0,0,0,.30);overflow:hidden;will-change:filter,opacity,transform}
.k-ghost-in{position:absolute;inset:0;padding:9% 8%;box-sizing:border-box;display:flex;flex-direction:column;gap:7%}
.k-gbar{border-radius:99px;background:color-mix(in srgb,var(--fg) 14%,transparent);flex:none}
.k-grow{display:flex;align-items:center;gap:5%}
.k-gcirc{border-radius:50%;background:color-mix(in srgb,var(--fg) 14%,transparent);flex:none}
.k-gsq{border-radius:18%;flex:none}
.k-vig{position:absolute;inset:0;pointer-events:none;background:radial-gradient(ellipse at 50% 50%,transparent 42%,color-mix(in srgb,var(--bg) 72%,transparent) 100%)}
.k-glow{position:absolute;left:50%;top:50%;width:66%;height:56%;transform:translate(-50%,-50%);border-radius:50%;
  background:radial-gradient(ellipse,var(--primary) 0%,transparent 68%);filter:blur(calc(70px*var(--U)));opacity:.38;pointer-events:none}
.k-pill{display:flex;align-items:center;box-sizing:border-box;overflow:hidden;background:var(--surface);border:2px solid var(--line);
  box-shadow:0 calc(26px*var(--U)) calc(70px*var(--U)) rgba(0,0,0,.42),0 0 0 1px var(--line);will-change:transform,opacity}
.k-pill.is-active{border-color:var(--primary);box-shadow:0 calc(26px*var(--U)) calc(70px*var(--U)) rgba(0,0,0,.42),0 0 calc(44px*var(--U)) color-mix(in srgb,var(--primary) 55%,transparent)}
.k-micon{flex:none;display:flex;align-items:center;justify-content:center;color:var(--muted)}
.k-micon svg{width:100%;height:100%;display:block}
.k-mtext{flex:1 1 auto;min-width:0;white-space:nowrap;overflow:hidden;display:flex;align-items:center;font-family:var(--fb)}
.k-mph{color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.k-caret{display:inline-block;width:.09em;height:1.02em;min-width:3px;margin-left:.08em;border-radius:2px;background:var(--primary);flex:none;opacity:0}
.k-round{display:flex;align-items:center;justify-content:center;border-radius:50%;box-sizing:border-box;flex:none;
  background:linear-gradient(140deg,var(--primary) 0%,var(--accent) 100%);color:#fff;
  box-shadow:0 calc(30px*var(--U)) calc(80px*var(--U)) rgba(0,0,0,.45),0 0 calc(60px*var(--U)) color-mix(in srgb,var(--primary) 45%,transparent);will-change:transform,opacity}
.k-round.is-on{filter:brightness(1.18) saturate(1.1)}
.k-rectbtn{display:flex;align-items:center;justify-content:center;box-sizing:border-box;overflow:hidden;background:var(--surface);
  box-shadow:0 calc(26px*var(--U)) calc(70px*var(--U)) rgba(0,0,0,.42);will-change:transform,opacity}
.k-rectbtn.is-on{filter:brightness(1.15)}
.k-btncap{position:absolute;left:0;right:0;width:max-content;margin:0 auto;text-align:center;font-family:var(--fb);color:var(--muted);white-space:nowrap}
.k-gcursor{position:absolute;left:0;top:0;pointer-events:none;filter:drop-shadow(0 calc(10px*var(--U)) calc(20px*var(--U)) rgba(0,0,0,.45));transform-origin:8% 8%;z-index:6;will-change:transform,opacity}
.k-gcursor svg{width:100%;height:100%;display:block}
.k-ripple{position:absolute;width:calc(46px*var(--U));height:calc(46px*var(--U));margin:calc(-23px*var(--U)) 0 0 calc(-23px*var(--U));
  border-radius:50%;border:calc(4px*var(--U)) solid var(--primary);z-index:5;pointer-events:none;opacity:0}
.k-centre{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center}
`;
  const styleEl = document.createElement("style");
  styleEl.textContent =
    css;
  document.head.appendChild(styleEl);

  // GSAP does not render sets scheduled at exactly t=0 when the playhead starts there.
  function showAtZero(root, c) { if (!c.t0) { root.style.opacity = "1"; root.style.visibility = "visible"; } }
  function blink(sub, node, t0, t1) {
    const period = 0.53;
    sub.set(node, {opacity: 1}, t0);
    let on = true, t = t0;
    while (t + period < t1 && t1 > t0) { t += period; on = !on; sub.set(node, {opacity: on ? 1 : 0}, t); }
  }
  const emClass = style => style === "color" ? "k-inner k-em-color" : style === "weight" ? "k-inner k-em-weight"
    : style === "script" ? "k-inner k-em-script" : "k-inner k-em-serif";

  // ---- 1. kinetic_sentence: centred sentences built word by word, replaced on equal sub-durations ----------
  KF.SHOTS.kinetic_sentence = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(0.8, c.dur || 3);
    const lines = (Array.isArray(p.lines) ? p.lines : [p.text || p.title || ""]).flatMap(s => String(s).split(/\n/)).map(s => s.trim()).filter(Boolean);
    const list = lines.length ? lines : [""];
    const emph = Array.isArray(p.emphasis) ? p.emphasis.map(String) : (p.emphasis ? [String(p.emphasis)] : []);
    const style = ["serif", "color", "script", "weight"].includes(p.style) ? p.style : "serif";
    const huge = p.size === "huge";
    const accentKind = p.accent === "none" ? "none" : p.accent === "cursor" ? "cursor" : "icon";
    const cam = el("div", "cam k-stage", root);
    const step = dur / list.length;
    const availW = W * (huge ? 0.94 : PORTRAIT ? 0.80 : 0.86);   // huge: bold full-width type without chopping off first/last Hangul glyphs
    const blur12 = `blur(${(12 * U).toFixed(1)}px)`, blur0 = "blur(0px)";

    list.forEach((line, li) => {
      const wordsArr = line.split(/\s+/).filter(Boolean);
      const emWord = emph[li] != null && String(emph[li]).trim() ? strip(emph[li]) : "";
      const emIdx = emWord ? wordsArr.findIndex(w => strip(w) === emWord) : -1;
      // weighted length: CJK/Hangul glyphs are ~1.75x wider than average Latin glyphs; emphasis word ~1.18x
      const units = wordsArr.reduce((a, w, i) => {
        const cjk = (w.match(/[\uac00-\ud7af\u3000-\u9fff]/g) || []).length;
        const wl = (w.length - cjk) + cjk * 1.75;
        return a + wl * (i === emIdx ? 1.18 : 1);
      }, 0) + Math.max(0, wordsArr.length - 1) * 0.32;
      let fs;
      if (huge) {
        const base = PORTRAIT ? W * 0.36 : H * 0.30;
        fs = clamp(availW / Math.max(1, units * 0.56), base * 0.34, base * 1.65);
      } else {
        const base = (PORTRAIT ? 80 : 94) * U;
        // long lines wrap to two lines inside the safe area instead of shrinking below readability
        const perLine = units > 30 ? units / 2 : units;
        fs = clamp(Math.min(base, availW / Math.max(1, perLine * 0.55)), 30 * U, base);
      }
      const lineEl = el("div", "k-line" + (huge ? " bleed" : ""), cam);
      const track = el("div", huge ? "k-huge-track" : "", lineEl);
      const sent = el("div", "k-sentence", track);
      sent.style.fontSize = fs.toFixed(1) + "px";
      if (!huge) sent.style.maxWidth = availW.toFixed(1) + "px";   // the flex track shrink-wraps; size the sentence itself
      const spans = wordsArr.map((w, wi) => {
        const outer = el("span", "k-word", sent);
        const innerCls = wi === emIdx ? emClass(style) : "k-inner";
        el("span", innerCls, outer, esc(KF.cased(w)));
        if (wi < wordsArr.length - 1) sent.appendChild(document.createTextNode(" "));
        return outer;
      });
      let accent = null;
      if (huge && accentKind !== "none") {
        accent = accentKind === "cursor"
          ? el("span", "k-accent-cursor", sent, KF.CURSOR)
          : el("span", "k-accent", sent, KF.icon(p.icon || "spark"));
        accent.style.fontSize = (Math.min(W, H) * 0.13).toFixed(1) + "px";   // small next to the giant words, whatever fs is
        accent.style.verticalAlign = "middle";
      }
      const t0 = li * step + (li ? 0.05 : 0.06);
      const stagger = clamp(Math.min(0.085, Math.max(0.055, (step - 0.7) / Math.max(1, wordsArr.length - 1))), 0.045, 0.09);
      spans.forEach((sp, wi) => {
        const tw = t0 + wi * stagger;
        sub.fromTo(sp, {opacity: 0, y: fs * 0.30, filter: blur12},
          {opacity: 1, y: 0, filter: blur0, duration: 0.55, ease: "kfOut"}, tw);
        if (wi >= 2 && wi % 3 === 2) c.ev(tw + 0.1, "tick", -13, clamp((wi - wordsArr.length / 2) / 6, -0.4, 0.4));
      });
      c.ev(t0, "swoosh", -7, li % 2 ? 0.25 : -0.25);
      if (accent) {
        const at = t0 + (emIdx >= 0 ? emIdx : wordsArr.length - 1) * stagger + 0.22;
        sub.fromTo(accent, {scale: 0, opacity: 0, rotation: accentKind === "cursor" ? -14 : 0},
          {scale: 1, opacity: 1, rotation: accentKind === "cursor" ? -4 : 0, duration: 0.5, ease: "back.out(1.9)"}, at);
        c.ev(at, "pop", -10, 0.3);
      }
      if (huge) {   // camera pans/zooms gently across the giant words while keeping glyphs legible
        const pan = W * 0.03;
        sub.fromTo(track, {x: pan, scale: 1.0}, {x: -pan, scale: 1.04, duration: step, ease: "sine.inOut"}, t0 - (li ? 0.05 : 0.06));
      }
      if (li < list.length - 1) {   // quick blur-out, completed before the next line builds
        const tOut = (li + 1) * step - 0.26;
        sub.to(lineEl, {opacity: 0, y: -fs * 0.16, filter: `blur(${(10 * U).toFixed(1)}px)`, duration: 0.24, ease: "power2.in", immediateRender: false}, Math.max(t0 + 0.3, tOut));
      }
    });
    if (!huge) KF.drift(sub, cam, dur, 0.012, 0.35);   // tiny glide only: sized text must stay in the safe area
    return sub;
  };

  // ---- 2. macro_ui: extreme close-up of one control; giant cursor glides in, clicks, control reacts ---------
  KF.SHOTS.macro_ui = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.2, c.dur || 3.5);
    const target = p.target === "button" ? "button" : "input";
    const ui = (p && p.ui) || null;
    const nodes = ui && Array.isArray(ui.nodes) ? ui.nodes.filter(n => n && Array.isArray(n.box) && n.box.length === 4) : [];
    const node = nodes.find(n => n.type === target) || nodes.find(n => n.type === (target === "input" ? "button" : "input")) || null;
    const iconName = p.icon || (node && node.icon) || "spark";
    const text = String(p.text != null ? p.text : (node && (target === "input" ? node.text : node.text)) || "");
    const S = Math.min(W, H) / 1080;
    const floorFs = 26 * S * 1.06;   // stays above the 22px-at-1080p QC floor at any canvas

    const cam = el("div", "cam k-stage", root);
    // surroundings: the same control's neighbourhood, heavily out of focus (depth of field)
    const ghost = el("div", "k-ghost", cam);
    Object.assign(ghost.style, PORTRAIT
      ? {width: (W * 0.94) + "px", height: (H * 0.52) + "px"}
      : {width: (W * 0.9) + "px", height: (H * 0.68) + "px"});
    const gin = el("div", "k-ghost-in", ghost);
    const grow1 = el("div", "k-grow", gin);
    const gc1 = el("div", "k-gcirc", grow1); gc1.style.cssText = "width:12%;aspect-ratio:1";
    const gb1 = el("div", "k-gbar", grow1); gb1.style.cssText = "width:46%;height:14px";
    const gb2 = el("div", "k-gbar", gin); gb2.style.cssText = "width:72%;height:14px";
    const grow2 = el("div", "k-grow", gin);
    const gs = el("div", "k-gsq", grow2); gs.style.cssText = "width:16%;aspect-ratio:1;background:var(--primary)";
    const gb3 = el("div", "k-gbar", grow2); gb3.style.cssText = "width:44%;height:14px";
    const gb4 = el("div", "k-gbar", gin); gb4.style.cssText = "width:58%;height:14px";
    const gb5 = el("div", "k-gbar", gin); gb5.style.cssText = "width:34%;height:14px;margin-top:6%";
    el("div", "k-glow", cam);
    el("div", "k-vig", cam);
    const centre = el("div", "k-centre", cam);

    let ctrl, iconWrap, clickPt, fontPx = 0, caption = null;
    const on = {v: 0};          // 0 -> 1 at the click frame; KF.after applies the visible reaction
    if (target === "input") {
      const pillW = PORTRAIT ? W * 0.86 : W * 0.74;   // text sits well inside the pill, so the dolly cannot push it out of the safe area
      const phText = String(p.placeholder || (node && node.placeholder) || "Ask anything…");
      const longest = Math.max(text.length, phText.length, 1);
      const iconArea = 96 * U;
      fontPx = clamp((pillW - iconArea - 70 * U) / (longest * 0.52), floorFs, 58 * U);
      let pillH = clamp(fontPx * 2.65, 110 * U, H * 0.30);
      let radius = pillH / 2;
      if (node && node.box && node.box[2] > 0) {
        const sc = pillW / node.box[2];
        pillH = clamp(node.box[3] * sc, fontPx * 2.9, H * 0.32);
        radius = clamp(num(node.radius, pillH / 2) * sc, 6 * U, pillH / 2);
      }
      ctrl = el("div", "k-pill", centre);
      Object.assign(ctrl.style, {width: pillW + "px", height: pillH + "px", borderRadius: radius.toFixed(1) + "px", fontSize: fontPx.toFixed(1) + "px"});
      if (node) {
        if (col(node.fill, "")) ctrl.style.background = node.fill.trim();
        if (col(node.border, "")) ctrl.style.borderColor = node.border.trim();
        ctrl.style.borderWidth = Math.max(2, 2 * U) + "px";
      }
      iconWrap = el("span", "k-micon", ctrl, KF.icon(iconName));
      Object.assign(iconWrap.style, {width: (fontPx * 1.05).toFixed(1) + "px", height: (fontPx * 1.05).toFixed(1) + "px",
        marginLeft: (fontPx * 0.55).toFixed(1) + "px", marginRight: (fontPx * 0.4).toFixed(1) + "px",
        color: node && col(node.color, "") ? node.color.trim() : "var(--primary)"});
      const mtext = el("span", "k-mtext", ctrl);
      const txtSpan = el("span", "", mtext, "");
      if (node && col(node.color, "")) txtSpan.style.color = node.color.trim();
      const phSpan = el("span", "k-mph", mtext, esc(phText));
      const caret = el("i", "k-caret", mtext);
      const padR = el("span", "", ctrl); padR.style.cssText = `width:${(fontPx * 0.6).toFixed(1)}px;flex:none`;
      clickPt = [(W - pillW) / 2 + fontPx * 0.55 + fontPx * 1.05 + fontPx * 0.5, H / 2];
      ctrl._k = {txtSpan, phSpan, caret, text};
    } else {
      const nodeRound = !node || num(node.radius, 0) >= Math.min(node.box ? node.box[2] : 1, node.box ? node.box[3] : 1) * 0.42;
      const fillBg = node && col(node.fill, "") ? node.fill.trim() : "";
      if (nodeRound) {
        const D = clamp(Math.min(W, H) * (PORTRAIT ? 0.46 : 0.44), 180 * U, H * 0.52);
        ctrl = el("div", "k-round", centre);
        ctrl.style.width = D + "px"; ctrl.style.height = D + "px";
        if (fillBg) ctrl.style.background = fillBg;
        const ic = node && col(node.color, "") ? node.color.trim() : "#fff";
        iconWrap = el("span", "k-micon", ctrl, KF.icon(iconName));
        Object.assign(iconWrap.style, {width: (D * 0.44).toFixed(1) + "px", height: (D * 0.44).toFixed(1) + "px", color: ic});
        clickPt = [W / 2, H / 2];
        fontPx = D * 0.44;
        if (text) {
          caption = el("div", "k-btncap", cam, esc(text));
          caption.style.fontSize = KF.px(34);
          caption.style.top = (H / 2 + D / 2 + 34 * U) + "px";
        }
      } else {
        const bw = PORTRAIT ? W * 0.66 : W * 0.44;
        const sc = bw / Math.max(1, node.box[2]);
        const bh = clamp(node.box[3] * sc, 96 * U, H * 0.3);
        const brad = clamp(num(node.radius, 16) * sc, 8 * U, bh / 2);
        fontPx = clamp(num(node.size, 20) * sc, floorFs, 52 * U);
        ctrl = el("div", "k-rectbtn", centre);
        Object.assign(ctrl.style, {width: bw + "px", height: bh + "px", borderRadius: brad.toFixed(1) + "px", fontSize: fontPx.toFixed(1) + "px"});
        if (fillBg) ctrl.style.background = fillBg;
        if (col(node.border, "")) ctrl.style.border = `${Math.max(2, 2 * U)}px solid ${node.border.trim()}`;
        const ic = node && col(node.color, "") ? node.color.trim() : "#fff";
        ctrl.style.color = ic;
        iconWrap = el("span", "k-micon", ctrl, KF.icon(iconName));
        Object.assign(iconWrap.style, {width: (fontPx * 1.15).toFixed(1) + "px", height: (fontPx * 1.15).toFixed(1) + "px",
          marginRight: (fontPx * 0.45).toFixed(1) + "px", color: ic});
        el("span", "", ctrl, esc(text || node.text || ""));
        clickPt = [W / 2, H / 2];
      }
    }
    const iconPath = iconWrap.querySelector("path");
    const baseColor = iconWrap.style.color || "";
    after.push(() => {
      const active = on.v > 0.5;
      ctrl.classList.toggle("is-active", active);
      ctrl.classList.toggle("is-on", active);
      // filling an open icon path (check/link) renders as a sliver; only closed glyphs (spark/bolt) fill well,
      // so the button reaction is the brightness class and only the input icon fills
      if (iconPath) iconPath.setAttribute("fill", active && target === "input" ? "currentColor" : "none");
      iconWrap.style.color = active && target === "input" ? "var(--primary)" : baseColor;
    });

    // giant cursor (KF.CURSOR scaled ~5x) + ripple
    const curSize = 158 * U;
    const cursor = el("div", "k-gcursor", cam, KF.CURSOR);
    Object.assign(cursor.style, {width: curSize + "px", height: curSize + "px", opacity: "0"});
    const ripple = el("div", "k-ripple", cam);
    Object.assign(ripple.style, {left: clickPt[0] + "px", top: clickPt[1] + "px"});

    // ---- choreography: settle, dolly, cursor glides in on an arc, one click, reaction, optional typing ----
    const tClick = clamp(dur * 0.34, 0.65, 1.5);
    const tArrive = tClick - 0.22;                    // settle 6-10 frames before the click
    const tGlide = Math.max(0.12, tArrive - 0.7);
    sub.fromTo(ctrl, {scale: 0.92, opacity: 0, y: 26 * U}, {scale: 1, opacity: 1, y: 0, duration: 0.65, ease: "kfOut"}, 0.04);
    sub.fromTo(ghost, {opacity: 0.45, filter: `blur(${(26 * U).toFixed(1)}px) brightness(.72)`},
      {opacity: 0.9, filter: `blur(${(15 * U).toFixed(1)}px) brightness(.88)`, duration: 1.1, ease: "power1.out"}, 0);
    sub.fromTo(cam, {scale: 1.035, x: -10 * U}, {scale: 1.09, x: 10 * U, duration: dur, ease: "sine.inOut"}, 0);
    c.ev(0.06, "whoosh", -5, -0.2);
    const tipX = clickPt[0] - curSize * 0.10, tipY = clickPt[1] - curSize * 0.06;
    const startX = W * 0.84, startY = H * 0.82, midX = W * 0.74, midY = H * 0.30;
    sub.fromTo(cursor, {x: startX, y: startY, opacity: 0}, {opacity: 1, duration: 0.16, ease: "power1.out"}, tGlide);
    sub.to(cursor, {keyframes: [
      {x: midX, y: midY, duration: Math.max(0.2, (tArrive - tGlide) * 0.55), ease: "power2.out"},
      {x: tipX, y: tipY, duration: Math.max(0.2, (tArrive - tGlide) * 0.45), ease: "power3.out"},
    ], immediateRender: false}, tGlide);
    c.ev(tGlide + 0.03, "swoosh", -9, 0.25);
    // the click: cursor press, ripple, control reacts on the same frame
    sub.set(cursor, {scale: 0.92}, tClick);
    sub.to(cursor, {scale: 1, duration: 0.16, ease: "power2.out", immediateRender: false}, tClick + 0.09);
    sub.fromTo(ripple, {scale: 0.3, opacity: 0.85}, {scale: 3.2, opacity: 0, duration: 0.55, ease: "power2.out"}, tClick);
    sub.to(ctrl, {scale: 0.985, duration: 0.07, yoyo: true, repeat: 1, immediateRender: false}, tClick);
    sub.fromTo(on, {v: 0}, {v: 1, duration: 0.02, ease: "none"}, tClick);
    c.ev(tClick, "click", -3, 0.2);
    if (caption) sub.fromTo(caption, {opacity: 0, y: 10 * U}, {opacity: 1, y: 0, duration: 0.4, ease: "kfOut"}, tClick + 0.12);

    let tFadeCursor = tClick + 0.75;
    if (target === "input" && ctrl._k) {
      const {txtSpan, phSpan, caret} = ctrl._k;
      const typeText = ctrl._k.text;
      if (typeText) {
        const tType = tClick + 0.28;
        const avail = Math.max(0.35, dur - tType - 0.55);
        const typeDur = Math.min(typeText.length * 0.055, avail);
        const st = {n: 0};
        sub.fromTo(st, {n: 0}, {n: typeText.length, duration: Math.max(0.2, typeDur), ease: "none"}, tType);
        after.push(() => {
          const k = Math.round(st.n);
          txtSpan.textContent = typeText.slice(0, k);
          phSpan.style.display = k ? "none" : "";
        });
        const cps = typeText.length / Math.max(0.2, typeDur);
        for (let i = 0; i < typeText.length; i += 3) c.ev(tType + i / cps, "type", -12, 0.1);
        blink(sub, caret, tClick, Math.min(dur - 0.12, tType + typeDur + 0.35));
        // retreat down-left while typing so the giant cursor never covers the first letters
        sub.to(cursor, {x: tipX - curSize * 0.5, y: tipY + fontPx * 1.15, duration: 0.45, ease: "power2.out", immediateRender: false}, tClick + 0.22);
        tFadeCursor = tType + typeDur + 0.3;
      } else {
        blink(sub, caret, tClick, dur - 0.1);
        tFadeCursor = Math.min(dur - 0.35, tClick + 1.1);
      }
    }
    if (tFadeCursor < dur - 0.2) sub.to(cursor, {opacity: 0, duration: 0.3, ease: "power1.out", immediateRender: false}, tFadeCursor);
    return sub;
  };
})();
