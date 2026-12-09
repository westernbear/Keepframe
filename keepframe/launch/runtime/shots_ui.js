// shots_ui.js — ui_native: rebuild a ui.json spec as real DOM and choreograph it (panels settle,
// rows stagger, camera pushes to the focus group, cursor clicks/types, a row highlights).
// Contract: (root, p, c) => GSAP sub-timeline, deterministic under __seek(); state-driven text via
// KF.after; sound cues via c.ev(localTime, kind, gain, pan). Params: ui (spec object), fit
// (fraction of frame or px width, default 0.78W x 0.8H), crop [x,y,w,h] source px (or fractions),
// focus (group/node id or [x,y,w,h]), type (string to type), results (strings), label, static.
(function () {
  const KF = window.KF;
  if (!KF) return;
  const {el, esc, W, H, PORTRAIT, after} = KF;
  // the rebuilt UI keeps the capture's own proportions: it scales from the frame, not from the 9:16 type boost
  const U = KF.U / (PORTRAIT ? 1.3 : 1);
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const num = (v, d) => (Number.isFinite(+v) ? +v : d);
  const COLORS = /^#[0-9a-f]{3,8}$|^rgba?\([\d\s.,%]+\)$|^var\(--[\w-]+\)$/i;
  const col = (v, d) => (typeof v === "string" && COLORS.test(v.trim()) ? v.trim() : d);
  const box4 = b => (Array.isArray(b) && b.length === 4 && b.every(Number.isFinite) && b[2] > 0 && b[3] > 0) ? b.slice(0, 4) : null;
  const inter = (a, b) => {
    const x = Math.max(a[0], b[0]), y = Math.max(a[1], b[1]);
    const r = Math.min(a[0] + a[2], b[0] + b[2]), d = Math.min(a[1] + a[3], b[1] + b[3]);
    return r > x && d > y ? [x, y, r - x, d - y] : null;
  };
  const union = boxes => boxes.filter(Boolean).reduce((acc, b) => !acc ? b.slice(0, 4) :
    [Math.min(acc[0], b[0]), Math.min(acc[1], b[1]),
     Math.max(acc[0] + acc[2], b[0] + b[2]) - Math.min(acc[0], b[0]),
     Math.max(acc[1] + acc[3], b[1] + b[3]) - Math.min(acc[1], b[1])], null);

  const css = `
.uin-wrap{position:absolute;box-sizing:border-box;will-change:transform,opacity}
.uin-node{position:absolute;box-sizing:border-box}
.uin-text{display:flex;overflow:visible}
.uin-mask{display:block;width:auto;height:100%;overflow:hidden;flex:none}
.uin-tin{display:inline-block;white-space:nowrap;line-height:1.18;will-change:transform}
.uin-input{display:flex;align-items:center;overflow:hidden}
.uin-btn{display:flex;align-items:center;justify-content:center;overflow:hidden}
.uin-media{overflow:hidden}
.uin-media img{width:100%;height:100%;display:block;object-fit:cover}
.uin-iconimg img{object-fit:contain}
.uin-iconfb{display:flex;align-items:center;justify-content:center;width:100%;height:100%}
.uin-iconfb svg{width:68%;height:68%;display:block}
.uin-ph{white-space:nowrap}
.uin-caret{display:inline-block;width:.08em;height:.92em;min-width:2px;margin-left:.07em;border-radius:2px;
  background:var(--primary);vertical-align:-.13em;flex:none}
.uin-hl{position:absolute;box-sizing:border-box;pointer-events:none;background:color-mix(in srgb,var(--primary) 22%,transparent)}
`;
  const styleEl = document.createElement("style");
  styleEl.textContent = css;
  document.head.appendChild(styleEl);

  function showAtZero(root, c) { if (!c.t0) { root.style.opacity = "1"; root.style.visibility = "visible"; } }
  function blink(sub, node, t0, t1) {
    const period = 0.53;
    sub.set(node, {opacity: 1}, t0);
    let on = true, t = t0;
    while (t + period < t1) { t += period; on = !on; sub.set(node, {opacity: on ? 1 : 0}, t); }
  }
  // DOM ingest writes computed text-align values ("start"/"end"), the schema examples use left/right
  const alignOf = n => (n && (n.align === "right" || n.align === "end")) ? "right" : (n && n.align === "center" ? "center" : "left");
  function lum(hex) {
    const m = /^#([0-9a-f]{6})/i.exec(hex || "");
    if (!m) return 0;
    const n = parseInt(m[1], 16);
    return (0.2126 * (n >> 16 & 255) + 0.7152 * (n >> 8 & 255) + 0.0722 * (n & 255)) / 255;
  }

  KF.SHOTS.ui_native = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    try {
      const ui = (p && p.ui) || null;
      const nodes = ui && Array.isArray(ui.nodes) ? ui.nodes.filter(n => n && box4(n.box)) : [];
      if (!ui || !nodes.length) { window.__messages && window.__messages.push({code: "ui_empty", text: "ui_native: no spec nodes"}); return sub; }
      const staticMode = p.static === true;
      const dur = Math.max(0.8, c.dur || 4);
      const byId = {};
      nodes.forEach(n => { if (n.id != null) byId[String(n.id)] = n; });
      const groups = Array.isArray(ui.groups) ? ui.groups.filter(g => g && g.id != null) : [];
      const groupById = {};
      groups.forEach(g => { groupById[String(g.id)] = g; });
      const resolveMembers = (id, seen) => {
        if (seen.has(String(id))) return [];
        seen.add(String(id));
        const g = groupById[String(id)];
        if (!g) return byId[String(id)] ? [String(id)] : [];
        const out = [];
        (Array.isArray(g.members) ? g.members : []).forEach(m => out.push(...resolveMembers(m, seen)));
        return out;
      };
      const groupBox = g => {
        const b = box4(g.box);
        if (b) return b;
        return union(resolveMembers(g.id, new Set()).map(id => byId[id] && byId[id].box));
      };
      const srcW = num(ui.src && ui.src.w, Math.max(...nodes.map(n => n.box[0] + n.box[2])));
      const srcH = num(ui.src && ui.src.h, Math.max(...nodes.map(n => n.box[1] + n.box[3])));
      const srcBox = [0, 0, srcW, srcH];

      // ---- focus box ------------------------------------------------------------
      let focusBox = null, focusId = null;
      const focusRef = (typeof p.focus === "string" && p.focus) || (typeof ui.focus === "string" && ui.focus) || null;
      if (Array.isArray(p.focus) && p.focus.length === 4 && p.focus.every(Number.isFinite)) {
        const f = p.focus;
        focusBox = (f.every(v => v >= 0 && v <= 1)) ? [f[0] * srcW, f[1] * srcH, f[2] * srcW, f[3] * srcH] : (box4(f) || null);
      } else if (focusRef) {
        focusId = String(focusRef);
        const g = groupById[focusId];
        focusBox = g ? groupBox(g) : (byId[focusId] ? byId[focusId].box.slice(0, 4) : null);
      }
      const rowGroups = groups.filter(g => g.type === "row");
      if (!focusBox && rowGroups.length) { const g = rowGroups[0]; focusId = String(g.id); focusBox = groupBox(g); }
      if (!focusBox) { const inp = nodes.find(n => n.type === "input"); const b = (inp || nodes.find(n => n.type === "button")); if (b) focusBox = b.box.slice(0, 4); }

      // ---- region (crop) and scale: fit first, then keep type >= 22px at 1080p ---
      let region = srcBox.slice(0, 4), explicitCrop = false;
      const cropRaw = Array.isArray(p.crop) && p.crop.length === 4 && p.crop.every(Number.isFinite) ? p.crop : null;
      if (cropRaw) {
        const cb = cropRaw.every(v => v >= 0 && v <= 1) ? [cropRaw[0] * srcW, cropRaw[1] * srcH, cropRaw[2] * srcW, cropRaw[3] * srcH] : cropRaw.slice(0, 4);
        const ci = inter(cb, srcBox);
        if (ci && ci[2] > 8 && ci[3] > 8) { region = ci; explicitCrop = true; }
      }
      let maxW = 0.78 * W, maxH = 0.8 * H;
      if (typeof p.fit === "number" && p.fit > 0 && p.fit <= 1) { maxW = p.fit * W; maxH = p.fit * H; }
      else if (typeof p.fit === "number" && p.fit > 1) { maxW = p.fit; maxH = 0.92 * H; }
      else if (Array.isArray(p.fit) && p.fit.length === 2 && p.fit.every(Number.isFinite)) { maxW = p.fit[0] * W; maxH = p.fit[1] * H; }
      const fontScale = num(ui.font && ui.font.scale, 1) || 1;
      const famRaw = String((ui.font && ui.font.family) || "");
      const fam = /^[A-Za-z][\w -]{0,40}$/.test(famRaw) ? `"${famRaw}",` : "";
      const inRegion = n => {
        const ov = inter(n.box, region);
        if (!ov) return false;
        if (n.type === "panel") return true;
        const area = n.box[2] * n.box[3];
        return area > 0 && (ov[2] * ov[3]) >= 0.3 * area;
      };
      const textSizes = nodes.filter(n => inRegion(n) && (n.type === "text" || n.type === "input" || n.type === "button"))
        .map(n => num(n.size, n.type === "text" ? 14 : 13)).filter(s => s >= 8).sort((a, b) => a - b);
      const repSize = textSizes.length ? textSizes[Math.floor(0.2 * (textSizes.length - 1))] : 13;
      const needed = clamp(22 * U * 1.03 / Math.max(6, repSize * fontScale), 0.2, 6);
      let scale = Math.min(maxW / region[2], maxH / region[3]);
      const safeW = 0.92 * W, safeH = 0.92 * H;
      if (needed > scale) {
        if (region[2] * needed <= safeW && region[3] * needed <= safeH) {
          scale = needed;   // upscale the whole spec, still inside the safe area
        } else if (!explicitCrop) {
          // crop to the focus neighbourhood (plus an input above it) at the needed scale
          const inp = nodes.find(n => n.type === "input" && inRegion(n));
          const anchor = union([focusBox, inp && focusBox && inp.box[1] < focusBox[1] + focusBox[3] ? inp.box : null]) || region;
          const cropW = Math.min(region[2], safeW / needed), cropH = Math.min(region[3], safeH / needed);
          const ax = clamp(anchor[0] - cropW * 0.04, region[0], region[0] + region[2] - cropW);
          const ay = clamp(anchor[1] - cropH * 0.05, region[1], region[1] + region[3] - cropH);
          region = [ax, ay, cropW, cropH];
          scale = needed;
        }
      }
      scale = clamp(scale, 0.05, 8);
      const dispW = region[2] * scale, dispH = region[3] * scale;
      const wrapL = (W - dispW) / 2, wrapT = (H - dispH) / 2;
      const X = v => ((v - region[0]) * scale).toFixed(1) + "px";
      const fontPx = n => {
        const s = num(n.size, n.type === "text" ? 14 : 13) * fontScale;
        return clamp(Math.max(s * scale, Math.min(22.6 * U, s * scale * 1.6)), 4, 220);
      };
      const rad = (n, w, h) => Math.min(num(n.radius, 0) * scale, Math.min(w, h) / 2);

      // ---- DOM -------------------------------------------------------------------
      const cam = el("div", "cam uin-cam", root);
      el("div", "glow", cam);
      const wrap = el("div", "uin-wrap", cam);
      Object.assign(wrap.style, {left: wrapL + "px", top: wrapT + "px", width: dispW + "px", height: dispH + "px"});
      if (col(ui.bg, "")) wrap.style.background = ui.bg.trim();
      const els = {}, tinById = {}, rowInfo = [];
      const typeStr = typeof p.type === "string" ? p.type : "";
      const inpNode = nodes.find(n => n.type === "input" && inRegion(n)) || null;
      const doType = !staticMode && !!inpNode && typeStr.length > 0;

      nodes.forEach(n => {
        if (!inRegion(n) || n.id == null) return;
        const ov = inter(n.box, region);
        const clipped = !!ov && (ov[0] !== n.box[0] || ov[1] !== n.box[1] || ov[2] !== n.box[2] || ov[3] !== n.box[3]);
        const b = ov || n.box;
        const x = (b[0] - region[0]) * scale, y = (b[1] - region[1]) * scale;
        const w = Math.max(1, b[2] * scale), h = Math.max(1, b[3] * scale);
        const d = el("div", "uin-node", wrap);
        Object.assign(d.style, {left: x.toFixed(1) + "px", top: y.toFixed(1) + "px", width: w.toFixed(1) + "px", height: h.toFixed(1) + "px"});
        if (n.type === "panel") {
          if (col(n.fill, "")) d.style.background = n.fill.trim();
          if (col(n.border, "")) d.style.border = `${Math.max(1, scale).toFixed(1)}px solid ${n.border.trim()}`;
          d.style.borderRadius = rad(n, w, h).toFixed(1) + "px";
          if (n.shadow) d.style.boxShadow = `0 ${(34 * U).toFixed(1)}px ${(90 * U).toFixed(1)}px rgba(0,0,0,.45)`;
        } else if (n.type === "text") {
          d.className += " uin-text";
          const fs = fontPx(n);
          Object.assign(d.style, {fontFamily: fam + "var(--fb)", fontSize: fs.toFixed(1) + "px",
            fontWeight: num(n.weight, 400), color: col(n.color, "var(--fg)"), textAlign: alignOf(n)});
          const mask = el("span", "uin-mask", d);
          const tin = el("span", "uin-tin", mask, esc(n.text || ""));
          if (clipped) { mask.style.maxWidth = "100%"; tin.style.display = "block"; }   // clipped box: measure as the clipped rect, not the glyph run
          tin.style.textAlign = alignOf(n);
          if (alignOf(n) !== "left") { mask.style.width = "100%"; tin.style.display = "block"; }
          tinById[String(n.id)] = tin;
        } else if (n.type === "input") {
          d.className += " uin-input";
          const fs = fontPx(n);
          if (col(n.fill, "")) d.style.background = n.fill.trim();
          if (col(n.border, "")) d.style.border = `${Math.max(1, scale).toFixed(1)}px solid ${n.border.trim()}`;
          d.style.borderRadius = rad(n, w, h).toFixed(1) + "px";
          Object.assign(d.style, {fontFamily: fam + "var(--fb)", fontSize: fs.toFixed(1) + "px",
            fontWeight: num(n.weight, 400), color: col(n.color, lum(col(n.fill, ui.bg || "")) > 0.5 ? "#2f2c28" : "var(--fg)"),
            paddingLeft: (fs * 0.45).toFixed(1) + "px", paddingRight: (fs * 0.3).toFixed(1) + "px"});
          const phCol = lum(col(n.fill, ui.bg || "")) > 0.5 ? "rgba(0,0,0,.45)" : "rgba(255,255,255,.45)";
          const ph = el("span", "uin-ph", d, esc(n.placeholder || ""));
          ph.style.color = phCol;
          const txt = el("span", "uin-intext", d, "");
          txt.style.whiteSpace = "nowrap";
          const caret = el("i", "uin-caret", d);
          caret.style.opacity = staticMode ? "1" : "0";
          const initial = staticMode ? (typeStr || String(n.text || "")) : (doType ? "" : String(n.text || ""));
          txt.textContent = initial;
          ph.style.display = initial ? "none" : "";
          d._uin = {txt, ph, caret, node: n};
          tinById[String(n.id)] = txt;
        } else if (n.type === "button") {
          d.className += " uin-btn";
          const fs = fontPx(n);
          if (col(n.fill, "")) d.style.background = n.fill.trim();
          if (col(n.border, "")) d.style.border = `${Math.max(1, scale).toFixed(1)}px solid ${n.border.trim()}`;
          d.style.borderRadius = rad(n, w, h).toFixed(1) + "px";
          Object.assign(d.style, {fontFamily: fam + "var(--fb)", fontSize: fs.toFixed(1) + "px",
            fontWeight: num(n.weight, 600), color: col(n.color, lum(col(n.fill, "")) > 0.5 ? "#2f2c28" : "#fff")});
          el("span", "", d, esc(n.text || ""));
        } else if (n.type === "image" || n.type === "icon") {
          d.className += " uin-media" + (n.type === "icon" ? " uin-iconimg" : "");
          d.style.borderRadius = rad(n, w, h).toFixed(1) + "px";
          if (typeof n.crop === "string" && n.crop) {
            const img = el("img", "", d);
            img.src = n.crop;
            img.alt = "";
          } else {
            d.innerHTML = `<span class="uin-iconfb" style="color:${col(n.color, "var(--primary)")}">${KF.icon(n.icon || "spark")}</span>`;
            if (col(n.fill, "")) d.style.background = n.fill.trim();
          }
        } else {
          if (col(n.fill, "")) d.style.background = n.fill.trim();
          d.style.borderRadius = rad(n, w, h).toFixed(1) + "px";
        }
        els[String(n.id)] = d;
      });

      // row metadata (primary text = first title/role text member, else first text member)
      const nodeText = n => String((n && n.text) || "");
      rowGroups.forEach(g => {
        const memberIds = resolveMembers(g.id, new Set()).filter(id => els[id]);
        const memberNodes = memberIds.map(id => byId[id]);
        const primNode = memberNodes.find(n => n.type === "text" && (n.role === "title" || n.role === "label")) ||
          memberNodes.find(n => n.type === "text");
        rowInfo.push({id: String(g.id), g, els: memberIds.map(id => els[id]),
          box: groupBox(g), primId: primNode ? String(primNode.id) : null, primText: nodeText(primNode),
          allText: memberNodes.map(nodeText).join(" ").trim()});
      });
      rowInfo.sort((a, b) => ((a.box ? a.box[1] : 0) - (b.box ? b.box[1] : 0)) || ((a.box ? a.box[0] : 0) - (b.box ? b.box[0] : 0)));
      const rowOfNode = {};
      rowGroups.forEach(g => resolveMembers(g.id, new Set()).forEach(id => { rowOfNode[id] = String(g.id); }));

      // highlight overlay for the focus row (inserted under its first member, above earlier panels)
      let hlEl = null;
      const focusRow = focusId ? rowInfo.find(r => r.id === focusId) : null;
      if (!staticMode && focusBox && inter(focusBox, region)) {
        const fb = inter(focusBox, region) || focusBox;
        hlEl = el("div", "uin-hl", wrap);
        Object.assign(hlEl.style, {left: ((fb[0] - region[0]) * scale).toFixed(1) + "px", top: ((fb[1] - region[1]) * scale).toFixed(1) + "px",
          width: (fb[2] * scale).toFixed(1) + "px", height: (fb[3] * scale).toFixed(1) + "px",
          borderRadius: rad({radius: 8}, fb[2] * scale, fb[3] * scale).toFixed(1) + "px", opacity: "0"});
        const memberIds = focusRow ? resolveMembers(focusRow.id, new Set()) : [];
        const firstContent = focusRow && focusRow.els.find((e, i) => (byId[memberIds[i]] || {}).type !== "panel");
        if (firstContent && firstContent.parentNode === wrap) wrap.insertBefore(hlEl, firstContent);
        else if (focusRow && focusRow.els[0] && focusRow.els[0].parentNode === wrap) wrap.insertBefore(hlEl, focusRow.els[0]);
      }

      // ---- static fidelity frame: final layout, no animation, no camera push ------
      if (staticMode) return sub;

      // ---- entrance choreography --------------------------------------------------
      const stepFor = count => clamp((dur * 0.3) / Math.max(1, count), 0.03, 0.085);
      const inRow = new Set(Object.keys(rowOfNode));
      const textReveal = (nodeId, t) => {
        const tin = tinById[nodeId];
        if (tin && nodes.find(n => String(n.id) === nodeId && n.type === "text"))
          sub.fromTo(tin, {yPercent: 120}, {yPercent: 0, duration: 0.38, ease: "kfOut"}, t);
      };
      const rootPanels = nodes.filter(n => n.type === "panel" && !n.parent && els[String(n.id)]);
      rootPanels.forEach(n => {
        sub.fromTo(els[String(n.id)], {opacity: 0, scale: 0.96}, {opacity: 1, scale: 1, duration: 0.55, ease: "kfOut"}, 0);
      });
      c.ev(0.05, "swoosh", -6);
      const childPanels = nodes.filter(n => n.type === "panel" && n.parent && els[String(n.id)] && !inRow.has(String(n.id)))
        .sort((a, b) => a.box[1] - b.box[1] || a.box[0] - b.box[0] ||
          String(a.parent).localeCompare(String(b.parent)));
      const panelT = {};
      childPanels.forEach((n, i) => {
        const t = 0.14 + i * stepFor(childPanels.length);
        panelT[String(n.id)] = t;
        sub.fromTo(els[String(n.id)], {opacity: 0, y: 12 * U}, {opacity: 1, y: 0, duration: 0.45, ease: "kfOut"}, t);
      });
      const rowT = {};
      rowInfo.forEach((r, i) => {
        const t = 0.24 + i * stepFor(rowInfo.length);
        rowT[r.id] = t;
        if (r.els.length) sub.fromTo(r.els, {opacity: 0, y: 12 * U}, {opacity: 1, y: 0, duration: 0.45, ease: "kfOut"}, t);
        resolveMembers(r.id, new Set()).forEach(id => textReveal(id, t + 0.1));
        if (i < 4) c.ev(t + 0.05, "tick", -13, clamp((((r.box ? r.box[0] + r.box[2] / 2 : 0) - region[0]) / Math.max(1, region[2]) - 0.5), -0.5, 0.5));
      });
      const covered = new Set([...rootPanels, ...childPanels].map(n => String(n.id)));
      const rest = nodes.filter(n => els[String(n.id)] && !covered.has(String(n.id)) && !inRow.has(String(n.id)) &&
        !(n.type === "text" && Object.values(rowOfNode).includes(String(n.id))))
        .sort((a, b) => a.box[1] - b.box[1] || a.box[0] - b.box[0]);
      rest.forEach((n, i) => {
        const t = (n.parent && panelT[String(n.parent)] != null) ? panelT[String(n.parent)] + 0.08 : 0.24 + i * stepFor(rest.length);
        sub.fromTo(els[String(n.id)], {opacity: 0, y: 12 * U}, {opacity: 1, y: 0, duration: 0.45, ease: "kfOut"}, t);
        textReveal(String(n.id), t + 0.08);
      });

      // ---- beat schedule: camera first, then one change per beat ------------------
      const results = (Array.isArray(p.results) ? p.results : []).map(String).filter(s => s.length);
      const hasResults = results.length > 0;
      let typeDur = doType ? clamp(typeStr.length * 0.055, 0.45, Math.max(0.5, dur * 0.34)) : 0;
      const schedule = td => {
        const camStart = clamp(dur * 0.14, 0.35, 0.8), camDur = clamp(dur * 0.18, 0.6, 0.95);
        const clickInT = camStart + camDur * 0.55 + 0.72;   // cursor travels during the push, settles, clicks
        const typeStart = clickInT + 0.06, typeEnd = typeStart + td;
        const resStart = typeEnd + 0.2;
        const rowMoveStart = (doType || hasResults) ? (hasResults ? resStart + 0.55 : typeEnd + 0.12) : camStart + camDur + 0.2;
        const clickRowT = rowMoveStart + 0.65;
        return {camStart, camDur, clickInT, typeStart, typeEnd, resStart, rowMoveStart, clickRowT, labelT: clickRowT + 0.16};
      };
      let S = schedule(typeDur);
      if (S.labelT > dur - 0.45 && doType) {           // compress typing first, then the push
        typeDur = Math.max(0.3, typeDur - (S.labelT - (dur - 0.45)));
        S = schedule(typeDur);
      }
      // camera push toward the focus box (clamped so the focus stays in the safe area)
      const camFinal = {z: 1, x: 0, y: 0};
      let zoom = 1;
      if (focusBox && inter(focusBox, region)) {
        const fb = inter(focusBox, region);
        const fwPx = Math.max(1, fb[2] * scale), fhPx = Math.max(1, fb[3] * scale);
        zoom = clamp((W * 0.72) / fwPx, 1.3, 1.6);
        zoom = Math.min(zoom, Math.max(1.05, safeW / fwPx), Math.max(1.05, safeH / fhPx));
        const fcx = wrapL + (fb[0] + fb[2] / 2 - region[0]) * scale;
        const fcy = wrapT + (fb[1] + fb[3] / 2 - region[1]) * scale;
        // clamp zoom + translation so every text box that starts inside the 4% safe area stays inside
        // it at the pushed framing (scale and translation share one ease, so projected positions are
        // linear in progress and safe endpoints imply a safe path)
        const sL = W * 0.04 + 2, sR = W * 0.96 - 2, sT = H * 0.04 + 2, sB = H * 0.96 - 2;
        const tBoxes = [];
        nodes.filter(n => inRegion(n) && (n.type === "text" || n.type === "input" || n.type === "button")).forEach(n => {
          const b = inter(n.box, region);
          if (!b) return;
          // glyphs can run wider than the spec box (font-size floor, font fallback): inflate text boxes
          // (not clipped ones: their rendered rect is exactly the clipped box)
          let bx = b[0], bw = b[2];
          const isClipped = b[0] !== n.box[0] || b[1] !== n.box[1] || b[2] !== n.box[2] || b[3] !== n.box[3];
          if (n.type === "text" && !isClipped) {
            const extra = b[2] * 0.35;
            if (alignOf(n) === "right") bx -= extra;
            else if (alignOf(n) === "center") bx -= extra / 2;
            bw += extra;
          }
          tBoxes.push({x: wrapL + (bx - region[0]) * scale, y: wrapT + (b[1] - region[1]) * scale, w: bw * scale, h: b[3] * scale});
        });
        const spread = (get, size) => {
          const wh = size === "x" ? "w" : "h";
          const inside = tBoxes.filter(b => get(b) >= (size === "x" ? sL - 3 : sT - 3) && get(b) + b[wh] <= (size === "x" ? sR + 3 : sB + 3));
          if (!inside.length) return 0;
          const lo = Math.min(...inside.map(get)), hi = Math.max(...inside.map(b => get(b) + b[wh]));
          return hi - lo;
        };
        const spX = spread(b => b.x, "x"), spY = spread(b => b.y, "y");
        if (spX > 0) zoom = Math.max(1, Math.min(zoom, (sR - sL) * 0.995 / spX));
        if (spY > 0) zoom = Math.max(1, Math.min(zoom, (sB - sT) * 0.995 / spY));
        let tx = -zoom * (fcx - W / 2), ty = -zoom * (fcy - H / 2);
        let xLo = -Infinity, xHi = Infinity, yLo = -Infinity, yHi = Infinity;
        tBoxes.forEach(b => {
          if (b.x >= sL - 3 && b.x + b.w <= sR + 3) {
            xLo = Math.max(xLo, sL - (W / 2 + zoom * (b.x - W / 2)));
            xHi = Math.min(xHi, sR - (W / 2 + zoom * (b.x + b.w - W / 2)));
          }
          if (b.y >= sT - 3 && b.y + b.h <= sB + 3) {
            yLo = Math.max(yLo, sT - (H / 2 + zoom * (b.y - H / 2)));
            yHi = Math.min(yHi, sB - (H / 2 + zoom * (b.y + b.h - H / 2)));
          }
        });
        tx = xLo <= xHi ? clamp(tx, xLo, xHi) : (xLo + xHi) / 2;
        ty = yLo <= yHi ? clamp(ty, yLo, yHi) : (yLo + yHi) / 2;
        if (!Number.isFinite(tx)) tx = -zoom * (fcx - W / 2);
        if (!Number.isFinite(ty)) ty = -zoom * (fcy - H / 2);
        camFinal.z = zoom; camFinal.x = tx; camFinal.y = ty;
        sub.fromTo(cam, {scale: 1, x: 0, y: 0}, {scale: zoom, x: tx, y: ty, duration: S.camDur, ease: "kfInOut"}, S.camStart);
      } else {
        KF.drift(sub, cam, dur, 0.02);
      }
      const specPt = box => {
        const cx = clamp(box[0] + box[2] / 2, region[0], region[0] + region[2]);
        const cy = clamp(box[1] + box[3] / 2, region[1], region[1] + region[3]);
        return [(cx - region[0]) * scale, (cy - region[1]) * scale];
      };

      // ---- cursor (one path: input first if typing, then the focus row) ----------
      const wantCursor = doType || !!(focusBox && inter(focusBox, region));
      let cursor = null, ripple = null;
      if (wantCursor) {
        cursor = el("div", "cursor", wrap, KF.CURSOR);
        cursor.style.opacity = "0"; cursor.style.zIndex = "30";
        ripple = el("div", "ripple", wrap);
        ripple.style.opacity = "0"; ripple.style.zIndex = "29";
      }
      const moveCursor = (target, tStart, moveDur, first, fromPt) => {
        if (!cursor) return;
        const [tx, ty] = target;
        const from = fromPt || [tx + dispW * 0.16, ty + dispH * 0.3];
        if (first) sub.fromTo(cursor, {x: from[0], y: from[1], opacity: 0},
          {x: tx, y: ty, opacity: 1, duration: moveDur, ease: "power3.out"}, tStart);
        else sub.to(cursor, {x: tx, y: ty, opacity: 1, duration: moveDur, ease: "power3.out", immediateRender: false}, tStart);
      };
      const clickAt = (t, pt) => {
        if (!cursor) return;
        sub.set(ripple, {left: pt[0].toFixed(1) + "px", top: pt[1].toFixed(1) + "px"}, t);
        sub.to(cursor, {scale: 0.82, duration: 0.07, yoyo: true, repeat: 1, ease: "power1.inOut", immediateRender: false}, t);
        sub.fromTo(ripple, {scale: 0, opacity: 0.7}, {scale: 3, opacity: 0, duration: 0.6, ease: "power2.out"}, t);
        c.ev(t, "click", -3, 0.2);
      };

      // ---- typing ------------------------------------------------------------------
      let caretNode = null;
      if (inpNode && els[String(inpNode.id)] && els[String(inpNode.id)]._uin) {
        const u = els[String(inpNode.id)]._uin;
        caretNode = u.caret;
        if (doType) {
          const pt = [(inpNode.box[0] - region[0]) * scale + Math.max(16 * U, inpNode.box[2] * scale * 0.07),
                      (inpNode.box[1] + inpNode.box[3] / 2 - region[1]) * scale];
          moveCursor(pt, S.clickInT - 0.7, 0.48, true);
          clickAt(S.clickInT, pt);
          const st = {n: 0};
          sub.fromTo(st, {n: 0}, {n: typeStr.length, duration: typeDur, ease: "none"}, S.typeStart);
          after.push(() => {
            const k = Math.round(st.n);
            u.txt.textContent = typeStr.slice(0, k);
            u.ph.style.display = k ? "none" : "";
          });
          blink(sub, caretNode, S.clickInT, Math.min(dur, S.clickRowT - 0.4));
          const cps = typeStr.length / Math.max(0.1, typeDur);
          for (let k = 0; k < typeStr.length; k += 3) c.ev(S.typeStart + k / cps, "type", -12, 0.1);
        } else if (!staticMode) {
          blink(sub, caretNode, 0.4, dur);
        }
      }

      // ---- results filter ------------------------------------------------------------
      if (hasResults && rowInfo.length) {
        const norm = s => String(s || "").toLowerCase().trim();
        const resNorm = results.map(norm);
        const matched = rowInfo.filter(r => resNorm.includes(norm(r.primText)) || resNorm.some(x => x && norm(r.allText).includes(x)));
        const relabel = matched.length === 0;
        const showRows = relabel ? rowInfo.slice(0, results.length) : matched;
        if (relabel) {
          const swap = {v: 0};
          sub.fromTo(swap, {v: 0}, {v: 1, duration: 0.02, ease: "none"}, S.resStart);
          const pairs = showRows.map((r, i) => ({tin: r.primId ? tinById[r.primId] : null, orig: r.primText, next: results[i]}));
          after.push(() => pairs.forEach(pr => { if (pr.tin) pr.tin.textContent = swap.v > 0.5 ? pr.next : pr.orig; }));
        }
        rowInfo.forEach(r => {
          if (!r.els.length) return;
          if (showRows.includes(r)) {
            const i = showRows.indexOf(r);
            sub.fromTo(r.els, {opacity: 0, y: 12 * U}, {opacity: 1, y: 0, duration: 0.4, ease: "kfOut", immediateRender: false},
              S.resStart + i * 0.07);
          } else {
            sub.to(r.els, {autoAlpha: 0, y: -10 * U, duration: 0.3, ease: "power2.in", immediateRender: false}, S.resStart);
          }
        });
        if (showRows.length) c.ev(S.resStart + 0.05, "tick", -12, 0);
      }

      // ---- focus row click, highlight, label chip ------------------------------------
      if (focusBox && inter(focusBox, region) && cursor) {
        const pt = specPt(focusBox);
        moveCursor(pt, S.rowMoveStart, 0.45, !doType);
        clickAt(S.clickRowT, pt);
        if (hlEl) sub.fromTo(hlEl, {opacity: 0}, {opacity: 1, duration: 0.4, ease: "power2.out"}, S.clickRowT);
        if (caretNode && doType) sub.set(caretNode, {opacity: 0}, S.clickRowT);
        if (typeof p.label === "string" && p.label) {
          const fb = inter(focusBox, region);
          const fx = (fb[0] - region[0]) * scale, fw = fb[2] * scale, fy = (fb[1] - region[1]) * scale;
          // the chip lives in screen space (outside the zoomed wrap) so its size and placement are
          // judged at the pushed framing, not magnified by the camera
          const chip = el("div", "chip", root, `<span class="chipdot"></span>${esc(p.label)}`);
          let cfs = 24 * U;
          chip.style.color = "var(--bg)";   // the stylesheet's later .chip rule would make it white-on-white
          chip.style.zIndex = "31";
          const fh = fb[3] * scale;
          let estW = p.label.length * cfs * 0.62 + 68 * U, estH = cfs * 2.3;
          if (estW > W * 0.5) {   // long label: shrink toward the 22px floor so the chip fits the frame
            cfs = Math.max(22.6 * U, cfs * (W * 0.5) / estW);
            estW = p.label.length * cfs * 0.62 + 68 * U; estH = cfs * 2.3;
          }
          chip.style.fontSize = cfs.toFixed(1) + "px";
          const toScreen = (x, y, w, h) => ({
            x: W / 2 + camFinal.z * ((wrapL + x) - W / 2) + camFinal.x,
            y: H / 2 + camFinal.z * ((wrapT + y) - H / 2) + camFinal.y,
            w: w * camFinal.z, h: h * camFinal.z});
          const textRects = nodes.filter(n => inRegion(n) && (n.type === "text" || n.type === "input" || n.type === "button"))
            .map(n => {
              const r = inter(n.box, region);
              if (!r) return null;
              let bx = r[0], bw = r[2];
              const isClipped = r[0] !== n.box[0] || r[1] !== n.box[1] || r[2] !== n.box[2] || r[3] !== n.box[3];
              if (n.type === "text" && !isClipped) {   // glyphs can run wider than the spec box
                const extra = r[2] * 0.35;
                if (alignOf(n) === "right") bx -= extra;
                else if (alignOf(n) === "center") bx -= extra / 2;
                bw += extra;
              }
              return {x: (bx - region[0]) * scale, y: (r[1] - region[1]) * scale, w: bw * scale, h: r[3] * scale};
            }).filter(Boolean);
          const rowRects = textRects.filter(r => r.x + r.w > fx && r.x < fx + fw && r.y + r.h > fy && r.y < fy + fh)
            .sort((a, b) => a.x - b.x);
          const gaps = [];
          let gx = fx;
          rowRects.forEach(r => { if (r.x > gx) gaps.push([gx, r.x]); gx = Math.max(gx, r.x + r.w); });
          if (fx + fw > gx) gaps.push([gx, fx + fw]);
          const wide = gaps.filter(g => g[1] - g[0] >= estW).sort((a, b) => (b[1] - b[0]) - (a[1] - a[0]))[0];
          const cand = [];
          if (wide) cand.push({x: wide[0] + ((wide[1] - wide[0]) - estW) / 2, y: fy + (fh - estH) / 2, o: "50% 50%"});
          cand.push({x: fx + fw + 14 * U, y: fy + (fh - estH) / 2, o: "0% 50%"});
          cand.push({x: fx + fw - estW - 10 * U, y: fy - estH - 8 * U, o: "100% 100%"});
          cand.push({x: fx + 10 * U, y: fy + fh + 8 * U, o: "0% 0%"});
          cand.push({x: fx + fw - estW - 10 * U, y: fy + fh + 4 * U, o: "100% 0%"});
          cand.push({x: fx + 10 * U, y: fy - estH - 4 * U, o: "0% 100%"});
          const textRectsS = textRects.map(r => toScreen(r.x, r.y, r.w, r.h));
          const worst = c => {
            const pt = toScreen(c.x, c.y, 0, 0);
            const s = {x: pt.x, y: pt.y, w: estW, h: estH};   // chip is screen-fixed: width not zoomed
            let m = (s.x < W * 0.04 || s.y < H * 0.04 || s.x + s.w > W * 0.96 || s.y + s.h > H * 0.96) ? 0.9 : 0;
            return textRectsS.reduce((m2, r) => {
              const ix = Math.min(s.x + s.w, r.x + r.w) - Math.max(s.x, r.x);
              const iy = Math.min(s.y + s.h, r.y + r.h) - Math.max(s.y, r.y);
              return ix > 0 && iy > 0 ? Math.max(m2, (ix * iy) / Math.min(s.w * s.h, r.w * r.h)) : m2;
            }, m);
          };
          let pick = cand[0], pickWorst = worst(pick);
          for (const c of cand) { const w = worst(c); if (w < pickWorst) { pick = c; pickWorst = w; } if (pickWorst <= 0.25) break; }
          const origin = pick.o;
          const sp = toScreen(pick.x, pick.y, estW, estH);
          chip.style.left = clamp(sp.x, W * 0.04, W * 0.96 - estW).toFixed(1) + "px";
          chip.style.top = clamp(sp.y, H * 0.04, H * 0.96 - estH).toFixed(1) + "px";
          sub.fromTo(chip, {scale: 0.6, opacity: 0, transformOrigin: origin},
            {scale: 1, opacity: 1, duration: 0.45, ease: "back.out(2)"}, S.labelT);
          c.ev(S.labelT, "pop", -7, 0.3);
        }
        sub.to(cursor, {opacity: 0, duration: 0.3, ease: "power1.out", immediateRender: false},
          Math.min(dur - 0.05, S.clickRowT + 0.45));
      } else if (cursor && doType) {
        sub.to(cursor, {opacity: 0, duration: 0.3, ease: "power1.out", immediateRender: false},
          Math.min(dur - 0.05, S.typeEnd + 0.4));
      }
      return sub;
    } catch (e) {
      if (window.__messages) window.__messages.push({code: "ui_native_failed", text: String(e && e.message || e)});
      return gsap.timeline();
    }
  };
})();
