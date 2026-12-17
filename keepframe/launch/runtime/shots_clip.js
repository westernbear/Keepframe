// Play an approved product recording, not a reconstructed interaction from the reference.
(() => {
  const {W, H, U, PORTRAIT, SHOTS, el, esc, after, clamp, showAtZero, placeRecordedDetail} = KF;
  const css = el("style", "", document.head);
  css.textContent = `
.kf-demo{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;
  gap:calc(20px * var(--U));padding:4%;box-sizing:border-box}
.kf-demo-title{font-family:var(--fh);font-weight:var(--hw);font-size:calc(48px * var(--U));line-height:1.12;text-align:center}
.kf-demo-media{position:relative;flex:none;overflow:hidden;border-radius:calc(18px * var(--U));background:var(--surface);
  box-shadow:0 calc(18px * var(--U)) calc(60px * var(--U)) rgba(0,0,0,.21);outline:1px solid var(--line)}
.kf-demo-camera{position:absolute;inset:0;transform-origin:0 0}
.kf-demo-focus{position:absolute;pointer-events:none;border-radius:calc(8px * var(--U));
  outline:var(--cue-stroke,2px) solid transparent;opacity:0}
.kf-attention-corner{position:absolute;width:min(18%,calc(26px * var(--U)));height:min(28%,calc(21px * var(--U)));
  color:#f7f9f7;border:0 solid currentColor;filter:drop-shadow(0 0 max(1px,calc(2px * var(--U))) rgba(9,13,18,.9));
  box-sizing:border-box}
.kf-attention-corner.tl,.kf-attention-corner.tr{top:calc(-1 * var(--cue-gap,1px));border-top-width:var(--cue-stroke,2px)}
.kf-attention-corner.bl,.kf-attention-corner.br{bottom:calc(-1 * var(--cue-gap,1px));border-bottom-width:var(--cue-stroke,2px)}
.kf-attention-corner.tl,.kf-attention-corner.bl{left:calc(-1 * var(--cue-gap,1px));border-left-width:var(--cue-stroke,2px)}
.kf-attention-corner.tr,.kf-attention-corner.br{right:calc(-1 * var(--cue-gap,1px));border-right-width:var(--cue-stroke,2px)}
.kf-demo-media img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
.kf-demo-media img[hidden]{display:none}
.kf-demo-caption{font-family:var(--fb);color:var(--fg);font-size:max(12px, calc(36px * var(--U)));line-height:1.15;text-align:center;
  max-width:90%}
.kf-demo-cluster{position:absolute;pointer-events:none;border-radius:calc(21px * var(--U));
  background:var(--surface);box-shadow:inset 0 0 0 1px var(--line)}
.kf-demo-lockup{position:absolute;display:flex;align-items:flex-end;text-align:left;pointer-events:none;
  font-family:var(--fh);font-weight:var(--hw);line-height:1.05;letter-spacing:-.025em;color:var(--fg)}
.kf-demo-lockup>span{display:block;text-wrap:balance;max-width:100%}
`;
  const number = (v, fallback) => typeof v === "number" && Number.isFinite(v) ? v : fallback;
  const ease = t => { const v = clamp(t, 0, 1); return v * v * (3 - 2 * v); };

  function captionNearPanel(caption, panel) {
    if (!caption) return;
    const [x, y, width, height] = panel.viewport;
    const side = panel.layout === "side";
    Object.assign(caption.style, {position: "absolute",
      left: side ? "64%" : "8%", right: side ? "6%" : "8%", bottom: "",
      top: side ? "36%" : `${Math.min(.8, y + height + .055) * 100}%`,
      textAlign: side ? "left" : "center"});
  }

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
    const title = p.headline ? el("div", "kf-demo-title", wrap, esc(p.headline)) : null;
    const media = el("div", "kf-demo-media", wrap);
    const aspect = cl.w / cl.h;
    const maxH = H * (p.headline ? 0.70 : 0.79);
    const w = Math.min(W * (PORTRAIT ? 0.92 : 0.88), maxH * aspect);
    media.style.width = w + "px";
    media.style.height = w / aspect + "px";

    const camera = el("div", "kf-demo-camera", media);
    const images = frames.map((src, i) => {
      const img = el("img", "", camera);
      img.alt = "";
      img.dataset.demoFrame = i;
      img.hidden = i !== 0;
      img.src = src;
      return img;
    });
    const demo = p.demo || {};
    // Only the director's bounded editor annotation can move this camera.
    // All times remain in source seconds, safe on reverse seek.
    const direction = p.direction?.source === "editor_annotation" ? p.direction : null;
    const grammar = direction?.grammar;
    const curve = raw => {
      const v=clamp(raw,0,1);
      return grammar?.ease==="brisk" ? 1-Math.pow(1-v,3)
        : grammar?.ease==="gentle" ? (1-Math.cos(Math.PI*v))/2 : ease(v);
    };
    const settle = clamp(number(grammar?.transition_s,.30),.24,.36);
    const attached = direction?.host_context?.action_lenses?.some(v => v.rest_viewport);
    const present = direction?.present_frame?.view_mode === "fixed_control_panel" ? direction.present_frame : null;
    const preNavigation = direction?.pre_navigation_panels?.length === 2 ? direction.pre_navigation_panels : null;
    const paired = preNavigation || (direction?.paired_panels?.length === 2 ? direction.paired_panels : null);
    const handoff = paired && !preNavigation ? direction.panel_handoff : null;
    const splitEntry = paired && !preNavigation ? direction.split_entry : null;
    const art = direction?.editorial_stage;
    const stageBox = (node, box) => {
      const [x,y,w,h] = box;
      Object.assign(node.style,{left:`${x*100}%`,top:`${y*100}%`,width:`${w*100}%`,height:`${h*100}%`});
    };
    let currentPalette;
    const styleStage = palette => {
      if (!palette || currentPalette === palette) return;
      currentPalette = palette;
      wrap.style.backgroundColor = palette.background;
      wrap.style.setProperty("--fg",palette.foreground);
      wrap.style.setProperty("--surface",palette.surface);
      wrap.style.setProperty("--line",palette.line);
      wrap.dataset.stagePolarity=palette.polarity;
    };
    styleStage(art?.before);
    const cluster = art?.group_viewport && !splitEntry && !direction?.copy_plan ? el("div","kf-demo-cluster",wrap) : null;
    if (cluster) {
      wrap.prepend(cluster);
      stageBox(cluster,art.group_viewport);
      cluster.setAttribute("aria-hidden","true");
    }
    const lockup = art?.lockup ? el("div","kf-demo-lockup",wrap) : null;
    const lockupText = lockup ? el("span","",lockup) : null;
    if (lockup) {
      stageBox(lockup,art.lockup.box);
      const px = art.lockup.font_fraction ? art.lockup.font_fraction*W : art.lockup.font_px;
      lockup.style.fontSize = px+"px";
      lockup.style.display = "none";
      lockupText.textContent = art.lockup.text;
    }
    const begin = clamp(number(direction?.play_in_s, number(demo.in_s, 0)), 0, duration);
    const finish = clamp(number(direction?.play_out_s, number(demo.out_s, duration)), begin, duration);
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
    const outro = clamp(number(direction?.end_hold_s, number(demo.end_hold_s, 0.25)), 0,
                       Math.min(2.5, Math.max(0, c.dur - 0.30)));
    const entryHold = direction?.entry_hold_s || 0;
    const play = Math.max(0.03, Math.min(finish - begin, c.dur - outro - entryHold));
    const playback = {sec: begin};
    const box = direction?.focus_rect;
    const action = number(direction?.action_s, null);
    const focusValid = action !== null && Array.isArray(box) && box.length === 4 && box.every(Number.isFinite);
    if (focusValid) {
      const [x, y, bw, bh] = box;
      const [kx, ky, kw, kh] = direction.keep_rect || [0, 0, 1, 1];
      const max = present || paired || direction?.detail?.motion_from_s != null ? 1
        : clamp(Math.min(1.30, .98 / kw, .98 / kh, .94 / bw, .94 / bh), 1, 1.30);
      const guide = el("div", "kf-demo-focus", camera);
      guide.setAttribute("aria-hidden", "true");
      guide.dataset.cueKind = "editorial";
      for (const corner of ["tl","tr","bl","br"]) el("i", "kf-attention-corner "+corner, guide);
      const stroke = clamp(Math.round(W / 160), 2, 9);
      const room = Math.min(x*w, (1-x-bw)*w, y*w/aspect, (1-y-bh)*w/aspect);
      guide.style.setProperty("--cue-stroke", `${stroke}px`);
      guide.style.setProperty("--cue-gap", `${Math.max(0,Math.min(2,room-stroke-1))}px`);
      Object.assign(guide.style, {left:`${x * 100}%`, top:`${y * 100}%`,
                                    width:`${bw * 100}%`, height:`${bh * 100}%`});
      const leadWide = Math.min(.12, (action - begin) * .25);
      const prepare = Math.max(begin + leadWide, action - .42);
      const sustain = Math.min(outcomeAt, action + .10);
      const recover = direction?.detail
        ? Math.min(finish, outcomeAt + .037)
        : Math.min(finish, Math.max(sustain + .26, Math.min(outcomeAt + .12, sustain + .44)));
      after.push(() => {
        const t = playback.sec;
        const amount = t <= action
          ? ease((t - prepare) / Math.max(.05, action - prepare))
          : 1 - ease((t - sustain) / Math.max(.05, recover - sustain));
        const zoom = 1 + (max - 1) * amount;
        // Keep the entire annotated rectangle visible, including near left/right
        // edges. Transform the recorded pixels only; never draw a cursor or a press.
        const tx = clamp((.5 - (x + bw / 2) * max) * amount,
                         Math.max(1 - zoom, -kx * zoom), Math.min(0, 1 - (kx + kw) * zoom));
        const ty = clamp((.5 - (y + bh / 2) * max) * amount,
                         Math.max(1 - zoom, -ky * zoom), Math.min(0, 1 - (ky + kh) * zoom));
        camera.style.transform = `translate3d(${tx * w}px,${ty * w / aspect}px,0) scale(${zoom})`;
        camera.dataset.focusScale = zoom.toFixed(4);
        // Prepare the eye before an instant native action. Do not add a cursor
        // or press feedback, and stop when the real recorded outcome arrives.
        const attention = direction.attention || {};
        const entering = number(attention.prepare_s, prepare);
        const readable = number(attention.readable_s, action);
        const leave = number(attention.release_s, Math.min(outcomeAt,action+.20));
        const steady = ease((t-entering)/Math.max(.025,readable-entering));
        const fadeStart = Math.min(leave, action+.035);
        const fade = t <= fadeStart ? 1 : 1 - ease((t-fadeStart)/Math.max(.03,leave-fadeStart));
        const cue = t >= outcomeAt-1e-6 || t >= leave-1e-6 ? 0 : steady*fade;
        camera.dataset.editorEffect = max > 1 && amount > .023 || !attached && cue > .023 ? "1" : "0";
        guide.style.opacity = attached ? "0" : (cue * .93).toFixed(3);
      });
    } else {
      camera.dataset.focusScale = "1";
    }
    let shown = 0;
    const caption = (p.label || demo.action || demo.outcome) ? el("div", "kf-demo-caption", wrap) : null;
    let secondImage = null, secondMedia = null, secondCamera = null;
    if (paired) {
      media.dataset.sourcePane = "control";
      placeRecordedDetail(media,camera,paired[0]);
      secondMedia = el("div", "kf-demo-media", wrap);
      secondMedia.dataset.sourcePane = paired[1].role;
      secondCamera = el("div", "kf-demo-camera", secondMedia);
      secondImage = el("img","",secondCamera);
      secondImage.alt = "";
      secondImage.src = frames[0];
      secondImage.dataset.demoFrame = "0";
      placeRecordedDetail(secondMedia,secondCamera,paired[1]);
      if (title) title.hidden = true;
      if (caption) Object.assign(caption.style,{position:"absolute",left:"8%",right:"8%",bottom:"7%"});
      if (direction?.paired_close && caption) {
        const [x,y,width,height] = direction.paired_close.copy_viewport;
        Object.assign(caption.style,{left:`${x*100}%`,width:`${width*100}%`,right:"",
          top:`${(y+Math.min(.025,height/3))*100}%`,bottom:""});
      }
      if (splitEntry?.pinned_hero) {
        const clock = {sec:0};
        sub.fromTo(clock,{sec:0},{sec:c.dur,duration:c.dur,ease:"none"},0);
        // The companion stays in the identical aperture carried from the
        // outgoing real footage. Only the supporting control is introduced.
        after.push(() => {
          const amount=ease(clock.sec/Math.min(.23,splitEntry.settled_s));
          media.style.opacity=String(amount);
          media.dataset.editorMotion=amount<.999 ? "1" : "0";
        });
      } else if (splitEntry) {
        const clock = {sec:0};
        sub.fromTo(clock,{sec:0},{sec:c.dur,duration:c.dur,ease:"none"},0);
        const carry = el("div","kf-demo-media",wrap);
        const still = el("img","",carry);
        still.src = frames[0];
        still.alt = "";
        carry.setAttribute("aria-hidden","true");
        Object.assign(carry.style,{position:"absolute",pointerEvents:"none",zIndex:"0"});
        media.style.zIndex = "1";
        secondMedia.style.zIndex = "1";
        after.push(() => {
          const {from_shot,fade_s,settled_s} = splitEntry;
          const part = ease((clock.sec-fade_s)/Math.max(.05,settled_s-fade_s));
          const prev = document.getElementById(from_shot);
          const image = [...prev.querySelectorAll(".kf-demo-media img[data-demo-frame]:not([hidden])")]
            .find(node => !node.closest(".kf-demo-media").hidden);
          if (!image) return;
          const o = image.getBoundingClientRect();
          if (o.width<1 || o.height<1) return;
          const move = pane => {
            const [x,y,w,h] = pane.crop;
            const start = [(o.left+x*o.width)/W,(o.top+y*o.height)/H,w*o.width/W,h*o.height/H];
            return {crop:pane.crop,viewport:start.map((v,i)=>v+(pane.viewport[i]-v)*part)};
          };
          placeRecordedDetail(media,camera,move(paired[0]));
          placeRecordedDetail(secondMedia,secondCamera,move(paired[1]));
          const active = clock.sec < settled_s - 1e-6;
          for (const view of [media,secondMedia]) {
            view.style.borderRadius = active ? `${part*18*U}px` : "";
            view.style.boxShadow = active ? "none" : "";
            view.style.outline = active ? "none" : "";
            view.dataset.editorMotion = active ? "1" : "0";
          }
          placeRecordedDetail(carry,still,{viewport:[o.left/W,o.top/H,o.width/W,o.height/H],crop:[0,0,1,1]});
          const sampled = frames[indexAt(playback.sec)];
          if (still.getAttribute("src") !== sampled) still.src=sampled;
          carry.style.opacity = String(1-ease(clock.sec/fade_s));
        });
      }
      if (handoff) {
        const clock = {sec: 0};
        sub.fromTo(clock, {sec: 0}, {sec: c.dur, duration: c.dur, ease: "none"}, 0);
        after.push(() => {
          const {from_s: start, motion_s: move, until_s: end, target, source_planes: planes} = handoff;
          if (!Array.isArray(planes) || planes.length !== 2) return;
          const old = paired[1];
          const amount = ease((clock.sec - move) / Math.max(.04, end - move));
          const mix = (a, b) => a.map((v, i) => v + (b[i] - v) * amount);
          // Interpolate the visible aperture and original-image coordinates
          // in the same parameter; never multiply a moving crop by a moving zoom.
          const [x,y,w,h] = mix(old.viewport,target.viewport);
          const [l,t,sx,sy] = mix(planes[0],planes[1]);
          const crop = [(x-l)/sx,(y-t)/sy,w/sx,h/sy];
          const fit = {viewport:[x,y,w,h],crop,layout:target.layout};
          media.style.opacity = String(1 - ease((clock.sec - start) / Math.max(.04, move - start)));
          secondMedia.dataset.handoffMoving = clock.sec + 1e-6 >= start ? "1" : "0";
          placeRecordedDetail(secondMedia, secondCamera, fit);
          captionNearPanel(caption, fit);
        });
      }
    }
    if (present) {
      placeRecordedDetail(media,camera,present);
      if (title) title.hidden = true;
      if (direction?.panel_handoff_entry || present.compound_native) captionNearPanel(caption, present);
      else if (caption) {
        const side = present.layout === "side";
        Object.assign(caption.style,{position:"absolute",left:side?"64%":"8%",right:side?"6%":"8%",
          bottom:side?"33%":"6%",textAlign:side?"left":"center"});
      }
    }
    // An outer lift is editorial attention. No cursor, filled text or
    // simulated press is composited onto the original UI.
    function lift(layer,raw) {
      const u=clamp(raw,0,1);
      layer.style.boxShadow=u<=.001 ? "none" :
        "0 "+(u*6*U)+"px "+(u*26*U)+"px rgba(8,22,41,"+(u*.28)+"),"+
        "0 0 0 "+(u*2.8*U)+"px rgba(255,255,255,"+(u*.75)+")";
    }
    const transfer=direction?.registered_transfer;
    if (transfer) {
      const outgoing=transfer.panes.map(view=>{
        const layer=el("div","kf-demo-media",wrap);
        layer.dataset.outgoingRegion=view.role;
        Object.assign(layer.style,{borderRadius:"0",outline:"none",boxShadow:"none"});
        const im=el("img","",layer);
        im.src=frames[0];
        im.alt="";
        return {view,im,layer};
      });
      after.push(()=>{
        const i=indexAt(playback.sec);
        const u=curve((playback.sec-begin)/(transfer.until_s-begin));
        for (const {view,im,layer} of outgoing) {
          layer.style.display=u<1 ? "" : "none";
          if (u>=1) continue;
          const viewport=view.viewport.map((v,j)=>v+u*(view.rest_viewport[j]-v));
          placeRecordedDetail(layer,im,{crop:view.crop,viewport});
          if (im.getAttribute("src")!==frames[i]) im.src=frames[i];
          im.dataset.transferSource=String(i);
          if(view.role==="result") lift(layer,1-u);
        }
      });
    }
    const nativeHost=direction?.host_context;
    if (nativeHost) {
      if (!nativeHost.embedded) {
        const plate=el("div","kf-demo-cluster",wrap);
        stageBox(plate,nativeHost.frame_box);
        wrap.prepend(plate);
      }
      if (cluster) cluster.style.visibility="hidden";
      const type=el("div","kf-demo-title",wrap,esc(String(demo.action || "").trim()));
      type.dataset.demoPhase="action";
      Object.assign(type.style,{position:"absolute",left:"8%",top:"4.8%",width:"84%",textAlign:"left",
        color:"var(--fg)",fontSize:`${Math.min(W*.046,H*.073,W*.82/(Math.max(7,type.textContent.length)*.56))}px`});
      if (title) title.hidden=true;
      if (caption) caption.style.visibility="hidden";
      const regions=nativeHost.views.filter(p=>p.role.startsWith("host-")).map(view=>{
        const layer=el("div","kf-demo-media",wrap);
        layer.dataset.nativeHostPane=view.role;
        const img=el("img","",layer);
        img.alt="";
        img.src=frames[0];
        Object.assign(layer.style,{boxShadow:"none",outline:"none",borderRadius:`${Math.max(3,8*U)}px`});
        placeRecordedDetail(layer,img,view);
        return {layer,img};
      });
      const actionLenses=(nativeHost.action_lenses ?? []).map(view=>{
        const layer=el("div","kf-demo-media",wrap);
        layer.dataset.nativeHostPane=view.role;
        const img=el("img","",layer);
        img.alt="";
        img.src=frames[0];
        if (view.rest_viewport) Object.assign(layer.style,{outline:"none",boxShadow:"none",borderRadius:"0"});
        placeRecordedDetail(layer,img,view);
        return {layer,img,view};
      });
      after.push(() => {
        const i=indexAt(playback.sec);
        const resultShown=times[i]+1e-6>=direction.result_sample_s;
        const phase=resultShown ? "outcome" : "action";
        const text=direction.copy_plan ? (direction.copy_plan[phase]==="native" ? "" : demo[phase])
          : resultShown ? (demo.takeaway || demo.outcome) : demo.action;
        type.dataset.demoPhase=text ? phase : "";
        type.textContent=text || "";
        type.style.display=text ? "" : "none";
        type.style.fontSize=Math.min(W*.046,H*.067,W*.82/(Math.max(7,type.textContent.length)*.56))+"px";
        if (secondMedia) secondMedia.style.opacity=resultShown || nativeHost.result_in_place ? "1" : "0";
        const actionLaneOn=!resultShown && playback.sec<=Math.min(direction.action_s+.14,direction.result_sample_s);
        for (const {layer,img,view} of actionLenses) {
          if (view.rest_viewport) {
            const dt=transfer ? view.return_s : Math.min(settle,view.return_s);
            const rising=transfer ? curve((playback.sec-view.expand_s)/(view.expanded_s-view.expand_s)) : 1;
            const u=1-rising*(1-curve((playback.sec-view.rest_s+dt)/dt));
            const viewport=view.viewport.map((v,j)=>v+u*(view.rest_viewport[j]-v));
            placeRecordedDetail(layer,img,{crop:view.crop,viewport});
            if (transfer) lift(layer,1-u);
            const on=(transfer ? !resultShown && rising>0 : actionLaneOn) && playback.sec<view.rest_s-1e-6;
            layer.style.opacity=on ? "1" : "0";
            media.dataset.editorMotion=on ? "1" : "0";
          } else layer.style.opacity=actionLaneOn ? "1" : "0";
          img.dataset.hostSource=String(i);
          if (img.getAttribute("src")!==frames[i]) img.src=frames[i];
        }
        for (const {img} of regions) {
          img.dataset.hostSource=String(i);
          if (img.getAttribute("src")!==frames[i]) img.src=frames[i];
        }
      });
    }
    const coherent=direction?.coherent_proof;
    if (coherent) {
      const registered=coherent.layout==="registered_host";
      if (!registered) {
        const plate=el("div","kf-demo-cluster",wrap);
        stageBox(plate,coherent.frame_box);
      }
      if (title) title.hidden=true;
      if (caption) caption.style.visibility="hidden";
      for (const layer of [media,secondMedia,cluster,registered?null:lockup]) {
        if (layer) layer.style.visibility="hidden";
      }
      const approvedTitle=registered ? "" : String(demo.opening?.text || demo.action || "").trim();
      if (approvedTitle) {
        const name=el("div","kf-demo-title",wrap,esc(approvedTitle));
        name.dataset.demoPhase="opening";
        Object.assign(name.style,{position:"absolute",left:"8%",width:"84%",top:"6%",
          color:"var(--fg)",letterSpacing:"-.032em",textAlign:"left",
          fontSize:`${Math.min(W*.052,H*.083,W*.84/(Math.max(7,approvedTitle.length)*.56))}px`});
      }
      const excerpts=coherent.views.map(view => {
        const layer=el("div","kf-demo-media",wrap);
        layer.dataset.sourcePane=view.role;
        Object.assign(layer.style,{borderRadius:`${Math.max(3,U*7)}px`,boxShadow:"none",outline:"none"});
        const im=el("img","",layer);
        im.alt="";
        im.src=frames[0];
        if (registered) {
          if (view.role==="registered-host") Object.assign(layer.style,{
            borderRadius:18*U+"px",boxShadow:"0 "+(3*U)+"px "+(18*U)+"px rgba(12,24,32,.075)"});
          else layer.style.borderRadius="0";
        }
        placeRecordedDetail(layer,im,view);
        return im;
      });
      after.push(() => {
        const i=indexAt(playback.sec);
        if (coherent.directed) {
          const resultAt=direction.result_sample_s;
          const arrive=curve((playback.sec-begin-.40)/.42);
          const fade=curve((playback.sec-direction.action_s)/.18);
          const ready=times[i]+1e-6>=resultAt ? curve((playback.sec-resultAt+.02)/.28) : 0;
          for (const im of excerpts) {
            const layer=im.parentNode;
            if (layer.dataset.sourcePane==="control") lift(layer,arrive*(1-fade));
            if (layer.dataset.sourcePane==="result") lift(layer,ready);
          }
          if (lockup && art.lockup.box[1]>.5) lockup.style.alignItems="flex-start";
        }
        if (registered && lockup && direction.opening) {
          const away=curve((playback.sec-direction.opening.end_s+settle*.62)/(settle*.62));
          lockup.style.opacity=String(1-away);
          lockup.style.transform="translateY("+(-away*.013*H)+"px)";
        }
        for (const im of excerpts) {
          im.dataset.demoFrame=String(i);
          if (im.getAttribute("src")!==frames[i]) im.src=frames[i];
        }
      });
    }
    const inspection=direction?.native_inspection;
    if (inspection) {
      const clock={sec:0};
      sub.fromTo(clock,{sec:0},{sec:c.dur,duration:c.dur,ease:"none"},0);
      const original=secondMedia ? [media,secondMedia] : [media];
      const lenses=inspection.views.map(view => {
        const layer=el("div","kf-demo-media kf-demo-value-inspection",wrap);
        const im=el("img","",layer);
        im.alt="";
        im.src=frames[0];
        layer.dataset.nativeInspection=String(view.label_index);
        layer.style.opacity="0";
        placeRecordedDetail(layer,im,view);
        return {layer,im};
      });
      after.push(() => {
        const amount=ease((clock.sec-inspection.open_s)/Math.max(.06,inspection.settle_s-inspection.open_s));
        const i=indexAt(playback.sec);
        if (!inspection.retain_native_stage) {
          for (const part of original) part.style.opacity=String(1-amount);
        }
        for (const {layer,im} of lenses) {
          layer.style.opacity=String(amount);
          im.dataset.inspectionSource=String(i);
          if (amount>0 && im.getAttribute("src")!==frames[i]) im.src=frames[i];
        }
      });
    }
    const heroExit=direction?.hero_exit;
    if (heroExit) {
      const clock={sec:0};
      sub.fromTo(clock,{sec:0},{sec:c.dur,duration:c.dur,ease:"none"},0);
      const layer=el("div","kf-demo-media kf-demo-hero-exit",wrap);
      const im=el("img","",layer);
      im.alt="";
      layer.setAttribute("aria-hidden","true");
      Object.assign(layer.style,{position:"absolute",pointerEvents:"none",zIndex:"2",display:"none"});
      after.push(() => {
        const {start_s:start,settled_s:stop,pane}=heroExit;
        if (clock.sec < start-1e-6) {
          layer.style.display="none";
          media.style.opacity="";
          return;
        }
        const i=indexAt(playback.sec), frame=images[i];
        const live=frame.hidden ? images[shown] : frame;
        const o=live.getBoundingClientRect();
        if (o.width<=1 || o.height<=1) return;
        const fade=Math.min(.11,(stop-start)*.30);
        const phase=ease((clock.sec-start)/fade);
        const part=ease((clock.sec-start-fade)/Math.max(.05,stop-start-fade));
        const [a,b,w,h]=pane.crop;
        const origin=[(o.left+a*o.width)/W,(o.top+b*o.height)/H,w*o.width/W,h*o.height/H];
        layer.style.display="";
        layer.style.borderRadius=part<.995 ? `${part*18*U}px` : "";
        layer.style.outline=part<.995 ? "none" : "";
        layer.style.boxShadow=part<.995 ? "none" : "";
        media.style.opacity=String(1-phase);
        if (im.getAttribute("src")!==frames[i]) im.src=frames[i];
        im.dataset.heroSource=String(i);
        placeRecordedDetail(layer,im,{crop:pane.crop,viewport:origin.map((v,j)=>v+(pane.viewport[j]-v)*part)});
      });
    }
    if (direction?.copy_plan) {
      for (const layer of [media,secondMedia].filter(Boolean)) Object.assign(layer.style,{
        boxShadow:"0 "+(3*U)+"px "+(18*U)+"px rgba(12,24,32,.075)",outline:"none"});
      if (paired && !splitEntry && !preNavigation && !nativeHost && direction.action_s-begin>1.07) {
        // The filmed action never moves to fit the title. The complete
        // product remains in frame while two apertures settle into place.
        const strength=clamp(number(grammar?.camera_strength,.45),0,1);
        const room=Math.min(...paired.map(v=>1-v.viewport[1]-v.viewport[3]-.05));
        const offset=Math.max(0,Math.min(room,.009+.027*strength));
        after.push(()=>{
          for (const [i,layer] of [media,secondMedia].entries()) {
            const u=curve((playback.sec-begin-.065*i)/settle);
            layer.style.transform=u<1 ? "translateY("+(offset*H*(1-u))+"px)" : "";
            layer.dataset.editorMotion=u<1 ? "1" : "0";
          }
          if (lockup && direction.opening?.source==="brief_orientation") {
            const away=curve((playback.sec-direction.opening.end_s+settle*.62)/(settle*.62));
            lockup.style.opacity=String(1-away);
            lockup.style.transform="translateY("+(-away*.013*H)+"px)";
          }
        });
      }
    }
    sub.fromTo(playback, {sec: begin}, {sec: finish, duration: play, ease: "none"}, entryHold);
    sub.set({}, {}, c.dur);
    after.push(() => {
      const index = indexAt(playback.sec);
      if (index !== shown) {
        images[shown].hidden = true;
        images[index].hidden = false;
        shown = index;
      }
      if (secondImage && secondImage.dataset.demoFrame !== String(index)) {
        secondImage.src = frames[index];
        secondImage.dataset.demoFrame = String(index);
      }
      const ended = declared !== null && timed
        ? sampledOutcome !== undefined && times[index] + 1e-6 >= outcomeAt
        : playback.sec >= outcomeAt - 0.001;
      if (present) media.dataset.resultDetail = ended ? "1" : "0";
      if (art?.switch_on === "observed_native_outcome") styleStage(ended ? art.after : art.before);
      if (cluster && preNavigation) cluster.style.display = ended ? "none" : "";
      if (preNavigation) {
        // New native page starts at its observed frame, never at a decorative
        // click marker. Reset the old crop apertures at that same seek.
        media.dataset.sourcePane = ended ? "single" : preNavigation[0].role;
        secondMedia.hidden = ended;
        if (ended) {
          Object.assign(media.style,{position:"relative",left:"",top:"",width:`${w}px`,height:`${w/aspect}px`});
          Object.assign(camera.style,{left:"",top:"",width:"",height:"",transform:"none"});
          if (caption) {
            Object.assign(caption.style,{position:"",left:"",right:"",bottom:"",top:"",width:"",height:"",
              justifyContent:"",alignItems:"",display:""});
            if (heroExit) {
              stageBox(caption,heroExit.caption_viewport);
              Object.assign(caption.style,{position:"absolute",display:"flex",alignItems:"flex-end",
                justifyContent:"center"});
            }
          }
        } else {
          placeRecordedDetail(media,camera,preNavigation[0]);
          if (caption) Object.assign(caption.style,{position:"absolute",left:"8%",right:"8%",bottom:"7%",top:"",
            width:"",height:"",justifyContent:"",alignItems:"",display:""});
        }
      }
      if (caption) {
        const opening = direction?.opening;
        // An editor-approved reason to care can preface the action, but the
        // acting footage and timed outcome remain the same native pixels.
        const phase = ended ? "outcome" : opening && playback.sec < opening.end_s
          ? (playback.sec + 1e-6 >= opening.start_s ? "opening" : "") : "action";
        const text = phase === "opening" ? opening.text : phase && direction?.copy_plan?.[phase]!=="native"
          ? (demo[phase] || p.label || "") : "";
        let asHeadline = Boolean(lockup && phase === "opening" && text);
        if (lockup) {
          lockup.style.display = asHeadline ? "" : "none";
          // Fall back to ordinary copy if the actual loaded font does not fit.
          if (asHeadline && (lockupText.getBoundingClientRect().height > lockup.clientHeight+1
                            || lockupText.scrollWidth > lockup.clientWidth+1)) {
            lockup.style.display = "none";
            asHeadline = false;
          }
          lockupText.dataset.demoPhase = asHeadline ? "opening" : "";
        }
        caption.dataset.demoPhase = text && !asHeadline ? phase : "";
        caption.textContent = asHeadline ? "" : String(text).slice(0, 72);
      }
    });
    const detail = direction?.detail;
    if (detail && !present) {
      const clock = {sec:0};
      sub.fromTo(clock, {sec:0}, {sec:c.dur, duration:c.dur,ease:"none"}, 0);
      const start = detail.motion_from_s ?? detail.start_s;
      const fadeFrom = detail.context_fade_from_s ?? start;
      const retire = detail.edge_transition === "retire_context";
      const context = retire ? el("div","kf-demo-media kf-demo-context", wrap) : null;
      const contextFrame = context ? el("img","",context) : null;
      if (context) {
        context.setAttribute("aria-hidden","true");
        Object.assign(context.style,{position:"absolute",opacity:"0",pointerEvents:"none",zIndex:"0"});
        media.style.zIndex = "1";
      }
      after.push(() => {
        if (preNavigation && media.dataset.sourcePane !== "single") return;
        const active = clock.sec >= fadeFrom - 1e-6;
        const settled = clock.sec >= detail.start_s - 1e-6;
        media.dataset.resultDetail = settled ? "1" : "0";
        Object.assign(media.style,{position:"relative",left:"",top:"",width:w+"px",height:w/aspect+"px",
                                   borderRadius:"",boxShadow:"",outline:""});
        Object.assign(camera.style,{left:"",top:"",width:"",height:""});
        if (caption) caption.style.visibility = active ? "hidden" : "";
        if (title) title.style.visibility = active ? "hidden" : "";
        if (context) {
          if (contextFrame.getAttribute("src")!==frames[shown]) contextFrame.src = frames[shown];
          if (!active || settled) context.style.opacity = "0";
        }
        if (!active) return;

        camera.style.transform = "none";
        camera.dataset.editorEffect = "1";
        camera.dataset.focusScale = "1";
        if (settled) {
          placeRecordedDetail(media,camera,detail);
          return;
        }
        // The protected pixels start and end at measured original coordinates.
        // Never render a newly reconstructed button, label, or pointer.
        const original = media.getBoundingClientRect(), rootBox = root.getBoundingClientRect();
        const ox = original.left-rootBox.left, oy = original.top-rootBox.top;
        const amount = ease((clock.sec-start)/(detail.start_s-start));
        const lerp = (a,b) => a + amount*(b-a);
        const [vx,vy,vw,vh] = detail.viewport;
        const [cx,cy,cw,ch] = detail.crop;
        const targetW = vw*W/cw, targetH = vh*H/ch;
        if (context) {
          const progress = ease((clock.sec-fadeFrom)/Math.max(.01,start-fadeFrom));
          Object.assign(context.style,{left:`${ox}px`,top:`${oy}px`,width:`${original.width}px`,
            height:`${original.height}px`,opacity:String(1-progress)});
          // While the surrounding context fades, the selected original pixels
          // do not move or gain an artificial border. Then move the whole crop.
          media.style.outline = "none";
          media.style.boxShadow = "none";
          media.style.borderRadius = `${amount*18*U}px`;
          placeRecordedDetail(media,camera,{crop:detail.crop,viewport:[
            lerp(ox+cx*original.width,vx*W)/W,lerp(oy+cy*original.height,vy*H)/H,
            lerp(cw*original.width,vw*W)/W,lerp(ch*original.height,vh*H)/H]});
          return;
        }
        // A quiet periphery can use a continuous aperture without a fade.
        // Interpolate the physical viewport and original image plane: no distortion.
        const x = lerp(ox,vx*W), y = lerp(oy,vy*H);
        const fw = lerp(original.width,vw*W), fh = lerp(original.height,vh*H);
        const iw = lerp(original.width,targetW), ih = lerp(original.height,targetH);
        const ix = lerp(ox,vx*W-cx*targetW), iy = lerp(oy,vy*H-cy*targetH);
        placeRecordedDetail(media,camera,{viewport:[x/W,y/H,fw/W,fh/H],
          crop:[(x-ix)/iw,(y-iy)/ih,fw/iw,fh/ih]});
      });
    }
    return sub;
  };
})();
