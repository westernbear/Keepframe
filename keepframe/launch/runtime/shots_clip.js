// Play an approved product recording, not a reconstructed interaction from the reference.
(() => {
  const {W, H, U, PORTRAIT, SHOTS, el, esc, after, clamp, showAtZero} = KF;
  const css = el("style", "", document.head);
  css.textContent = `
.kf-demo{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;
  gap:calc(20px * var(--U));padding:4%;box-sizing:border-box}
.kf-demo-title{font-family:var(--fh);font-weight:var(--hw);font-size:calc(48px * var(--U));line-height:1.12;text-align:center}
.kf-demo-media{position:relative;flex:none;overflow:hidden;border-radius:calc(18px * var(--U));background:var(--surface);
  box-shadow:0 calc(18px * var(--U)) calc(60px * var(--U)) rgba(0,0,0,.21);outline:1px solid var(--line)}
.kf-demo-media img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
.kf-demo-media img[hidden]{display:none}
.kf-demo-caption{font-family:var(--fb);color:var(--fg);font-size:max(12px, calc(36px * var(--U)));line-height:1.15;text-align:center;
  max-width:90%}
`;
  const number = (v, fallback) => typeof v === "number" && Number.isFinite(v) ? v : fallback;

  SHOTS.ui_clip = (root, p, c) => {
    showAtZero(root, c);
    const sub = gsap.timeline();
    const cl = p.clip || {};
    const frames = (Array.isArray(cl.frames) ? cl.frames : []).slice(0, 90);
    const duration = number(cl.duration, 0);
    if (frames.length < 2 || duration <= 0 || !(cl.w > 0 && cl.h > 0)) {
      window.__messages.push({code: "demo_clip_missing", text: "No usable product recording in " + root.id});
      return sub;
    }

    const wrap = el("div", "kf-demo", root);
    if (p.headline) el("div", "kf-demo-title", wrap, esc(p.headline));
    const media = el("div", "kf-demo-media", wrap);
    const aspect = cl.w / cl.h;
    const maxH = H * (p.headline ? 0.70 : 0.79);
    const w = Math.min(W * (PORTRAIT ? 0.92 : 0.88), maxH * aspect);
    media.style.width = w + "px";
    media.style.height = w / aspect + "px";

    const images = frames.map((src, i) => {
      const img = el("img", "", media);
      img.alt = "";
      img.dataset.demoFrame = i;
      img.hidden = i !== 0;
      img.src = src;
      return img;
    });
    const demo = p.demo || {};
    // Clips contain uniformly sampled user frames. A short crop is in source
    // seconds, independent of the reference timeline and safe on reverse seek.
    const begin = clamp(number(demo.in_s, 0), 0, duration);
    const finish = clamp(number(demo.out_s, duration), begin, duration);
    const declared = number(demo.outcome_at_s, null);
    const times = Array.isArray(cl.frame_times_s) ? cl.frame_times_s.slice(0, frames.length) : [];
    const timed = times.length === frames.length
      && times.every((x, i) => Number.isFinite(x) && (!i || x > times[i - 1]));
    const sampledOutcome = declared !== null && timed ? times.find(t => t >= declared - 1e-6 && t <= finish) : undefined;
    const outcomeAt = clamp(number(sampledOutcome, declared ?? finish), begin, finish);
    const indexAt = sec => {
      if (!timed) return clamp(Math.floor(sec / duration * frames.length), 0, frames.length - 1);
      let lo = 0, hi = times.length;
      while (lo < hi) {
        const mid = (lo + hi) >>> 1;
        if (times[mid] <= sec + 1e-6) lo = mid + 1;
        else hi = mid;
      }
      return Math.max(0, lo - 1);
    };
    const outro = clamp(number(demo.end_hold_s, 0.25), 0, Math.min(2, Math.max(0, c.dur - 0.30)));
    const play = Math.max(0.03, Math.min(finish - begin, c.dur - outro));
    const playback = {sec: begin};
    let shown = 0;
    const caption = (p.label || demo.action || demo.outcome) ? el("div", "kf-demo-caption", wrap) : null;
    sub.fromTo(playback, {sec: begin}, {sec: finish, duration: play, ease: "none"}, 0);
    sub.set({}, {}, c.dur);
    after.push(() => {
      const index = indexAt(playback.sec);
      if (index !== shown) {
        images[shown].hidden = true;
        images[index].hidden = false;
        shown = index;
      }
      if (caption) {
        const ended = declared !== null && timed
          ? sampledOutcome !== undefined && times[index] + 1e-6 >= outcomeAt
          : playback.sec >= outcomeAt - 0.001;
        const phase = ended ? "outcome" : "action";
        // Action/outcome labels must be supplied in the editable board, never
        // inferred from a reference, a decorative click, or an unseen UI.
        caption.dataset.demoPhase = demo[phase] ? phase : "";
        caption.textContent = String(demo[phase] || p.label || "").slice(0, 72);
      }
    });
    return sub;
  };
})();
