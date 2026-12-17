"""Render a launch page: parallel Chromium workers, GPU raster, adaptive sub-frame motion blur, NVENC encode."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

GPU_ARGS = ["--enable-gpu-rasterization", "--ignore-gpu-blocklist", "--use-angle=d3d11", "--enable-zero-copy"]
BASE_ARGS = ["--hide-scrollbars", "--force-color-profile=srgb", "--font-render-hinting=none"]


def _launch(p, gpu: bool):
    args = BASE_ARGS + (GPU_ARGS if gpu else ["--disable-gpu"])
    try:   # new headless (full Chromium) keeps the GPU process; the headless shell falls back to software
        return p.chromium.launch(channel="chromium", args=args)
    except Exception:  # noqa: BLE001
        return p.chromium.launch(args=args)


def _open(p, html: Path, size, gpu: bool):
    browser = _launch(p, gpu)
    page = browser.new_page(viewport={"width": size[0], "height": size[1]}, device_scale_factor=1)
    page.goto(Path(html).resolve().as_uri())
    page.wait_for_function("window.__ready === true", timeout=120_000)
    return browser, page


def _grab(page, f: float, size) -> np.ndarray:
    from playwright.sync_api import Error

    # Under load Chromium may transiently fail to read back the compositor.
    # Retry only that protocol error, re-seeking the exact same (possibly fractional) frame.
    transient = "Page.screenshot: Protocol error (Page.captureScreenshot): Unable to capture screenshot"
    # JPEG q95 from the GPU compositor is ~12x faster than PNG (0.043 vs 0.518 s per 1080p grab, RTX 4070 SUPER)
    clip = {"x": 0, "y": 0, "width": size[0], "height": size[1]}
    for delay in (0.05, 0.10, None):
        page.evaluate("f => window.__seek(f)", f)
        try:
            jpg = page.screenshot(type="jpeg", quality=95, clip=clip, animations="disabled")
        except Error as exc:
            if delay is None or str(exc).partition("\n")[0] != transient:
                raise
            time.sleep(delay)
        else:
            break
    return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)


def _render_workers(workers: int | None) -> int:
    """Apply a per-render local cap to the requested or automatic Chromium worker count."""
    workers = workers or max(1, min(8, (os.cpu_count() or 4) // 4))
    cap = os.environ.get("KEEPFRAME_RENDER_WORKERS")
    if cap is None:
        return workers
    if cap.isascii() and cap.isdecimal() and (limit := int(cap)) > 0:
        return min(workers, limit)
    raise ValueError("KEEPFRAME_RENDER_WORKERS must be a positive integer")


def _changed(a: np.ndarray, b: np.ndarray) -> float:
    """Fraction of pixels that differ by more than 12 levels (sub-pixel drift and grain stay below it)."""
    return float((cv2.absdiff(a[::2, ::2], b[::2, ::2]).max(axis=2) > 12).mean())


def _worker(job: dict) -> dict:
    from playwright.sync_api import sync_playwright
    size, n, shutter, out = job["size"], job["samples"], job["shutter"], Path(job["frames_dir"])
    stats = {"frames": 0, "samples": 0, "blurred": 0}
    with sync_playwright() as p:
        browser, page = _open(p, Path(job["html"]), size, job["gpu"])
        for f in job["frames"]:
            mid = _grab(page, f, size)
            img = mid
            stats["samples"] += 1
            if n > 1:
                # cheap motion probe: the shutter's two ends; still frames skip the remaining samples
                a = _grab(page, f - shutter / 2, size)
                b = _grab(page, f + shutter / 2, size)
                stats["samples"] += 2
                # sub-pixel drift needs no blur: blur only when >0.2% of pixels change by more than 12 levels
                if _changed(a, b) > 0.002:
                    # adaptive temporal supersampling: split any sample interval whose images still differ visibly,
                    # so a whip pan gets up to `n` samples and a slow move stays at 3 (no stepped ghost copies)
                    smp = {-shutter / 2: a, 0.0: mid, shutter / 2: b}
                    while len(smp) < n:
                        offs = sorted(smp)
                        gaps = [(_changed(smp[o0], smp[o1]), o0, o1) for o0, o1 in zip(offs, offs[1:])]
                        worst, o0, o1 = max(gaps)
                        if worst < 0.004:
                            break
                        smp[(o0 + o1) / 2] = _grab(page, f + (o0 + o1) / 2, size)
                        stats["samples"] += 1
                    offs = sorted(smp)
                    # trapezoid weights over the shutter interval: uneven sample spacing still averages correctly
                    wts = [((offs[min(i + 1, len(offs) - 1)] - offs[max(i - 1, 0)]) / 2) for i in range(len(offs))]
                    acc = sum(smp[o].astype(np.float32) * w for o, w in zip(offs, wts))
                    img = np.clip(acc / sum(wts) + 0.5, 0, 255).astype(np.uint8)
                    stats["blurred"] += 1
            cv2.imwrite(str(out / f"f_{f:05d}.png"), img, [cv2.IMWRITE_PNG_COMPRESSION, 1])
            stats["frames"] += 1
        browser.close()
    return stats


_PRODUCT_MOTION_PROBE = """() => {
    const b = window.BOARD;
    return b.shots.filter(s => s.template === 'ui_clip').map(s => {
        const indices = new Set(), fractions = [], samples = [];
        const d = s.params?.direction || null, demo = s.params?.demo || {};
        const times = s.params?.clip?.frame_times_s || [];
        const coherent=d?.coherent_proof;
        const host=d?.host_context;
        let hostObservations=[];
        const phaseOf = index => d?.pre_navigation_panels && Number.isFinite(times[index])
            ? (times[index] < d.result_sample_s - 1e-6 ? "before" : "after") : null;
        let positions = [0.12, 0.50, 0.88];
        if (d?.source === 'editor_annotation' && Number.isFinite(d.action_s)) {
            const begin = d.play_in_s ?? demo.in_s ?? 0;
            const src = Math.max(.03, d.play_out_s - begin);
            const entry = d.entry_hold_s || 0;
            const play = Math.min(src, s.dur - d.end_hold_s - entry);
            const at = sourceTime => (entry + (sourceTime - begin) / src * play) / s.dur;
            const focus = at(d.action_s), result = at(d.result_sample_s);
            // Sample the wide result before the *next* shot's leading
            // dissolve/slide can obscure the recording.
            const next = b.shots[b.shots.indexOf(s) + 1];
            const outSec = next && next.in !== 'cut' ? (next.td ?? .3) : 0;
            const late = Math.max(0, s.dur - outSec - 1 / b.fps) / s.dur;
            const firstFrame = 1 / b.fps / s.dur;
            positions = [Math.max(.025, firstFrame), Math.max(.04, Math.min(.92, focus)),
                         Math.max(.04, Math.min(.92, result)), late];
            if (demo.focus?.critical_text?.some(label => label.phase === "action")) {
                const instruction = d.opening?.end_s ?? begin;
                const reading = Math.max(instruction+.08,d.action_s-.64);
                const establishing = Math.min(begin+.45,d.action_s-.20);
                if (establishing > begin+.04) positions.push(at(establishing));
                if (reading < d.action_s-.10) positions.push(at(reading));
            }
            if (d.split_entry) {
                positions.push((d.split_entry.settled_s + 1/b.fps)/s.dur);
            }
            if (d.panel_handoff) {
                const lastPair = Math.max(0, d.panel_handoff.from_s - 1 / b.fps);
                positions.push(lastPair / s.dur);
            }
            if (d.hero_exit) {
                const ready = Math.max(0, d.hero_exit.start_s - 1/b.fps);
                positions.push(ready/s.dur);
            }
            if (coherent) {
                const before = at(Math.max(begin+.10,d.action_s-.46));
                const after = at(Math.min(d.play_out_s,d.result_sample_s+.34));
                positions.push(before,after);
            }
            if (host) {
                const attached = host.action_lenses?.find(v => v.rest_viewport);
                const reading = at(Math.max(begin+.08,d.action_s-.53));
                const unmasked = attached ? at(attached.unmasked_s ?? (attached.rest_s + 1/b.fps)) : reading;
                if (attached) positions.push(unmasked);
                hostObservations=[
                    ...(attached ? [["reading",reading]] : []),
                    ["before",unmasked],
                    ["after", at(Math.min(d.play_out_s,d.result_sample_s+.18))],
                ];
            }
            for (const mark of d.intermediate_native ?? []) {
                for (const index of mark.source_indices) {
                    const t=times[index], stop=Math.min(times[index+1] ?? d.play_out_s,mark.out_s);
                    if (t>=begin-1e-6 && t<=d.play_out_s+1e-6 && stop>t) positions.push(at((t+stop)/2));
                }
            }
            if (d.native_inspection) positions.push(Math.max(0,d.native_inspection.open_s - 1/b.fps)/s.dur);
            if (d.detail) {
                const normalEnd = Math.max(0, (d.detail.context_fade_from_s ?? d.detail.motion_from_s ?? d.detail.start_s) - 1 / b.fps);
                positions.push(normalEnd / s.dur);
            }
        }
        for (const position of positions) {
            const frame = Math.min(Math.ceil((s.start + s.dur) * b.fps) - 1,
                                   Math.round((s.start + s.dur * position) * b.fps));
            if (samples.some(sample => sample.frame === frame)) continue;
            window.__seek(frame);
            const images = [...document.getElementById(s.id).querySelectorAll('img[data-demo-frame]:not([hidden])')];
            const visibleViews = [];
            for (const image of images) {
                if (!image.complete || !image.naturalWidth) continue;
                let visible = true;
                for (let node = image; node && node.id !== 'stage'; node = node.parentElement) {
                    const css = getComputedStyle(node);
                    if (css.visibility !== 'visible' || css.display === 'none' || +css.opacity < 0.65) visible = false;
                }
                const r = image.getBoundingClientRect(), media = image.closest('.kf-demo-media');
                const rect = media.getBoundingClientRect();
                const x0 = Math.max(0, r.left, rect.left), y0 = Math.max(0, r.top, rect.top);
                const x1 = Math.min(b.size[0], r.right, rect.right), y1 = Math.min(b.size[1], r.bottom, rect.bottom);
                const fraction = Math.max(0,x1-x0)*Math.max(0,y1-y0)/(b.size[0]*b.size[1]);
                const sourceIndex = Number(image.dataset.demoFrame);
                const phase = phaseOf(sourceIndex);
                const activePanes = coherent?.views ?? (phase === "before" ? d.pre_navigation_panels : d?.paired_panels);
                if (!visible || fraction < (coherent ? .011 : activePanes ? .055 : .10)) continue;
                const view = media.dataset.sourcePane || "single";
                const pane = activePanes?.find(p => p.role === view);
                const detail = media.dataset.resultDetail === '1';
                const protectedRect = pane?.protected_rect ?? d?.present_frame?.protected_rect
                    ?? (detail ? d.detail?.protected_rect : d?.keep_rect);
                let retained = 1;
                if (protectedRect) {
                    const [kx,ky,kw,kh] = protectedRect;
                    const left = r.left+kx*r.width, top = r.top+ky*r.height;
                    const w = kw*r.width, h = kh*r.height;
                    const seenW = Math.max(0,Math.min(x1,left+w)-Math.max(x0,left));
                    const seenH = Math.max(0,Math.min(y1,top+h)-Math.max(y0,top));
                    retained=Math.min(1,seenW*seenH/Math.max(1e-6,w*h));
                }
                visibleViews.push({fraction,index:image.dataset.demoFrame,sample:{frame,view,
                    box:[Math.ceil(x0),Math.ceil(y0),Math.floor(x1),Math.floor(y1)],
                    source_index:sourceIndex, ...(phase ? {navigation_phase:phase} : {}),
                    plane:[r.left,r.top,r.right,r.bottom],
                    camera_scale:Number(image.closest('.kf-demo-camera')?.dataset.focusScale||1),
                    editor_effect:image.closest('.kf-demo-camera')?.dataset.editorEffect==='1'
                        || media.dataset.editorMotion==='1',
                    protected_fraction:+retained.toFixed(4),result_detail:detail}});
            }
            const phase = phaseOf(Number(visibleViews[0]?.index));
            let expected = coherent?.views ?? (phase === "before" ? d.pre_navigation_panels : d?.paired_panels);
            if (host && !host.result_in_place && Number.isFinite(times[Number(visibleViews[0]?.index)])
                && times[Number(visibleViews[0].index)] < d.result_sample_s-1e-6) {
                expected=expected?.filter(p=>p.role!=="result");
            }
            if (visibleViews.length !== (expected?.length || 1) ||
                new Set(visibleViews.map(v=>v.index)).size !== 1) continue;
            fractions.push(visibleViews.reduce((a,v)=>a+v.fraction,0));
            indices.add(visibleViews[0].index);
            samples.push(...visibleViews.map(v=>v.sample));
        }
        let coherentEvidence=null;
        if (coherent) {
            const phases={
                before:sample=>times[sample.source_index]<d.action_s-.05,
                after:sample=>times[sample.source_index]>=d.result_sample_s-1e-6,
            };
            const witnesses={};
            let geometry=0;
            for (const [phase,test] of Object.entries(phases)) {
                const options=samples.filter(test);
                const distinct=new Map();
                for (const i of options.sort((a,b)=>a.frame-b.frame)) {
                    if (!distinct.has(i.source_index) || phase==="after") distinct.set(i.source_index,i.frame);
                }
                const unique=[...distinct.values()];
                const chosen=unique.length>=2 ? [unique[0],unique.at(-1)] : [];
                witnesses[phase]=options.filter(i=>chosen.includes(i.frame)).flatMap(i=>{
                    const pane=coherent.views.find(v=>v.role===i.view);
                    const measured=phase==="before" ? pane?.before_native_rect : pane?.native_rect;
                    const rect=measured ?? pane?.protected_rect;
                    if (!rect) return [];
                    const [x,y,w,h]=rect,[l,t,r,bottom]=i.plane, sw=r-l,sh=bottom-t;
                    const box=[Math.ceil(l+x*sw),Math.ceil(t+y*sh),
                               Math.floor(l+(x+w)*sw),Math.floor(t+(y+h)*sh)];
                    if (box[0]<i.box[0]-1 || box[1]<i.box[1]-1 || box[2]>i.box[2]+1 || box[3]>i.box[3]+1) return [];
                    const first=samples.find(a=>a.view===i.view);
                    geometry=Math.max(geometry,...i.plane.map((v,k)=>Math.abs(v-first.plane[k])));
                    return [{...i,box,phase,native_rect:rect,label_index:pane.label_index}];
                });
            }
            const expected=2*coherent.views.length;
            const before=witnesses.before, after=witnesses.after;
            coherentEvidence={expected_samples:2*expected, geometry_error_px:+geometry.toFixed(3),
                basis:coherent.basis, subpixel_original_plane:coherent.layout==="registered_host",
                has_before_and_after:before.length===expected && after.length===expected,
                samples:[...before,...after]};
        }
        let hostProof=null;
        if (host) {
            const root=document.getElementById(s.id);
            const found=[];
            const proofViews=host.proof_views ?? host.views;
            const actionLenses=host.action_lenses ?? [];
            for (const [phase,position] of hostObservations) {
                const frame=Math.round((s.start+s.dur*position)*b.fps);
                window.__seek(frame);
                const observed=[];
                const pending = actionLenses.filter(p => !p.rest_viewport);
                const panes = phase==="reading" ? actionLenses.filter(p => p.rest_viewport)
                    : phase==="before" ? [...proofViews,...pending] : proofViews;
                for (const pane of panes) {
                    if (phase==="before" && pane.role==="result" && !host.result_in_place) continue;
                    const selector=pane.role.startsWith("host-action-lens-") ? `[data-native-host-pane="${pane.role}"] img`
                        : pane.role==="host-heading" && host.fixed_heading ? '[data-native-host-pane="host-heading"] img'
                        : host.embedded ? '.kf-demo-media img[data-demo-frame]:not([hidden])'
                        : pane.role.startsWith("host-") ? `[data-native-host-pane="${pane.role}"] img`
                        : `[data-source-pane="${pane.role}"] img[data-demo-frame]:not([hidden])`;
                    const im=root.querySelector(selector);
                    const layer=im?.closest(".kf-demo-media");
                    if (!im?.complete || !im.naturalWidth || !layer || +getComputedStyle(layer).opacity<.96) continue;
                    const i=Number(im.dataset.hostSource ?? im.dataset.demoFrame);
                    if (!Number.isInteger(i) || !Number.isFinite(times[i]) ||
                        (phase!=="after" ? times[i]>=d.action_s-1e-6 : times[i]<d.result_sample_s-1e-6)) continue;
                    const [x,y,w,h]=pane.role==="host-heading" ? host.heading_native_rect : pane.protected_rect;
                    const a=im.getBoundingClientRect(), v=layer.getBoundingClientRect();
                    const box=[Math.ceil(a.left+x*a.width),Math.ceil(a.top+y*a.height),
                               Math.floor(a.left+(x+w)*a.width),Math.floor(a.top+(y+h)*a.height)];
                    if (box[0]<Math.floor(v.left) || box[1]<Math.floor(v.top) ||
                        box[2]>Math.ceil(v.right) || box[3]>Math.ceil(v.bottom)) continue;
                    const visible_aperture=[v.left,v.top,v.right,v.bottom];
                    observed.push({frame,source_index:i,phase,box,visible_aperture,role:pane.role,label_text:pane.label_text,
                        native_rect:[x,y,w,h],plane:[a.left,a.top,a.right,a.bottom]});
                }
                if (new Set(observed.map(p=>p.source_index)).size===1) found.push(...observed);
            }
            hostProof={samples:found,expected_samples:2*proofViews.length-(host.result_in_place ? 0 : 1)+actionLenses.length,
                       basis:host.basis,title:host.heading_text,
                       mode:host.dense && !host.heading_text ? "dense_unheaded_source" : host.embedded ? "embedded_original_host" :
                          host.result_in_place ? "same_original_surface" : "separate_original_result"};
        }
        let inspected=null;
        if (d?.native_inspection) {
            const plan=d.native_inspection;
            const samples=[];
            const frames=[Math.ceil((s.start+plan.settle_s)*b.fps),
                Math.ceil((s.start+s.dur)*b.fps-1e-7)-1];
            const root=document.getElementById(s.id);
            for (const frame of new Set(frames)) {
                window.__seek(frame);
                for (const pane of plan.views) {
                    const image=root.querySelector(`[data-native-inspection="${pane.label_index}"] img`);
                    if (!image?.complete || !image.naturalWidth || +getComputedStyle(root).opacity<.98) continue;
                    const media=image.closest(".kf-demo-media");
                    if (+getComputedStyle(media).opacity<.98) continue;
                    const r=image.getBoundingClientRect(), v=media.getBoundingClientRect();
                    const [x,y,w,h]=pane.native_rect;
                    const roi=[Math.ceil(r.left+x*r.width),Math.ceil(r.top+y*r.height),
                               Math.floor(r.left+(x+w)*r.width),Math.floor(r.top+(y+h)*r.height)];
                    const source_index=Number(image.dataset.inspectionSource);
                    if (!Number.isInteger(source_index) || roi[0]<Math.floor(v.left) || roi[1]<Math.floor(v.top)
                        || roi[2]>Math.ceil(v.right) || roi[3]>Math.ceil(v.bottom) ||
                        roi[0]<0 || roi[1]<0 || roi[2]>b.size[0] || roi[3]>b.size[1]) continue;
                    samples.push({frame,source_index,box:roi,plane:[r.left,r.top,r.right,r.bottom],
                                  visible_aperture:[v.left,v.top,v.right,v.bottom],
                                  label_index:pane.label_index,native_rect:pane.native_rect});
                }
            }
            inspected={expected_samples:2*plan.views.length,samples,
                       subpixel_original_plane:plan.retain_native_stage===true};
        }
        let detail = null;
        if (d?.detail) {
            const next = b.shots[b.shots.indexOf(s) + 1];
            const boundary = Math.ceil(next.start * b.fps - 1e-7);
            const start = Math.ceil((s.start + d.detail.start_s) * b.fps);
            const final = Math.round(b.duration * b.fps) - 1;
            const expected = [[start,false], [boundary-1,false], [boundary,true], [final,true]]
                .filter(([frame],i,all) => frame>=start && frame<=final
                    && all.findIndex(([f])=>f===frame)===i);
            const proof = [];
            for (const [frame, close] of expected) {
                window.__seek(frame);
                const root = document.getElementById(close ? next.id : s.id);
                const image = root.querySelector(close ? 'img[data-witness-handoff]' : '.kf-demo-media img:not([hidden])');
                const view = image?.closest('.kf-demo-media');
                if (!image?.complete || !image.naturalWidth || !view || (!close && view.dataset.resultDetail !== '1')) continue;
                const a = view.getBoundingClientRect(), surface = image.getBoundingClientRect();
                const [rx,ry,rw,rh] = d.detail.protected_rect;
                const box = [Math.ceil(surface.left+rx*surface.width), Math.ceil(surface.top+ry*surface.height),
                             Math.floor(surface.left+(rx+rw)*surface.width), Math.floor(surface.top+(ry+rh)*surface.height)];
                if (box[0] < Math.floor(a.left) || box[1] < Math.floor(a.top)
                    || box[2] > Math.ceil(a.right) || box[3] > Math.ceil(a.bottom)) continue;
                if (+getComputedStyle(root).opacity < .97 || +getComputedStyle(image).opacity < .97) continue;
                proof.push({frame, box, src:image.getAttribute('src')});
            }
            const before = proof.find(p=>p.frame===boundary-1);
            const after = proof.find(p=>p.frame===boundary);
            const end = proof.find(p=>p.frame===final);
            const same = proof.length === expected.length && proof.length >= 3 &&
                         before && after && end && before.src === after.src && after.src === end.src &&
                         proof.every(p => p.box.every((v,i) => Math.abs(v-proof[0].box[i])<=1));
            detail = {required_read_s:d.outcome_read_s, ready_s:start/b.fps, held_s:(final-start+1)/b.fps,
                      same_surface:same, samples:proof.map(({frame,box})=>({frame,box}))};
        }
        let pairedOutcome = null, closingFocus = null;
        if (d?.paired_close) {
            const following = b.shots[b.shots.indexOf(s)+1];
            const boundary = Math.ceil(following.start*b.fps-1e-7);
            const start = Math.ceil((s.start+(d.entry_hold_s || 0)+d.result_sample_s-d.play_in_s)*b.fps-1e-7);
            const final = Math.round(b.duration*b.fps)-1;
            const focus=following.params?.closing_art?.focus;
            const settled=focus ? Math.ceil((following.start+focus.settle_s)*b.fps+1e-7) : final;
            pairedOutcome = d.paired_close.panes.map(pane => {
                const retire=focus && pane.role==="control";
                const lead=focus && pane.role==="result";
                const wants=[[start,false],[boundary-1,false],[boundary,true]];
                if (!retire) wants.push([final,true]);
                if (lead) wants.push([settled,true]);
                const points=wants.filter(([f],i,all)=>f>=start && f<=final && all.findIndex(p=>p[0]===f)===i);
                const proof=[];
                for (const [frame,closing] of points) {
                    window.__seek(frame);
                    const root = document.getElementById(closing ? following.id : s.id);
                    const selector = `[data-source-pane="${pane.role}"] img`;
                    const image = root.querySelector(closing ? selector : selector+":not([hidden])");
                    if (!image?.complete || !image.naturalWidth || +getComputedStyle(root).opacity < .97) continue;
                    const r = image.getBoundingClientRect(), media=image.closest(".kf-demo-media");
                    if (+getComputedStyle(media).opacity < .97) continue;
                    const view=media.getBoundingClientRect();
                    const [x,y,w,h] = pane.protected_rect;
                    const box = [Math.ceil(r.left+x*r.width),Math.ceil(r.top+y*r.height),
                                 Math.floor(r.left+(x+w)*r.width),Math.floor(r.top+(y+h)*r.height)];
                    if (box[0]<Math.floor(view.left) || box[1]<Math.floor(view.top)
                        || box[2]>Math.ceil(view.right) || box[3]>Math.ceil(view.bottom)
                        || box[0]<0 || box[1]<0 || box[2]>b.size[0] || box[3]>b.size[1]) continue;
                    const src=image.getAttribute("src");
                    const plane=[r.left,r.top,r.right,r.bottom];
                    let position_error=0;
                    if (lead && frame>=settled) {
                        const [a,bv,c,e]=focus.pane.viewport;
                        position_error=Math.max(...[view.left-a*b.size[0],view.top-bv*b.size[1],
                            view.right-(a+c)*b.size[0],view.bottom-(bv+e)*b.size[1]].map(Math.abs));
                    }
                    proof.push({frame,box,src,plane,source_index:s.params.clip.frames.indexOf(src),position_error});
                }
                const prev=proof.find(p=>p.frame===boundary-1), next=proof.find(p=>p.frame===boundary);
                const terminal=proof.find(p=>p.frame===(retire ? boundary : final));
                const samePose=proof.filter(p=>!lead || p.frame<=boundary).every(p=>
                    p.box.every((v,i)=>Math.abs(v-proof[0].box[i])<=1));
                const same=proof.length===points.length && proof.length>=3 && prev && next && terminal &&
                           prev.src===next.src && next.src===terminal.src && samePose;
                if (lead) {
                    const endProof=proof.find(p=>p.frame===settled);
                    const cutError=prev && next ? Math.max(...prev.plane.map((v,i)=>Math.abs(v-next.plane[i]))) : 999;
                    const arrival=Math.max(endProof?.position_error ?? 999,terminal?.position_error ?? 999);
                    const checks=[prev,next,endProof,terminal].filter(p=>p && p.source_index>=0);
                    closingFocus={seam_px:+cutError.toFixed(3),arrival_px:+arrival.toFixed(3),
                        basis:"authentic_result_closing_focus",
                        ok:same && !!endProof && endProof.src===next.src && checks.length===4 && cutError<=1.1 && arrival<=1.1,
                        samples:checks.map(({frame,box,plane,source_index})=>({frame,box,plane,source_index}))};
                }
                return {role:pane.role,required_read_s:d.outcome_read_s,ready_s:start/b.fps,
                        held_s:((retire ? boundary : final)-start+1)/b.fps,
                        same_surface:same,samples:proof.map(({frame,box})=>({frame,box}))};
            });
        }
        let panel = null;
        if (d?.panel_handoff) {
            const h = d.panel_handoff;
            const next = b.shots.find(n => n.id === h.next_shot);
            const boundary = Math.ceil(next.start * b.fps - 1e-7);
            const expected = [
                [Math.floor((s.start + h.from_s) * b.fps), false],
                [Math.round((s.start + (h.motion_s + h.until_s)/2) * b.fps), false],
                [boundary-1, false],
                [boundary, true],
            ];
            const proof = [];
            for (const [frame, incoming] of expected) {
                window.__seek(frame);
                const root = document.getElementById(incoming ? next.id : s.id);
                const sel = incoming ? '.kf-demo-media img:not([hidden])' : '[data-source-pane="result"] img';
                const image = root.querySelector(sel);
                const view = image?.closest('.kf-demo-media');
                if (!image?.complete || !image.naturalWidth || !view || +getComputedStyle(root).opacity < .97
                    || +getComputedStyle(view).opacity < .97) continue;
                const a = view.getBoundingClientRect(), surface = image.getBoundingClientRect();
                if (Math.abs((surface.width/surface.height)/(image.naturalWidth/image.naturalHeight)-1) > .012) continue;
                const [x,y,w,h] = d.paired_panels[1].protected_rect;
                const box = [Math.ceil(surface.left+x*surface.width), Math.ceil(surface.top+y*surface.height),
                             Math.floor(surface.left+(x+w)*surface.width), Math.floor(surface.top+(y+h)*surface.height)];
                if (box[0] < Math.floor(a.left) || box[1] < Math.floor(a.top)
                    || box[2] > Math.ceil(a.right) || box[3] > Math.ceil(a.bottom)) continue;
                proof.push({frame,box});
            }
            const previous = proof.find(p => p.frame === boundary-1);
            const following = proof.find(p => p.frame === boundary);
            const unsafe_motion_frames=[];
            const first_motion=Math.max(0,Math.ceil((s.start+h.from_s)*b.fps-1e-7));
            const root=document.getElementById(s.id);
            for (let n=first_motion;n<boundary;n++) {
                window.__seek(n);
                const im=root.querySelector('[data-source-pane="result"] img');
                const view=im?.closest(".kf-demo-media");
                if (!view || !im.complete || !im.naturalWidth || +getComputedStyle(view).opacity<.97) {
                    unsafe_motion_frames.push(n);
                    continue;
                }
                const v=view.getBoundingClientRect(),p=im.getBoundingClientRect();
                const [x,y,w,h]=d.paired_panels[1].protected_rect;
                const edges=[p.left+x*p.width,p.top+y*p.height,
                    p.left+(x+w)*p.width,p.top+(y+h)*p.height];
                const epsilon=.55; // DOM projection and antialiasing, not content crop allowance
                if (v.left < -epsilon || v.top < -epsilon || v.right > b.size[0]+epsilon
                    || v.bottom > b.size[1]+epsilon || edges[0]<v.left-epsilon
                    || edges[1]<v.top-epsilon || edges[2]>v.right+epsilon || edges[3]>v.bottom+epsilon)
                    unsafe_motion_frames.push(n);
            }
            panel = {boundary, samples: proof,path_checked_frames:Math.max(0,boundary-first_motion),unsafe_motion_frames,
                     same_view: proof.length === 4 && previous && following &&
                     following.box.every((v,i) => Math.abs(v - previous.box[i]) <= 1)};
        }
        let split = null;
        if (d?.split_entry?.pinned_hero) {
            const boundary=Math.ceil(s.start*b.fps-1e-7);
            const settled=boundary+Math.ceil(d.split_entry.settled_s*b.fps+1e-7);
            const oldRoot=document.getElementById(d.split_entry.from_shot);
            const newRoot=document.getElementById(s.id);
            const hero=d.paired_panels.find(p=>p.role==="result");
            const support=d.paired_panels.find(p=>p.role==="control");
            const raw=[];
            const targets=[
                [boundary-1,oldRoot,"img[data-hero-source]",hero,"heroSource"],
                [boundary,newRoot,'[data-source-pane="result"] img[data-demo-frame]',hero,"demoFrame"],
                [settled,newRoot,'[data-source-pane="result"] img[data-demo-frame]',hero,"demoFrame"],
                [settled,newRoot,'[data-source-pane="control"] img[data-demo-frame]:not([hidden])',support,"demoFrame"],
            ];
            for (const [frame,root,selector,pane,index] of targets) {
                window.__seek(frame);
                const image=root.querySelector(selector);
                if (!image?.complete || !image.naturalWidth || +getComputedStyle(root).opacity<.98) continue;
                const r=image.getBoundingClientRect(), media=image.closest(".kf-demo-media");
                if (+getComputedStyle(media).opacity<.97) continue;
                const view=media.getBoundingClientRect();
                const [x,y,w,h]=pane.protected_rect;
                const box=[Math.ceil(r.left+x*r.width),Math.ceil(r.top+y*r.height),
                           Math.floor(r.left+(x+w)*r.width),Math.floor(r.top+(y+h)*r.height)];
                const source_index=Number(image.dataset[index]);
                if (!Number.isInteger(source_index) || box[0]<Math.floor(view.left) || box[1]<Math.floor(view.top) ||
                    box[2]>Math.ceil(view.right) || box[3]>Math.ceil(view.bottom) ||
                    box[0]<0 || box[1]<0 || box[2]>b.size[0] || box[3]>b.size[1]) continue;
                const [vx,vy,vw,vh]=pane.viewport;
                const arrival=Math.max(...[view.left-vx*b.size[0],view.top-vy*b.size[1],
                    view.right-(vx+vw)*b.size[0],view.bottom-(vy+vh)*b.size[1]].map(Math.abs));
                raw.push({frame,box,plane:[r.left,r.top,r.right,r.bottom],source_index,arrival});
            }
            const seam=raw.length===4 ? Math.max(...raw[0].plane.map((v,i)=>Math.abs(v-raw[1].plane[i]))) : 999;
            const arrival=Math.max(999*(raw.length!==4),...raw.map(p=>p.arrival));
            split={seam_px:+seam.toFixed(3),arrival_px:+arrival.toFixed(3),
                   samples:raw.map(({arrival,...probe})=>probe),ok:raw.length===4 && seam<=1.1 && arrival<=1.1,
                   basis:"pinned_original_companion"};
        } else if (d?.split_entry) {
            const boundary = Math.ceil(s.start*b.fps-1e-7);
            const settled = Math.ceil((s.start+d.split_entry.settled_s)*b.fps+1e-6);
            window.__seek(boundary-1);
            const prev = document.getElementById(d.split_entry.from_shot);
            const prior = [...prev.querySelectorAll('.kf-demo-media img[data-demo-frame]:not([hidden])')]
                .find(img=>!img.closest('.kf-demo-media').hidden);
            const full = prior?.getBoundingClientRect();
            const samples = [];
            let seam=0, arrival=0;
            for (const frame of [boundary,settled]) {
                window.__seek(frame);
                for (const p of d.paired_panels) {
                    const image=document.getElementById(s.id).querySelector(
                        `[data-source-pane="${p.role}"] img[data-demo-frame]:not([hidden])`);
                    if (!image?.complete || !image.naturalWidth || !full) continue;
                    const r=image.getBoundingClientRect(), view=image.closest('.kf-demo-media').getBoundingClientRect();
                    if (frame===boundary) seam=Math.max(seam,
                        ...[r.left-full.left,r.top-full.top,r.right-full.right,r.bottom-full.bottom].map(Math.abs));
                    else {
                        const [x,y,w,h]=p.viewport;
                        arrival=Math.max(arrival,...[view.left-x*b.size[0],view.top-y*b.size[1],
                                view.right-(x+w)*b.size[0],view.bottom-(y+h)*b.size[1]].map(Math.abs));
                    }
                    const [x,y,w,h]=p.protected_rect;
                    const box=[Math.ceil(r.left+x*r.width),Math.ceil(r.top+y*r.height),
                               Math.floor(r.left+(x+w)*r.width),Math.floor(r.top+(y+h)*r.height)];
                    if (box[0]<Math.floor(view.left) || box[1]<Math.floor(view.top)
                        || box[2]>Math.ceil(view.right) || box[3]>Math.ceil(view.bottom)
                        || box[0]<0 || box[1]<0 || box[2]>b.size[0] || box[3]>b.size[1]) continue;
                    samples.push({frame,box,plane:[r.left,r.top,r.right,r.bottom],
                        source_index:Number(image.dataset.demoFrame)});
                }
            }
            split = {seam_px:+seam.toFixed(3),arrival_px:+arrival.toFixed(3),samples,
                     ok:samples.length===4 && seam<=1.1 && arrival<=1.1};
        }
        const navigation = d?.pre_navigation_panels ? {
            before: [...new Set(samples.filter(p=>p.navigation_phase==="before").map(p=>p.source_index))],
            after: [...new Set(samples.filter(p=>p.navigation_phase==="after").map(p=>p.source_index))],
            corroborated: d.observed_navigation === true
        } : null;
        return {shot_id: s.id, visible_samples: fractions.length, distinct_frames: indices.size, samples,
                ...(navigation ? {native_navigation:navigation} : {}),
                ...(split ? {split_entry:split} : {}),
                ...(inspected ? {native_inspection:inspected} : {}),
                ...(hostProof ? {native_host_context:hostProof} : {}),
                ...(coherentEvidence ? {coherent_proof:coherentEvidence} : {}),
                min_visible_fraction: fractions.length ? +Math.min(...fractions).toFixed(4) : 0,
                ...(detail ? {detail} : {}), ...(panel ? {panel_handoff:panel} : {}),
                ...(pairedOutcome ? {paired_outcome:pairedOutcome} : {}),
                ...(closingFocus ? {closing_focus:closingFocus} : {})};
    });
}"""


def probe(html: Path, size, gpu: bool = True) -> dict:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser, page = _open(p, html, size, gpu)
        info = page.evaluate("({events: window.__events, duration: window.__duration, messages: window.__messages})")
        info["product_motion"] = page.evaluate(_PRODUCT_MOTION_PROBE)
        info["gpu"] = page.evaluate("""() => { const c = document.createElement('canvas').getContext('webgl');
            const d = c && c.getExtension('WEBGL_debug_renderer_info'); return d ? c.getParameter(d.UNMASKED_RENDERER_WEBGL) : null; }""")
        browser.close()
    return info


def has_nvenc() -> bool:
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20).stdout
        return "h264_nvenc" in out
    except Exception:  # noqa: BLE001
        return False


def encode(frames_dir: Path, fps: float, out: Path, nvenc: bool | None = None) -> Path:
    nvenc = has_nvenc() if nvenc is None else nvenc
    codec = (["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", "18", "-b:v", "0"] if nvenc
             else ["-c:v", "libx264", "-preset", "medium", "-crf", "18"])
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(frames_dir / "f_%05d.png"),
           *codec, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode and nvenc:   # NVENC busy or missing at runtime: software encode
        return encode(frames_dir, fps, out, nvenc=False)
    if r.returncode:
        raise RuntimeError(r.stderr.strip())
    return out


def render(html: Path, size, fps: float, duration: float, out_dir: Path, *, workers: int | None = None,
           samples: int = 16, shutter: float = 0.5, gpu: bool = True, frames: list[int] | None = None) -> dict:
    workers = _render_workers(workers)
    out_dir = Path(out_dir)
    frames_dir = out_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    t0 = time.time()
    info = probe(html, size, gpu)
    n = int(round(duration * fps))
    frames = list(range(n)) if frames is None else frames
    chunks = [frames[i::workers] for i in range(workers)]   # interleaved: equal load across busy and still parts
    jobs = [{"html": str(html), "size": list(size), "frames": c, "samples": samples, "shutter": shutter,
             "frames_dir": str(frames_dir), "gpu": gpu} for c in chunks if c]
    stats = {"frames": 0, "samples": 0, "blurred": 0}
    with ProcessPoolExecutor(len(jobs)) as ex:
        for s in ex.map(_worker, jobs):
            for k in stats:
                stats[k] += s[k]
    stats.update(render_s=round(time.time() - t0, 1), workers=len(jobs), gpu_renderer=info.get("gpu"))
    result = {"frames_dir": str(frames_dir), "events": info["events"], "messages": info["messages"],
              "product_motion": info["product_motion"],
              "duration": duration, "fps": fps, "stats": stats}
    (out_dir / "render.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result
