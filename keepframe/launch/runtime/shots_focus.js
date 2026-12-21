// shots_focus.js — ux_focus: ONE large UI control used once (spec 2026-12-21 §3), no window chrome, no rows.
// params: {control:"button"|"search"|"toggle"|"metric"|"toast", label, after, caption, icon, query?, metric?{value,suffix}}
// The control is >= 56% of the short canvas side; the cursor clicks it and it changes state. Entry box = the control
// (c.shell), exit box = the element that carries `after` (c.handoff) so an object_morph leaves from the new state.
// Deterministic under __seek: all text/state is derived in `after` callbacks from tweened numbers.
(function () {
  const KF = window.KF;
  if (!KF) return;
  const {el, esc, U, W, H, PORTRAIT, after, clamp, showAtZero, icon} = KF;

  const css = `
.fx-stage{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:calc(30px*var(--U));padding:7%;box-sizing:border-box}
.fx-control{display:flex;align-items:center;justify-content:center;gap:calc(22px*var(--U));box-sizing:border-box;
  padding:calc(30px*var(--U)) calc(44px*var(--U));border-radius:calc(30px*var(--U));font-family:var(--fh);font-weight:var(--hw);
  font-size:calc(72px*var(--U));line-height:1.12;letter-spacing:-.02em;text-align:center;will-change:transform,opacity}
#stage.portrait .fx-control{font-size:calc(54px*var(--U))}
.fx-btn{background:var(--primary);color:#fff;box-shadow:0 calc(30px*var(--U)) calc(70px*var(--U)) color-mix(in srgb,var(--primary) 40%,transparent)}
.fx-btn.is-on{background:color-mix(in srgb,var(--primary) 78%,#000)}
.fx-field{background:var(--surface);color:var(--fg);border:2px solid color-mix(in srgb,var(--primary) 45%,var(--line));
  box-shadow:0 calc(30px*var(--U)) calc(80px*var(--U)) rgba(0,0,0,.35)}
.fx-field .fx-lbl.is-hint{color:var(--muted)}
.fx-ic{flex:none;width:1.05em;height:1.05em;display:flex}.fx-ic svg{width:100%;height:100%;display:block}
.fx-switch{flex:none;position:relative;width:2.3em;height:1.3em;border-radius:999px;background:var(--line);transition:none}
.fx-switch.is-on{background:var(--primary)}
.fx-knob{position:absolute;top:.15em;left:.15em;width:1em;height:1em;border-radius:50%;background:#fff;box-shadow:0 .08em .2em rgba(0,0,0,.35)}
.fx-num{font-size:2.1em;line-height:1;color:var(--primary);font-variant-numeric:tabular-nums}
.fx-metric{flex-direction:column;gap:calc(8px*var(--U))}
.fx-chip{display:inline-flex;align-items:center;gap:calc(14px*var(--U));padding:calc(16px*var(--U)) calc(30px*var(--U));border-radius:999px;
  background:var(--primary);color:#fff;font-family:var(--fh);font-weight:600;font-size:calc(44px*var(--U));will-change:transform,opacity}
.fx-chip.is-toast{border-radius:calc(22px*var(--U));background:var(--surface);color:var(--fg);border:1.5px solid color-mix(in srgb,var(--primary) 50%,var(--line));
  padding:calc(22px*var(--U)) calc(34px*var(--U))}
.fx-chip.is-toast .fx-ic{color:var(--primary)}
.fx-cap{font-size:calc(32px*var(--U));color:var(--muted);text-align:center;max-width:86%;line-height:1.3}
`;
  const styleEl = document.createElement("style");
  styleEl.textContent = css;
  document.head.appendChild(styleEl);

  const fmt = (v, dec) => v.toFixed(dec);

  KF.SHOTS.ux_focus = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.2, c.dur || 2.4);
    const kind = ["button", "search", "toggle", "metric", "toast"].includes(p.control) ? p.control : "button";
    const cam = el("div", "cam fx-stage", root);
    const m = Math.min(W, H);

    const ctrl = el("div", "fx-control " + (kind === "button" || kind === "toast" ? "fx-btn" : "fx-field") + (kind === "metric" ? " fx-metric" : ""), cam);
    ctrl.style.minWidth = (0.56 * m).toFixed(1) + "px";
    ctrl.style.maxWidth = (W * (PORTRAIT ? 0.86 : 0.8)).toFixed(1) + "px";
    let ic = null, num = null, sw = null, knob = null;
    if (kind !== "metric" && kind !== "toggle") ic = el("span", "fx-ic", ctrl, icon(p.icon || (kind === "search" ? "search" : "bolt")));
    const lbl = el("span", "fx-lbl" + (kind === "search" ? " is-hint" : ""), ctrl, esc(p.label || ""));
    if (kind === "toggle") { sw = el("span", "fx-switch", ctrl); knob = el("span", "fx-knob", sw); }
    if (kind === "metric") num = el("span", "fx-num", ctrl, "0" + esc((p.metric && p.metric.suffix) || ""));

    // Outcome element (carries `after`) for every control but button, whose own label turns into `after`.
    let chip = null;
    if (kind !== "button" && p.after) {
      chip = el("div", "fx-chip" + (kind === "toast" ? " is-toast" : ""), cam);
      el("span", "fx-ic", chip, icon(kind === "toast" ? (p.icon || "bell") : "check"));
      el("span", "", chip, esc(p.after));
    }
    const cap = p.caption ? el("div", "fx-cap", cam, esc(p.caption)) : null;

    // Measure before any transform: entry = control, exit = what holds the new state.
    const tClick = clamp(dur * 0.36, 0.45, dur - 0.7);
    c.shell(ctrl);
    c.way({node: ctrl, t: tClick, action: "click", cursor: "hand"});
    if (c.handoff) c.handoff(chip || ctrl);

    // Arriving through an object_morph: the bridge object IS this control, so it is already in place.
    const morphed = (c.continuity || {}).mode === "object_morph";
    if (!morphed) sub.fromTo(ctrl, {opacity: 0, scale: 0.86, y: 24 * U}, {opacity: 1, scale: 1, y: 0, duration: 0.5, ease: "back.out(1.5)"}, 0.02);
    else sub.fromTo(ctrl, {opacity: 0}, {opacity: 1, duration: 0.001}, Math.max(0, (c.beat0 || 0) - 0.001));   // swap in as the object lands
    if (cap) sub.fromTo(cap, {opacity: 0, y: 14 * U}, {opacity: 1, y: 0, duration: 0.45, ease: "kfOut"}, 0.22);
    c.ev(0.04, "swoosh", -8);
    sub.to(ctrl, {scale: 0.94, duration: 0.08, yoyo: true, repeat: 1, ease: "power2.inOut", immediateRender: false}, tClick);
    c.ev(tClick, "pop", -6);

    const st = {on: 0, typed: 0, count: 0};
    sub.fromTo(st, {on: 0}, {on: 1, duration: 0.02, ease: "none"}, tClick);
    let tOut = tClick + 0.12;
    if (kind === "search") {
      const typeDur = Math.min(0.9, dur * 0.28);
      sub.fromTo(st, {typed: 0}, {typed: 1, duration: typeDur, ease: "none", immediateRender: false}, tClick + 0.05);
      tOut = tClick + 0.05 + typeDur + 0.08;
    } else if (kind === "toggle") {
      sub.fromTo(knob, {x: 0}, {x: () => sw.clientWidth - knob.clientWidth - knob.offsetLeft * 2, duration: 0.3, ease: "back.out(1.8)", immediateRender: false}, tClick);
      tOut = tClick + 0.22;
    } else if (kind === "metric") {
      sub.fromTo(st, {count: 0}, {count: 1, duration: 0.7, ease: "power3.out", immediateRender: false}, tClick);
      tOut = tClick + 0.6;
    }
    tOut = Math.min(tOut, dur - 0.25);
    if (chip) {
      gsap.set(chip, {opacity: 0, y: 22 * U, scale: 0.9});
      sub.to(chip, {opacity: 1, y: 0, scale: 1, duration: 0.36, ease: "back.out(1.7)", immediateRender: false}, tOut);
      c.ev(tOut, "pop", -8);
    }

    const query = String(p.query || p.label || "");
    const val = Number(p.metric && p.metric.value) || 0, dec = (String(val).split(".")[1] || "").length;
    const suffix = (p.metric && p.metric.suffix) || "";
    let lastLbl = null, lastIc = null;
    after.push(() => {
      const on = st.on >= 0.5;
      let text = p.label || "", icName = p.icon || "bolt";
      if (kind === "button" && on) { text = p.after || text; icName = "check"; }
      if (kind === "search" && st.typed > 0) text = query.slice(0, Math.max(1, Math.round(query.length * st.typed)));
      if (text !== lastLbl) { lbl.textContent = text; lastLbl = text; }
      if (ic && icName !== lastIc && kind === "button") { ic.innerHTML = icon(icName); lastIc = icName; }
      lbl.classList.toggle("is-hint", kind === "search" && st.typed <= 0);
      ctrl.classList.toggle("is-on", on);
      if (sw) sw.classList.toggle("is-on", on);
      if (num) num.textContent = fmt(val * st.count, dec) + suffix;
    });

    KF.drift(sub, cam, dur, 0.012, 0.25);
    return sub;
  };
})();
