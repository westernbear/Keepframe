// shots_ux.js — Interactive UX micro-simulation & inline-UI templates:
//   ux_workflow, ux_search_filter, ux_telemetry, ux_notify_sync, ux_toggle_sentence, ui_interactive.
// Every template is 100% deterministic under window.__seek(f) (including fractional sub-frames),
// registers real DOM control coordinates with KF.actor (c.way / c.shell) before adding transforms,
// and obeys 4% safe-area & >=24px legibility across 16:9, 1:1, and 9:16 canvases.
(function () {
  const KF = window.KF;
  if (!KF) return;
  const {el, esc, U, W, H, PORTRAIT, after, clamp, showAtZero, icon, measureBox} = KF;
  const SQUARE = Math.abs(W - H) < W * 0.12;

  const css = `
.ux-stage{position:absolute;inset:0;padding:6.5% 7%;box-sizing:border-box;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:calc(26px*var(--U))}
.ux-head{display:flex;flex-direction:column;align-items:center;text-align:center;gap:calc(10px*var(--U));max-width:88%}
.ux-kicker{display:inline-flex;align-items:center;gap:calc(10px*var(--U));padding:calc(6px*var(--U)) calc(16px*var(--U));border-radius:999px;
  background:color-mix(in srgb,var(--primary) 16%,var(--surface));border:1px solid color-mix(in srgb,var(--primary) 42%,var(--line));
  color:var(--primary);font-size:calc(23px*var(--U));font-weight:600;letter-spacing:.02em}
.ux-kdot{width:calc(9px*var(--U));height:calc(9px*var(--U));border-radius:50%;background:var(--primary);box-shadow:0 0 calc(10px*var(--U)) var(--primary)}
.ux-title{font-family:var(--fh);font-weight:var(--hw);font-size:calc(54px*var(--U));line-height:1.1;letter-spacing:-.025em;color:var(--fg)}
#stage.portrait .ux-title{font-size:calc(46px*var(--U))}
.ux-sub{font-size:calc(26px*var(--U));color:var(--muted);line-height:1.35;max-width:86%}
.ux-shell{position:relative;width:min(calc(1320px*var(--U)),86vw);border-radius:calc(22px*var(--U));background:var(--surface);color:var(--ink);
  border:1px solid color-mix(in srgb,var(--primary) 26%,var(--line));
  box-shadow:inset 0 1.5px 0 rgba(255,255,255,.22),inset 0 -1px 0 rgba(0,0,0,.28),0 calc(44px*var(--U)) calc(108px*var(--U)) rgba(0,0,0,.46),0 0 calc(68px*var(--U)) color-mix(in srgb,var(--primary) 16%,transparent);
  padding:calc(26px*var(--U)) calc(30px*var(--U));box-sizing:border-box;overflow:hidden;will-change:transform,opacity;transform-style:preserve-3d}
.ux-shell::after{content:"";position:absolute;top:-30%;bottom:-30%;left:-35%;width:36%;pointer-events:none;mix-blend-mode:screen;
  background:linear-gradient(105deg,transparent 0%,rgba(255,255,255,.05) 36%,rgba(255,255,255,.18) 50%,rgba(255,255,255,.05) 64%,transparent 100%);
  transform:skewX(-16deg) translateX(var(--sheen-x,-140%))}
#stage.portrait .ux-shell{width:88vw;padding:calc(24px*var(--U)) calc(24px*var(--U))}
.ux-bar{display:flex;align-items:center;justify-content:space-between;gap:calc(16px*var(--U));padding-bottom:calc(18px*var(--U));border-bottom:1px solid var(--line)}
.ux-dots{display:flex;align-items:center;gap:calc(8px*var(--U))}
.ux-wdot{width:calc(11px*var(--U));height:calc(11px*var(--U));border-radius:50%;background:var(--line)}
.ux-ws{font-size:calc(23px*var(--U));font-weight:600;color:var(--muted);margin-left:calc(8px*var(--U));white-space:nowrap}
.ux-actions{display:flex;align-items:center;gap:calc(14px*var(--U))}
.ux-status{display:inline-flex;align-items:center;gap:calc(9px*var(--U));padding:calc(8px*var(--U)) calc(16px*var(--U));border-radius:999px;
  font-size:calc(23px*var(--U));font-weight:600;background:rgba(245,165,36,.15);color:#f5a524;border:1px solid rgba(245,165,36,.4);white-space:nowrap}
.ux-status.is-ok{background:rgba(34,197,94,.16);color:#22c55e;border-color:rgba(34,197,94,.45)}
.ux-sdot{width:calc(9px*var(--U));height:calc(9px*var(--U));border-radius:50%;background:currentColor}
.ux-btn{display:inline-flex;align-items:center;gap:calc(10px*var(--U));padding:calc(11px*var(--U)) calc(22px*var(--U));border-radius:calc(12px*var(--U));
  background:var(--brand);color:#fff;font-family:var(--fh);font-weight:600;font-size:calc(24px*var(--U));
  box-shadow:0 calc(10px*var(--U)) calc(24px*var(--U)) color-mix(in srgb,var(--brand) 38%,transparent);white-space:nowrap;will-change:transform}
.ux-btn svg{width:calc(22px*var(--U));height:calc(22px*var(--U))}
.ux-rail{height:calc(6px*var(--U));border-radius:99px;background:var(--line);margin:calc(18px*var(--U)) 0;overflow:hidden}
.ux-rail-fill{height:100%;width:100%;background:linear-gradient(90deg,var(--primary),var(--accent));transform-origin:0 50%;transform:scaleX(0)}
.ux-steps{display:flex;flex-direction:column;gap:calc(12px*var(--U))}
.ux-step{display:flex;align-items:center;justify-content:space-between;gap:calc(16px*var(--U));padding:calc(14px*var(--U)) calc(18px*var(--U));
  border-radius:calc(14px*var(--U));background:color-mix(in srgb,var(--fg) 4%,transparent);border:1px solid var(--line);will-change:transform,opacity}
.ux-step.is-done{border-color:color-mix(in srgb,var(--primary) 55%,var(--line));background:color-mix(in srgb,var(--primary) 10%,transparent)}
.ux-step-l{display:flex;align-items:center;gap:calc(14px*var(--U));min-width:0}
.ux-check{width:calc(32px*var(--U));height:calc(32px*var(--U));border-radius:50%;display:flex;align-items:center;justify-content:center;
  background:var(--line);color:var(--muted);flex:none}
.ux-step.is-done .ux-check{background:#22c55e;color:#fff}
.ux-check svg{width:60%;height:60%}
.ux-stitle{font-family:var(--fh);font-weight:600;font-size:calc(26px*var(--U));color:var(--fg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ux-smeta{font-size:calc(23px*var(--U));color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:42%}
#stage.portrait .ux-smeta{display:none}
.ux-foot{display:flex;align-items:center;justify-content:space-between;gap:calc(16px*var(--U));margin-top:calc(18px*var(--U))}
.ux-toast{display:inline-flex;align-items:center;gap:calc(12px*var(--U));padding:calc(12px*var(--U)) calc(20px*var(--U));border-radius:calc(14px*var(--U));
  background:color-mix(in srgb,#22c55e 14%,var(--surface));border:1px solid rgba(34,197,94,.45);font-size:calc(24px*var(--U));font-weight:600;color:var(--fg);
  max-width:72%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ux-metric-pill{font-family:var(--fh);font-weight:700;font-size:calc(30px*var(--U));color:var(--primary);font-variant-numeric:tabular-nums;white-space:nowrap}

/* Search + Filter + FLIP rows */
.ux-sbar{display:flex;align-items:center;gap:calc(14px*var(--U));padding:calc(14px*var(--U)) calc(18px*var(--U));border-radius:calc(14px*var(--U));
  background:color-mix(in srgb,var(--fg) 5%,transparent);border:1.5px solid var(--line)}
.ux-sbar.is-focus{border-color:var(--primary);box-shadow:0 0 calc(24px*var(--U)) color-mix(in srgb,var(--primary) 24%,transparent)}
.ux-sico{width:calc(28px*var(--U));height:calc(28px*var(--U));color:var(--primary);flex:none}
.ux-sfield{flex:1;font-size:calc(28px*var(--U));color:var(--fg);white-space:nowrap;overflow:hidden;display:flex;align-items:center}
.ux-sph{color:var(--muted)}
.ux-kbd{padding:calc(4px*var(--U)) calc(10px*var(--U));border-radius:calc(8px*var(--U));background:var(--line);color:var(--muted);font-size:calc(18px*var(--U));font-family:ui-monospace,monospace}
.ux-chips{display:flex;align-items:center;gap:calc(12px*var(--U));margin:calc(16px*var(--U)) 0;flex-wrap:wrap}
.ux-chip{padding:calc(8px*var(--U)) calc(18px*var(--U));border-radius:999px;font-size:calc(23px*var(--U));font-weight:600;
  background:color-mix(in srgb,var(--fg) 5%,transparent);border:1px solid var(--line);color:var(--muted);white-space:nowrap}
.ux-chip.is-on{background:var(--primary);border-color:var(--primary);color:#fff;box-shadow:0 calc(8px*var(--U)) calc(20px*var(--U)) color-mix(in srgb,var(--primary) 36%,transparent)}
.ux-rlist{position:relative;width:100%}
.ux-rrow{position:absolute;left:0;right:0;top:0;height:calc(68px*var(--U));display:flex;align-items:center;justify-content:space-between;gap:calc(16px*var(--U));
  padding:0 calc(18px*var(--U));border-radius:calc(14px*var(--U));background:color-mix(in srgb,var(--fg) 4%,transparent);border:1px solid var(--line);
  box-sizing:border-box;will-change:transform,opacity}
.ux-rrow.is-top{border-color:var(--primary);background:color-mix(in srgb,var(--primary) 12%,var(--surface))}
.ux-rtitle{font-family:var(--fh);font-weight:600;font-size:calc(26px*var(--U));color:var(--fg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ux-rright{display:flex;align-items:center;gap:calc(14px*var(--U));flex:none}
.ux-rbar{width:calc(110px*var(--U));height:calc(8px*var(--U));border-radius:99px;background:var(--line);overflow:hidden}
.ux-rfill{height:100%;width:100%;background:var(--primary);transform-origin:0 50%}

/* Telemetry chart & waterfall */
.ux-thead{display:flex;align-items:baseline;justify-content:space-between;gap:calc(16px*var(--U));margin-bottom:calc(16px*var(--U));flex-wrap:wrap}
.ux-tkpi{font-family:var(--fh);font-weight:800;font-size:calc(58px*var(--U));color:var(--primary);letter-spacing:-.03em;font-variant-numeric:tabular-nums;line-height:1}
.ux-chart{position:relative;width:100%;height:calc(240px*var(--U));border-radius:calc(16px*var(--U));background:color-mix(in srgb,var(--fg) 3%,transparent);
  border:1px solid var(--line);overflow:hidden;box-sizing:border-box;padding:calc(18px*var(--U))}
.ux-wf{display:flex;flex-direction:column;justify-content:space-around;height:100%;gap:calc(10px*var(--U))}
.ux-wf-row{display:flex;align-items:center;gap:calc(14px*var(--U))}
.ux-wf-lbl{width:28%;font-size:calc(23px*var(--U));font-weight:600;color:var(--fg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ux-wf-track{flex:1;height:calc(24px*var(--U));border-radius:99px;background:var(--line);position:relative;overflow:hidden}
.ux-wf-span{position:absolute;top:0;bottom:0;border-radius:99px;background:linear-gradient(90deg,var(--primary),var(--accent));transform-origin:0 50%}
.ux-xhair{position:absolute;top:0;bottom:0;width:calc(2px*var(--U));background:var(--primary);box-shadow:0 0 calc(12px*var(--U)) var(--primary);pointer-events:none;opacity:0}
.ux-tip{position:absolute;top:calc(14px*var(--U));padding:calc(8px*var(--U)) calc(16px*var(--U));border-radius:999px;background:var(--fg);color:var(--bg);
  font-size:calc(23px*var(--U));font-weight:700;white-space:nowrap;box-shadow:0 calc(10px*var(--U)) calc(26px*var(--U)) rgba(0,0,0,.35);opacity:0}

/* Notify & multi-channel sync */
.ux-nflow{position:relative;width:min(calc(1340px*var(--U)),86vw);display:flex;align-items:center;justify-content:space-between;gap:calc(48px*var(--U))}
#stage.portrait .ux-nflow{flex-direction:column;width:86vw;gap:calc(36px*var(--U))}
.ux-nsrc{flex:0 0 38%;padding:calc(26px*var(--U));border-radius:calc(20px*var(--U));background:var(--surface);border:1px solid var(--line);
  box-shadow:0 calc(30px*var(--U)) calc(70px*var(--U)) rgba(0,0,0,.35);display:flex;flex-direction:column;gap:calc(16px*var(--U));z-index:3}
#stage.portrait .ux-nsrc{flex:none;width:100%;box-sizing:border-box}
.ux-ndest{flex:0 0 52%;display:flex;flex-direction:column;gap:calc(14px*var(--U));z-index:3}
#stage.portrait .ux-ndest{flex:none;width:100%}
.ux-ncard{display:flex;align-items:center;gap:calc(16px*var(--U));padding:calc(16px*var(--U)) calc(20px*var(--U));border-radius:calc(16px*var(--U));
  background:var(--surface);border:1px solid var(--line);box-shadow:0 calc(20px*var(--U)) calc(48px*var(--U)) rgba(0,0,0,.3);will-change:transform,opacity}
.ux-ncard.is-lit{border-color:color-mix(in srgb,var(--primary) 55%,var(--line))}
.ux-nico{width:calc(46px*var(--U));height:calc(46px*var(--U));border-radius:calc(13px*var(--U));background:var(--primary);color:#fff;
  display:flex;align-items:center;justify-content:center;flex:none}
.ux-nico svg{width:56%;height:56%}
.ux-ntxt{display:flex;flex-direction:column;min-width:0;flex:1}
.ux-nchan{font-family:var(--fh);font-weight:700;font-size:calc(26px*var(--U));color:var(--fg)}
.ux-nbody{font-size:calc(23px*var(--U));color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ux-nsvg{position:absolute;inset:0;width:100%;height:100%;z-index:1;pointer-events:none;overflow:visible}

/* Inline interactive toggle / segmented sentence */
.ux-tline{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:calc(24px*var(--U));max-width:88%;text-align:center}
#stage.portrait .ux-tline{flex-direction:column;gap:calc(20px*var(--U))}
.ux-tword{font-family:var(--fh);font-weight:var(--hw);font-size:calc(88px*var(--U));letter-spacing:-.03em;line-height:1.06;color:var(--fg)}
#stage.portrait .ux-tword{font-size:calc(68px*var(--U))}
.ux-tword.is-tail{opacity:.42;color:var(--fg)}
.ux-tword.is-tail.is-on{opacity:1;color:var(--primary)}
.ux-switch{position:relative;width:calc(154px*var(--U));height:calc(82px*var(--U));border-radius:999px;background:var(--line);
  border:2px solid color-mix(in srgb,var(--fg) 18%,transparent);box-sizing:border-box;padding:calc(7px*var(--U));
  box-shadow:inset 0 calc(4px*var(--U)) calc(10px*var(--U)) rgba(0,0,0,.35);flex:none}
.ux-switch.is-on{background:var(--primary);border-color:var(--primary);box-shadow:0 0 calc(44px*var(--U)) color-mix(in srgb,var(--primary) 52%,transparent)}
.ux-knob{width:calc(64px*var(--U));height:calc(64px*var(--U));border-radius:50%;background:#fff;
  box-shadow:0 calc(6px*var(--U)) calc(16px*var(--U)) rgba(0,0,0,.36)}
.ux-seg{display:inline-flex;align-items:center;gap:calc(8px*var(--U));padding:calc(8px*var(--U));border-radius:calc(18px*var(--U));
  background:var(--surface);border:1.5px solid var(--line)}
.ux-seg-it{padding:calc(12px*var(--U)) calc(22px*var(--U));border-radius:calc(12px*var(--U));font-family:var(--fh);font-weight:600;
  font-size:calc(28px*var(--U));color:var(--muted);white-space:nowrap}
.ux-seg-it.is-on{background:var(--primary);color:#fff;box-shadow:0 calc(8px*var(--U)) calc(22px*var(--U)) color-mix(in srgb,var(--primary) 40%,transparent)}

/* Real screenshot semantic hotspot interaction */
.ux-ishot{position:relative;border-radius:calc(20px*var(--U));overflow:visible;background:var(--surface);
  box-shadow:0 0 0 1px var(--line),0 calc(44px*var(--U)) calc(104px*var(--U)) rgba(0,0,0,.46)}
.ux-iview{position:relative;width:100%;height:100%;border-radius:inherit;overflow:hidden}
.ux-iview img{width:100%;height:100%;object-fit:cover;display:block}
.ux-iscrim{position:absolute;inset:0;background:rgba(8,9,12,.48);opacity:0;pointer-events:none}
.ux-iclone{position:absolute;border-radius:calc(14px*var(--U));background-repeat:no-repeat;border:calc(2.5px*var(--U)) solid var(--primary);
  box-shadow:0 0 calc(38px*var(--U)) color-mix(in srgb,var(--primary) 48%,transparent),0 calc(26px*var(--U)) calc(56px*var(--U)) rgba(0,0,0,.5);
  opacity:0;will-change:transform,opacity}
.ux-ipop{position:absolute;z-index:6;display:flex;align-items:center;gap:calc(12px*var(--U));padding:calc(12px*var(--U)) calc(22px*var(--U));
  border-radius:999px;background:var(--fg);color:var(--bg);font-family:var(--fh);font-weight:700;font-size:calc(25px*var(--U));
  box-shadow:0 calc(16px*var(--U)) calc(40px*var(--U)) rgba(0,0,0,.42);white-space:nowrap;opacity:0}
.ux-ipop-dot{width:calc(12px*var(--U));height:calc(12px*var(--U));border-radius:50%;background:#22c55e;flex:none}
`;
  const styleEl = document.createElement("style");
  styleEl.textContent = css;
  document.head.appendChild(styleEl);

  // 1. ux_workflow: Trigger -> Progress sweep -> Sequential step checks -> Status morph + Confirmation toast
  KF.SHOTS.ux_workflow = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.2, c.dur || 3.2);
    const cam = el("div", "cam ux-stage", root);

    const head = el("div", "ux-head", cam);
    el("div", "ux-title", head, esc(p.title || ""));
    if (p.body && !SQUARE) el("div", "ux-sub", head, esc(p.body));

    const shell = el("div", "ux-shell", cam);
    const bar = el("div", "ux-bar", shell);
    const dots = el("div", "ux-dots", bar);
    for (let i = 0; i < 3; i++) el("i", "ux-wdot", dots);
    el("span", "ux-ws", dots, esc(p.workspace || (KF.B.product && KF.B.product.name) || ""));

    const actions = el("div", "ux-actions", bar);
    const statusEl = el("div", "ux-status", actions);
    el("i", "ux-sdot", statusEl);
    const statusTxt = el("span", "", statusEl, esc(p.status_before || "Ready"));
    const btn = el("div", "ux-btn", actions, `${icon("bolt")}<span>${esc(p.trigger || p.title || "Run")}</span>`);

    const rail = el("div", "ux-rail", shell);
    const railFill = el("div", "ux-rail-fill", rail);

    const stepsWrap = el("div", "ux-steps", shell);
    const rawSteps = Array.isArray(p.steps) && p.steps.length ? p.steps.slice(0, PORTRAIT ? 2 : 3) : [{title: p.title || "", meta: ""}];
    const stepEls = rawSteps.map(st => {
      const row = el("div", "ux-step", stepsWrap);
      const left = el("div", "ux-step-l", row);
      el("div", "ux-check", left, icon("check"));
      el("div", "ux-stitle", left, esc(st.title || ""));
      if (st.meta) el("div", "ux-smeta", row, esc(st.meta));
      return row;
    });

    const foot = el("div", "ux-foot", shell);
    const toast = el("div", "ux-toast", foot, `<span class="ux-sdot" style="color:#22c55e"></span><span>${esc(p.toast || p.body || p.title || "")}</span>`);
    let metricEl = null;
    const mSpec = p.metric || null;
    if (mSpec && mSpec.value != null) {
      metricEl = el("div", "ux-metric-pill", foot, "");
    }

    // Measure before adding transforms
    c.shell(shell);
    const tClick = clamp(dur * 0.34, 0.48, 1.15);
    const tDone = Math.min(dur - 0.30, tClick + 0.46);
    c.way({node: btn, t: tClick, action: "click", cursor: "hand"});
    if (dur - tDone > 0.45) {
      c.way({node: toast, t: Math.min(dur - 0.16, tDone + 0.38), action: "hover", cursor: "hand"});
    }

    sub.fromTo(head, {opacity: 0, y: 20 * U}, {opacity: 1, y: 0, duration: 0.48, ease: "kfOut"}, 0.02);
    sub.fromTo(shell, {opacity: 0, y: 36 * U, scale: 0.955, rotationX: 7}, {opacity: 1, y: 0, scale: 1, rotationX: 0, duration: 0.58, ease: "kfOut"}, 0.06);
    sub.fromTo(shell, {"--sheen-x": "-140%"}, {"--sheen-x": "420%", duration: 1.05, ease: "power2.inOut"}, 0.22);
    stepEls.forEach((row, i) => {
      sub.fromTo(row, {opacity: 0, x: -18 * U}, {opacity: 1, x: 0, duration: 0.40, ease: "kfOut"}, 0.16 + i * 0.08);
    });
    c.ev(0.06, "swoosh", -6);

    // Click reaction & state progression
    sub.to(btn, {scale: 0.94, duration: 0.07, yoyo: true, repeat: 1, ease: "power2.inOut", immediateRender: false}, tClick);
    sub.fromTo(railFill, {scaleX: 0}, {scaleX: 1, duration: Math.max(0.22, tDone - tClick), ease: "kfInOut"}, tClick + 0.03);
    const prog = {v: 0};
    sub.fromTo(prog, {v: 0}, {v: 1, duration: Math.max(0.22, tDone - tClick), ease: "none"}, tClick + 0.03);
    sub.fromTo(toast, {opacity: 0, y: 14 * U, scale: 0.95}, {opacity: 1, y: 0, scale: 1, duration: 0.38, ease: "back.out(1.6)"}, tDone);
    c.ev(tDone, "pop", -6, 0.2);

    let mst = null, dec = 0;
    if (metricEl && mSpec) {
      mst = {v: 0};
      dec = String(mSpec.value).includes(".") ? 1 : 0;
      sub.fromTo(mst, {v: 0}, {v: +mSpec.value, duration: 0.65, ease: "expo.out"}, tClick + 0.08);
      sub.fromTo(metricEl, {opacity: 0, scale: 0.85}, {opacity: 1, scale: 1, duration: 0.40, ease: "back.out(1.6)"}, tClick + 0.12);
    }
    stepEls.forEach((_, i) => {
      c.ev(tClick + 0.12 + i * 0.11, "tick", -12, 0.1 * i);
    });

    const beforeStr = String(p.status_before || "Ready");
    const afterStr = String(p.status_after || "Active");
    after.push(() => {
      const done = prog.v >= 0.92;
      statusEl.classList.toggle("is-ok", done);
      statusTxt.textContent = done ? afterStr : beforeStr;
      stepEls.forEach((row, i) => {
        const thr = (i + 1) / (stepEls.length + 0.2);
        row.classList.toggle("is-done", prog.v >= thr);
      });
      if (metricEl && mst && mSpec) {
        metricEl.textContent = mst.v.toFixed(dec) + (mSpec.suffix || "");
      }
    });

    KF.drift(sub, cam, dur, 0.015, 0.35);
    return sub;
  };

  // 2. ux_search_filter: Command bar typing -> Cursor clicks filter chip -> Rows FLIP-reorder vertically
  KF.SHOTS.ux_search_filter = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.4, c.dur || 3.4);
    const cam = el("div", "cam ux-stage", root);

    const head = el("div", "ux-head", cam);
    el("div", "ux-title", head, esc(p.title || ""));

    const shell = el("div", "ux-shell", cam);
    const sbar = el("div", "ux-sbar", shell);
    el("div", "ux-sico", sbar, icon("search"));
    const sfield = el("div", "ux-sfield", sbar);
    const qSpan = el("span", "", sfield, "");
    const phSpan = el("span", "ux-sph", sfield, esc(p.placeholder || "Search..."));
    const caret = el("i", "caret", sfield);
    el("span", "ux-kbd ux-chrome", sbar, "⌘K");

    const chipsWrap = el("div", "ux-chips", shell);
    const chips = (Array.isArray(p.chips) && p.chips.length ? p.chips : [p.title || "All", "Filter"]).slice(0, 3);
    const chipEls = chips.map((ch, i) => el("div", "ux-chip" + (i === 0 ? " is-on" : ""), chipsWrap, esc(ch)));
    const targetChipIdx = chipEls.length > 1 ? 1 : 0;

    const rawRows = (Array.isArray(p.rows) && p.rows.length ? p.rows : [{title: p.title || "", bar: 0.94}]).slice(0, 3);
    while (rawRows.length < 2) rawRows.push({title: p.body || p.title || "", bar: 0.78});
    const rowH = 68 * U, rowGap = 12 * U, stride = rowH + rowGap;
    const rlist = el("div", "ux-rlist", shell);
    rlist.style.height = (rawRows.length * stride - rowGap) + "px";

    // Initial order puts row 0 at the bottom so clicking the filter visibly promotes it to #1!
    const initSlot = idx => (idx === 0 ? rawRows.length - 1 : idx - 1);
    const rowObjs = rawRows.map((rw, i) => {
      const node = el("div", "ux-rrow", rlist);
      el("div", "ux-rtitle", node, esc(rw.title || ""));
      const right = el("div", "ux-rright", node);
      const barBox = el("div", "ux-rbar", right);
      const fill = el("div", "ux-rfill", barBox);
      const y0 = initSlot(i) * stride;
      gsap.set(node, {y: y0});
      gsap.set(fill, {scaleX: 0.35 + 0.1 * i});
      return {node, fill, targetBar: clamp(+rw.bar || 0.9, 0.45, 0.98), y0, y1: i * stride};
    });

    // Measure resting coordinates before transforms
    c.shell(shell);
    const query = String(p.query || p.title || "");
    const tType0 = 0.22;
    const typeDur = clamp(query.length * 0.032, 0.28, dur * 0.28);
    const tFilter = clamp(tType0 + typeDur + 0.28, 0.68, dur - 0.55);
    c.way({node: sfield, rx: 0.16, ry: 0.5, t: tType0, action: "click", cursor: "arrow"});
    c.way({node: chipEls[targetChipIdx], t: tFilter, action: "click", cursor: "hand"});
    const rlistBox = measureBox(rlist);
    if (rlistBox && dur - tFilter > 0.52) {
      const topBox = {x: rlistBox.x, y: rlistBox.y, w: rlistBox.w, h: rowH, r: 14 * U};
      c.way({x: topBox.x + topBox.w * 0.46, y: topBox.y + rowH * 0.5, t: Math.min(dur - 0.16, tFilter + 0.44), action: "hover", cursor: "hand", box: topBox});
    }

    sub.fromTo(head, {opacity: 0, y: 18 * U}, {opacity: 1, y: 0, duration: 0.45, ease: "kfOut"}, 0.02);
    sub.fromTo(shell, {opacity: 0, y: 32 * U, scale: 0.96}, {opacity: 1, y: 0, scale: 1, duration: 0.52, ease: "kfOut"}, 0.05);
    c.ev(0.05, "swoosh", -6);

    const qState = {n: 0, filtered: 0};
    sub.fromTo(qState, {n: 0}, {n: query.length, duration: typeDur, ease: "none"}, tType0);
    for (let k = 0; k < query.length; k += 4) c.ev(tType0 + (k / Math.max(1, query.length)) * typeDur, "type", -12, -0.1);

    // Filter click -> FLIP row reorder (non-hero rows dip opacity to 0.42 mid-swap so no QC text overlap occurs)
    sub.fromTo(qState, {filtered: 0}, {filtered: 1, duration: 0.02, ease: "none"}, tFilter);
    sub.to(chipEls[targetChipIdx], {scale: 0.92, duration: 0.07, yoyo: true, repeat: 1, immediateRender: false}, tFilter);
    rowObjs.forEach((ro, i) => {
      sub.to(ro.node, {y: ro.y1, duration: 0.42, ease: "kfInOut", immediateRender: false}, tFilter + 0.02);
      if (i > 0) {
        sub.to(ro.node, {opacity: 0.40, duration: 0.16, ease: "power1.in", immediateRender: false}, tFilter + 0.02);
        sub.to(ro.node, {opacity: 1, duration: 0.22, ease: "power1.out", immediateRender: false}, tFilter + 0.20);
      }
      sub.to(ro.fill, {scaleX: ro.targetBar, duration: 0.48, ease: "kfOut", immediateRender: false}, tFilter + 0.08);
    });
    c.ev(tFilter + 0.16, "pop", -7, 0.15);

    after.push(() => {
      const k = Math.round(qState.n);
      qSpan.textContent = query.slice(0, k);
      phSpan.style.display = k > 0 ? "none" : "";
      sbar.classList.toggle("is-focus", k > 0 && qState.filtered < 0.5);
      caret.style.opacity = k < query.length ? "1" : "0";
      const isF = qState.filtered >= 0.5;
      chipEls[targetChipIdx].classList.toggle("is-on", isF);
      rowObjs[0].node.classList.toggle("is-top", isF);
    });

    KF.drift(sub, cam, dur, 0.014, 0.35);
    return sub;
  };

  // 3. ux_telemetry: Live SVG performance curve or distributed trace waterfall + cursor scrubbing crosshair
  KF.SHOTS.ux_telemetry = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.2, c.dur || 3.2);
    const cam = el("div", "cam ux-stage", root);

    const shell = el("div", "ux-shell", cam);
    const thead = el("div", "ux-thead", shell);
    const tleft = el("div", "", thead);
    el("div", "ux-title", tleft, esc(p.title || ""));
    if (p.body) el("div", "ux-sub", tleft, esc(p.body));

    const mSpec = p.metric || null;
    const kpiEl = el("div", "ux-tkpi", thead, mSpec ? "" : esc(p.live_badge || "LIVE"));

    const chart = el("div", "ux-chart", shell);
    const isWf = p.chart_mode === "waterfall";
    const spans = (Array.isArray(p.spans) && p.spans.length ? p.spans : [{label: p.title || "Span", fill: 0.82, offset: 0}]).slice(0, 3);

    if (isWf) {
      const wf = el("div", "ux-wf", chart);
      spans.forEach((sp, i) => {
        const row = el("div", "ux-wf-row", wf);
        el("div", "ux-wf-lbl", row, esc(sp.label || ""));
        const trk = el("div", "ux-wf-track", row);
        const bar = el("div", "ux-wf-span", trk);
        const off = clamp(+sp.offset || 0, 0, 0.45) * 100;
        const wPct = clamp(+sp.fill || 0.72, 0.25, 0.95 - off / 100) * 100;
        Object.assign(bar.style, {left: off.toFixed(1) + "%", width: wPct.toFixed(1) + "%"});
        sub.fromTo(bar, {scaleX: 0}, {scaleX: 1, duration: 0.55, ease: "kfOut"}, 0.18 + i * 0.11);
      });
    } else {
      const cw = 1000, ch = 220;
      chart.innerHTML = `<svg viewBox="0 0 ${cw} ${ch}" width="100%" height="100%" preserveAspectRatio="none">` +
        `<defs><linearGradient id="uxGrad_${c.t0.toFixed(2).replace('.','_')}" x1="0" y1="0" x2="0" y2="1">` +
        `<stop offset="0%" stop-color="var(--primary)" stop-opacity="0.38"/><stop offset="100%" stop-color="var(--primary)" stop-opacity="0.0"/></linearGradient></defs>` +
        `<path class="ux-area" d="M 0 185 C 180 175, 290 125, 470 130 C 640 135, 740 46, 1000 34 L 1000 220 L 0 220 Z" fill="url(#uxGrad_${c.t0.toFixed(2).replace('.','_')})" opacity="0"/>` +
        `<path class="ux-curve" d="M 0 185 C 180 175, 290 125, 470 130 C 640 135, 740 46, 1000 34" fill="none" stroke="var(--primary)" stroke-width="6" stroke-linecap="round"/></svg>`;
      const curve = chart.querySelector(".ux-curve");
      const area = chart.querySelector(".ux-area");
      const len = 1160;
      curve.style.strokeDasharray = String(len);
      curve.style.strokeDashoffset = String(len);
      sub.to(curve, {strokeDashoffset: 0, duration: 0.85, ease: "kfOut", immediateRender: false}, 0.14);
      sub.to(area, {opacity: 1, duration: 0.65, ease: "power2.out", immediateRender: false}, 0.35);
    }

    const xhair = el("div", "ux-xhair", chart);
    const tipLabel = spans[0] && spans[0].label ? spans[0].label : (p.title || "");
    const tip = el("div", "ux-tip", chart, esc(tipLabel));

    // Measure before transforms
    c.shell(shell);
    const cb = measureBox(chart);
    const tScrub0 = clamp(dur * 0.26, 0.32, 0.65);
    const tScrub1 = clamp(dur * 0.72, tScrub0 + 0.38, dur - 0.20);
    if (cb) {
      c.way({x: cb.x + cb.w * 0.24, y: cb.y + cb.h * 0.56, t: tScrub0, action: "hover", cursor: "arrow"});
      c.way({x: cb.x + cb.w * 0.74, y: cb.y + cb.h * 0.38, t: tScrub1, action: "click", cursor: "hand",
        box: {x: cb.x + cb.w * 0.56, y: cb.y + cb.h * 0.14, w: cb.w * 0.38, h: cb.h * 0.56, r: 14 * U}});
    }

    sub.fromTo(shell, {opacity: 0, y: 30 * U, scale: 0.96}, {opacity: 1, y: 0, scale: 1, duration: 0.52, ease: "kfOut"}, 0.04);
    c.ev(0.05, "swoosh", -6);

    const scrub = {u: 0.22};
    sub.fromTo(scrub, {u: 0.22}, {u: 0.74, duration: Math.max(0.25, tScrub1 - tScrub0), ease: "sine.inOut"}, tScrub0);
    sub.fromTo([xhair, tip], {opacity: 0}, {opacity: 1, duration: 0.28, ease: "power2.out"}, tScrub0);
    c.ev(tScrub0 + 0.18, "tick", -12);

    let mst = null, dec = 0;
    if (mSpec && mSpec.value != null) {
      mst = {v: 0};
      dec = String(mSpec.value).includes(".") ? 1 : 0;
      sub.fromTo(mst, {v: 0}, {v: +mSpec.value, duration: 0.95, ease: "expo.out"}, 0.12);
    }

    after.push(() => {
      const cwPx = chart.clientWidth || 800;
      const xPx = cwPx * scrub.u;
      xhair.style.left = xPx.toFixed(1) + "px";
      const tipW = tip.offsetWidth || 160 * U;
      tip.style.left = clamp(xPx - tipW * 0.5, 14 * U, Math.max(16 * U, cwPx - tipW - 14 * U)).toFixed(1) + "px";
      if (mst && mSpec) {
        kpiEl.textContent = mst.v.toFixed(dec) + (mSpec.suffix || "");
      }
    });

    KF.drift(sub, cam, dur, 0.014, 0.35);
    return sub;
  };

  // 4. ux_notify_sync: Trigger card -> Animated SVG signal conduits -> Stacked notification cards
  KF.SHOTS.ux_notify_sync = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.3, c.dur || 3.2);
    const cam = el("div", "cam ux-stage", root);

    const flow = el("div", "ux-nflow", cam);
    const svgWrap = el("div", "ux-nsvg", flow);

    const src = el("div", "ux-nsrc", flow);
    el("div", "ux-kicker", src, `<span class="ux-kdot"></span><span>${esc(p.workspace || (KF.B.product && KF.B.product.name) || "Live")}</span>`);
    el("div", "ux-stitle", src, esc(p.title || ""));
    if (p.body && !PORTRAIT) el("div", "ux-sub", src, esc(p.body));
    const trigBtn = el("div", "ux-btn", src, `${icon("bell")}<span>${esc(p.trigger || p.title || "Sync")}</span>`);

    const dest = el("div", "ux-ndest", flow);
    const chans = (Array.isArray(p.channels) && p.channels.length ? p.channels : [{channel: "Alert", text: p.body || p.title || "", icon: "bolt"}]).slice(0, PORTRAIT ? 2 : 3);
    const cards = chans.map(ch => {
      const card = el("div", "ux-ncard", dest);
      el("div", "ux-nico", card, icon(ch.icon || "spark"));
      const tbox = el("div", "ux-ntxt", card);
      el("div", "ux-nchan", tbox, esc(ch.channel || ""));
      if (ch.text) el("div", "ux-nbody", tbox, esc(ch.text));
      return card;
    });

    // Build SVG connector curves from actual resting positions inside `flow`
    const fb = measureBox(flow), sb = measureBox(src);
    const paths = [], pulses = [], lens = [];
    if (fb && sb) {
      let svgHtml = `<svg width="100%" height="100%" viewBox="0 0 ${fb.w.toFixed(1)} ${fb.h.toFixed(1)}" preserveAspectRatio="none">`;
      const sx = PORTRAIT ? (sb.x - fb.x + sb.w * 0.5) : (sb.x - fb.x + sb.w);
      const sy = PORTRAIT ? (sb.y - fb.y + sb.h) : (sb.y - fb.y + sb.h * 0.5);
      cards.forEach((card, i) => {
        const cb = measureBox(card);
        if (!cb) return;
        const dx = PORTRAIT ? (cb.x - fb.x + cb.w * 0.5) : (cb.x - fb.x);
        const dy = PORTRAIT ? (cb.y - fb.y) : (cb.y - fb.y + cb.h * 0.5);
        const d = PORTRAIT
          ? `M ${sx.toFixed(1)} ${sy.toFixed(1)} C ${sx.toFixed(1)} ${((sy + dy) * 0.5).toFixed(1)}, ${dx.toFixed(1)} ${((sy + dy) * 0.5).toFixed(1)}, ${dx.toFixed(1)} ${dy.toFixed(1)}`
          : `M ${sx.toFixed(1)} ${sy.toFixed(1)} C ${((sx + dx) * 0.5).toFixed(1)} ${sy.toFixed(1)}, ${((sx + dx) * 0.5).toFixed(1)} ${dy.toFixed(1)}, ${dx.toFixed(1)} ${dy.toFixed(1)}`;
        svgHtml += `<path class="s-net-ghost" d="${d}"/><path class="s-net-line" id="np_${c.t0.toFixed(2).replace('.','_')}_${i}" d="${d}"/><circle class="s-net-dot" r="${(6 * U).toFixed(1)}" cx="0" cy="0" opacity="0"/>`;
      });
      svgHtml += `</svg>`;
      svgWrap.innerHTML = svgHtml;
      svgWrap.querySelectorAll(".s-net-line").forEach((ln, i) => {
        const L = ln.getTotalLength ? ln.getTotalLength() : 200;
        ln.style.strokeDasharray = String(L);
        ln.style.strokeDashoffset = String(L);
        paths.push(ln); lens.push(L);
        pulses.push(svgWrap.querySelectorAll(".s-net-dot")[i]);
      });
    }

    c.shell(flow);
    const tClick = clamp(dur * 0.30, 0.42, 0.95);
    c.way({node: trigBtn, t: tClick, action: "click", cursor: "hand"});
    if (cards[0] && dur - tClick > 0.65) {
      c.way({node: cards[0], t: Math.min(dur - 0.16, tClick + 0.62), action: "hover", cursor: "hand"});
    }

    sub.fromTo(src, {opacity: 0, x: PORTRAIT ? 0 : -28 * U, y: PORTRAIT ? -20 * U : 0}, {opacity: 1, x: 0, y: 0, duration: 0.48, ease: "kfOut"}, 0.04);
    sub.to(trigBtn, {scale: 0.94, duration: 0.07, yoyo: true, repeat: 1, immediateRender: false}, tClick);
    paths.forEach((ln, i) => {
      sub.to(ln, {strokeDashoffset: 0, duration: 0.36, ease: "power2.out", immediateRender: false}, tClick + 0.04 + i * 0.06);
    });
    cards.forEach((card, i) => {
      const tArr = tClick + 0.22 + i * 0.12;
      sub.fromTo(card, {opacity: 0, x: PORTRAIT ? 0 : 28 * U, y: PORTRAIT ? 20 * U : 0, scale: 0.94},
        {opacity: 1, x: 0, y: 0, scale: 1, duration: 0.45, ease: "back.out(1.5)"}, tArr);
      c.ev(tArr, "blip", -8, 0.25);
    });

    const sig = {u: 0};
    sub.fromTo(sig, {u: 0}, {u: 1, duration: 0.55, ease: "power1.inOut"}, tClick + 0.04);
    after.push(() => {
      paths.forEach((ln, i) => {
        const dot = pulses[i];
        if (!dot || !ln.getPointAtLength) return;
        const u = clamp(sig.u * 1.15 - i * 0.08, 0, 1);
        const pt = ln.getPointAtLength(u * lens[i]);
        dot.setAttribute("cx", pt.x.toFixed(1));
        dot.setAttribute("cy", pt.y.toFixed(1));
        dot.setAttribute("opacity", (u > 0.02 && u < 0.98 ? 1 : 0).toFixed(2));
      });
      cards.forEach((card, i) => card.classList.toggle("is-lit", sig.u >= 0.45 + i * 0.15));
    });

    KF.drift(sub, cam, dur, 0.014, 0.35);
    return sub;
  };

  // 5. ux_toggle_sentence: Bold statement with an inline interactive UI toggle or segmented picker
  KF.SHOTS.ux_toggle_sentence = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.1, c.dur || 2.6);
    const cam = el("div", "cam ux-stage", root);

    const isSeg = p.control === "segmented" && Array.isArray(p.tabs) && p.tabs.length >= 2;
    const line = el("div", "ux-tline", cam);
    const leadEl = el("span", "ux-tword", line, esc(KF.cased(p.lead || "")));

    let ctrlEl = null, knobEl = null, segItems = [];
    if (isSeg) {
      ctrlEl = el("div", "ux-seg", line);
      segItems = p.tabs.slice(0, 3).map((tb, i) => el("div", "ux-seg-it" + (i === 0 ? " is-on" : ""), ctrlEl, esc(tb)));
    } else {
      ctrlEl = el("div", "ux-switch", line);
      knobEl = el("div", "ux-knob", ctrlEl);
    }

    const tailEl = el("span", "ux-tword is-tail", line, esc(KF.cased(p.tail || "")));
    const subEl = p.sub ? el("div", "ux-sub", cam, esc(p.sub)) : null;

    // Measure control before transforms so portal_zoom / shared_morph anchors right on the clicked toggle/tab!
    const clickTarget = isSeg ? (segItems[1] || segItems[0]) : ctrlEl;
    const tClick = clamp(dur * 0.46, 0.44, dur - 0.30);
    c.shell(line);
    c.way({node: clickTarget, t: tClick, action: "click", cursor: "hand"});

    sub.fromTo(leadEl, {opacity: 0, y: 26 * U}, {opacity: 1, y: 0, duration: 0.46, ease: "kfOut"}, 0.03);
    sub.fromTo(ctrlEl, {opacity: 0, scale: 0.84}, {opacity: 1, scale: 1, duration: 0.48, ease: "back.out(1.7)"}, 0.10);
    sub.fromTo(tailEl, {opacity: 0, y: 26 * U}, {opacity: 0.42, y: 0, duration: 0.46, ease: "kfOut"}, 0.16);
    c.ev(0.06, "swoosh", -7);

    const st = {on: 0};
    sub.fromTo(st, {on: 0}, {on: 1, duration: 0.02, ease: "none"}, tClick);
    sub.to(ctrlEl, {scale: 0.93, duration: 0.07, yoyo: true, repeat: 1, immediateRender: false}, tClick);
    if (knobEl) {
      sub.fromTo(knobEl, {x: 0}, {x: 72 * U, duration: 0.32, ease: "back.out(1.8)", immediateRender: false}, tClick);
    }
    sub.to(tailEl, {opacity: 1, scale: 1.03, duration: 0.34, ease: "back.out(1.6)", immediateRender: false}, tClick);
    if (subEl) {
      gsap.set(subEl, {opacity: 0, y: 16 * U});
      sub.to(subEl, {opacity: 1, y: 0, duration: 0.42, ease: "kfOut", immediateRender: false}, tClick + 0.08);
    }
    c.ev(tClick + 0.05, "pop", -6);

    after.push(() => {
      const on = st.on >= 0.5;
      tailEl.classList.toggle("is-on", on);
      if (isSeg) {
        segItems.forEach((it, idx) => it.classList.toggle("is-on", on ? idx === 1 : idx === 0));
      } else {
        ctrlEl.classList.toggle("is-on", on);
      }
    });

    KF.drift(sub, cam, dur, 0.015, 0.30);
    return sub;
  };

  // 6. ui_interactive: Real product screenshot with camera push, elevated hotspot press & live status popover
  KF.SHOTS.ui_interactive = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const dur = Math.max(1.2, c.dur || 3.0);
    const shot = (p && p.shot && p.shot.path) ? p.shot : {path: "", w: 16, h: 9};
    const aspect = (shot.w && shot.h) ? shot.w / shot.h : 16 / 9;
    const cam = el("div", "cam ux-stage", root);

    let head = null;
    if (p.title) {
      head = el("div", "ux-head", cam);
      el("div", "ux-title", head, esc(p.title));
    }

    const maxW = W * (PORTRAIT ? 0.86 : 0.72);
    const maxH = H * (head ? (PORTRAIT ? 0.54 : 0.62) : 0.74);
    let pw = maxW, ph = pw / aspect;
    if (ph > maxH) { ph = maxH; pw = ph * aspect; }

    const panel = el("div", "ux-ishot", cam);
    Object.assign(panel.style, {width: pw + "px", height: ph + "px"});
    const view = el("div", "ux-iview", panel);
    if (shot.path) { const img = el("img", "", view); img.src = shot.path; }
    const scrim = el("div", "ux-iscrim", view);

    const fr = Array.isArray(p.focus) && p.focus.length === 4 ? p.focus : [0.28, 0.22, 0.44, 0.34];
    const fx = clamp(+fr[0] || 0.28, 0.03, 0.86), fy = clamp(+fr[1] || 0.22, 0.04, 0.84);
    const fw = clamp(+fr[2] || 0.40, 0.14, 0.96 - fx), fh = clamp(+fr[3] || 0.32, 0.14, 0.96 - fy);

    const clone = el("div", "ux-iclone", panel);
    Object.assign(clone.style, {
      left: (fx * pw) + "px", top: (fy * ph) + "px", width: (fw * pw) + "px", height: (fh * ph) + "px",
      backgroundImage: shot.path ? `url("${shot.path}")` : "none",
      backgroundSize: `${pw}px ${ph}px`, backgroundPosition: `${-fx * pw}px ${-fy * ph}px`,
    });

    const popLabel = String(p.label || p.title || "");
    let pop = null;
    if (popLabel) {
      pop = el("div", "ux-ipop", panel, `<span class="ux-ipop-dot"></span><span>${esc(popLabel)}</span>`);
      const placeAbove = (fy + fh) > 0.72;
      Object.assign(pop.style, {
        left: clamp(fx * pw, 12 * U, Math.max(14 * U, pw - 260 * U)) + "px",
        top: placeAbove ? Math.max(10 * U, fy * ph - 58 * U) + "px" : Math.min(ph - 58 * U, (fy + fh) * ph + 14 * U) + "px",
      });
    }

    // Measure hotspot on stage before transforms
    c.shell(panel);
    const tClick = clamp(dur * 0.46, 0.52, dur - 0.34);
    c.way({node: clone, t: tClick, action: "click", cursor: "hand"});

    if (head) sub.fromTo(head, {opacity: 0, y: 18 * U}, {opacity: 1, y: 0, duration: 0.45, ease: "kfOut"}, 0.02);
    sub.fromTo(panel, {opacity: 0, y: 34 * U, scale: 0.95}, {opacity: 1, y: 0, scale: 1, duration: 0.55, ease: "kfOut"}, 0.05);
    c.ev(0.06, "swoosh", -6);

    // Camera frames the region before click, then hotspot elevates & responds on contact
    sub.to(scrim, {opacity: 1, duration: 0.38, ease: "power2.out", immediateRender: false}, Math.max(0.15, tClick - 0.22));
    sub.fromTo(clone, {opacity: 0, scale: 1}, {opacity: 1, scale: 1.03, duration: 0.24, ease: "power2.out"}, Math.max(0.18, tClick - 0.20));
    sub.to(clone, {scale: 0.98, duration: 0.07, ease: "power2.in", immediateRender: false}, tClick);
    sub.to(clone, {scale: 1.08, duration: 0.36, ease: "back.out(1.7)", immediateRender: false}, tClick + 0.07);
    if (pop) {
      sub.fromTo(pop, {opacity: 0, scale: 0.78, y: 10 * U}, {opacity: 1, scale: 1, y: 0, duration: 0.38, ease: "back.out(1.8)"}, tClick + 0.10);
      c.ev(tClick + 0.10, "pop", -7, 0.2);
    }

    KF.drift(sub, cam, dur, 0.018, 0.35);
    return sub;
  };
})();
