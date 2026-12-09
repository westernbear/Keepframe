# Pro SaaS launch videos — reference corpus, measurements, and grammar

Date: 2026-12-09 · Machine: Windows 11, RTX 4070 SUPER · Research only — clips live in gitignored `eval/refs/launch/`, never committed.

Tags: **[measured]** = computed from the downloaded file by `eval/refs/launch/measure.py` (or ffmpeg loudnorm) · **[read]** = my read of the contact sheet / page · **[page]** = claim from the linked article, not re-verified frame by frame.

## 1. Corpus (31 publicly viewable launch / demo / promo motion pieces)

All lengths/aspects re-checked with yt-dlp metadata on 2026-12-09. "DL" = downloaded into `eval/refs/launch/` (§2).

| # | Product · title | Length | Aspect | Link | Notes |
|---|---|---|---|---|---|
| 1 | Linear · Introducing Linear Agent | 55 s | 2:1 | https://www.youtube.com/watch?v=mRql2VJ99gM | DL. Dark tilted UI plane, typed prompts, ends "Linear. At your command." [read] No voiceover [page] |
| 2 | Linear · Introducing Linear For Agents | 33 s | 16:9 | https://www.youtube.com/watch?v=sbwOQV5zY34 | Short feature film, UI-as-hero [page] |
| 3 | Linear · Introducing Linear Diffs | 52 s | 16:9 | https://www.youtube.com/watch?v=7gZBxBTapDQ | Tilted close crops of code-review UI, logo outro [page] |
| 4 | Linear · Introducing Linear Releases | 30 s | 2:1 | https://www.youtube.com/watch?v=6dIwFoQ0eVg | Abstract branching lines, feature name types itself [page] |
| 5 | Linear · Introducing Code Intelligence | 34 s | 16:9 | https://www.youtube.com/watch?v=eKDf7I0TYpg | News stated inside the product's own input box [page] |
| 6 | Linear · Introducing Linear Mobile | 54 s | 16:9 | https://www.youtube.com/watch?v=xZJZJ7G0J8Y | Real phone in hand, camera push-ins for gestures, QR outro [page] |
| 7 | Linear · Introducing Dashboards in Linear | 44 s | 2:1 | https://www.youtube.com/watch?v=8Njlv_LwlQM | −2:1 crop like #1/#4 [measured metadata] |
| 8 | Vercel · Introducing v0: Generative UI | 48 s | 16:9 | https://www.youtube.com/watch?v=By9wCB9IZp0 | DL. White ground, prompt bar types the demo, logo draws itself [read] |
| 9 | Vercel · Vercel Ship 2025 teaser | 29 s | 16:9 | https://www.youtube.com/watch?v=vbhNyRNNYjc | Event teaser [metadata] |
| 10 | Notion · Introducing Notion 3.0: Agents | 90 s | 16:9 | https://www.youtube.com/watch?v=R1cF4T4lgI4 | DL. Light ground, blue frame, agent characters, typed prompt, CTA outro [read] |
| 11 | Notion · Introducing the new Notion AI | 57 s | 16:9 | https://www.youtube.com/watch?v=S92KX8-Hmlc | Headline card every ~10 s, "try free" CTA [page] |
| 12 | Notion · Introducing Notion AI (2022) | 85 s | 16:9 | https://www.youtube.com/watch?v=FElBbgnNtVA | Narrated, product at 0.5 s, waitlist ending [page] |
| 13 | Notion · 5 tips for Custom Agents | 67 s | 9:16 | https://www.youtube.com/watch?v=MbWtqeqzMHM | DL. Vertical presenter + screen demos, "Tip N" cards [read] |
| 14 | Raycast · New Raycast. Coming 2026 | 39 s | 16:9 | https://www.youtube.com/watch?v=Mi173xGb0ZA | DL. Black silk ground, extreme close-ups of search box, text-list outro [read] |
| 15 | Raycast · It's out | 161 s | 16:9 | https://www.youtube.com/watch?v=uJ70iGerYzE | Long-form talking piece — outlier above 60 s [page] |
| 16 | Figma · All the launches at Config 2025 | 82 s | 16:9 | https://www.youtube.com/watch?v=NHodnYFUT_I | DL. Fast montage, one title card per launch, "All in Figma" [read] |
| 17 | Figma · All the Launches at Config 2024 | 80 s | 16:9 | https://www.youtube.com/watch?v=0wCIP2Ox-EQ | Same recap grammar as #16 [page] |
| 18 | Cursor · Introducing Cursor 2.0 | 64 s | 16:9 | https://www.youtube.com/watch?v=An8IM-kPyms | Re-upload (channel "Grok Build"); music-only, product ~12 s [page] |
| 19 | Cursor · Introducing Cursor 3 | 90 s | 16:9 | https://www.youtube.com/watch?v=UxbULt_hCdA | Re-upload; founders on camera [page] |
| 20 | Framer · That's Framer | 38 s | 16:9 | https://www.youtube.com/watch?v=8AHPXm9Y6mI | DL. Blue liquid shape edited live, Publish-button click climax [read] |
| 21 | Framer · Framer F1 | 31 s | 9:16 | https://www.youtube.com/watch?v=5Ai511vNdtY | DL. 3D keyboard product film, orbiting camera [read] |
| 22 | Framer · The wait is over. Framer F1 starts shipping today | 25 s | 9:16 | https://www.youtube.com/watch?v=0PgvHAmnBaU | Vertical ship announcement [metadata] |
| 23 | The Browser Company · Arc 1.0 \| Everything or nothing | 34 s | ~1.55:1 | https://www.youtube.com/watch?v=n5Vwrj1gEWs | Brand film, product-light [page] |
| 24 | The Browser Company · Arc on Windows. Download now. | 37 s | 16:9 | https://www.youtube.com/watch?v=LJQsAOon6og | Direct CTA title [metadata] |
| 25 | Granola · Say hello to Recipes | 43 s | 16:9 | https://www.youtube.com/watch?v=ekSyfD7uoiU | Feature intro short [metadata] |
| 26 | Loom · Introducing Loom AI | 47 s | ~16:9 | https://www.youtube.com/watch?v=apqd3aEMnuY | ~5 s per feature with own caption [page] |
| 27 | Stripe · Stripe Sessions 2024 | 109 s | 16:9 | https://www.youtube.com/watch?v=KH0_HM6e66w | Event opening film [metadata] |
| 28 | Zelios (studio) · LangEase SaaS launch ad | 33 s | 16:9 | https://www.youtube.com/watch?v=SgmuplXU2iY | Studio portfolio piece [metadata] |
| 29 | Solair (studio) · Workly explainer | 28 s | 16:9 | https://www.youtube.com/watch?v=YMWbH7xrTHk | Studio portfolio piece [metadata] |
| 30 | Motion Swell (studio) · SaaS Product Demo (UI Animation) | 21 s | 16:9 | https://www.youtube.com/watch?v=uwAnvbtIjrg | UI-animation demo [metadata] |
| 31 | Motion The Agency · Tech/SaaS/UI sizzle reel | 57 s | 16:9 | https://www.youtube.com/watch?v=MF5yn0Jhg9A | Agency sizzle [metadata] |

Roundups used for structure/timing claims (all [page]): Launchscene measured 591 launches
(https://launchscene.app/blog/apple-linear-notion-raycast-launch-video-style), ASAP Motion 24 launches
(https://asapmotion.co/guides/saas-launch-video-examples/), Demosmith 9 launches timed by the second
(https://demosmith.ai/blog/saas-product-launch-video-examples), Hound Studio
(https://hound-studio.com/blog/22-best-product-launch-videos-2026-examples-formulas/),
TopUXDesignAgencies (https://www.topuxdesignagencies.com/blog/best-b2b-saas-launch-videos/).

Corpus shape [measured metadata + page]: 24 of 31 are 21–57 s; the over-60 s tail is talking/event
pieces (#15, #18–19, #27). ASAP's 24-video set: median ≈50 s, 20/24 ≤75 s [page]. Launchscene's
591-film library: median 71 s overall, but Linear median 34 s, Apple 64 s, Notion 76 s, Raycast 107 s
(n=6 each for the last three — portraits, not statistics) [page].

## 2. Downloaded set and measured numbers [measured]

Downloaded with yt-dlp `bv*[height<=1080]+ba/b[height<=1080]/b`, merged mp4, into
`eval/refs/launch/<slug>.mp4`. Sheets: ffmpeg `fps=2,drawtext=%{pts:hms},tile=8×N` →
`<slug>_sheet.jpg` (one frame every 0.5 s, source time burned in).
Numbers: `eval/refs/launch/measure.py` → `measure.json` (HSV 8×8×8 Bhattacharyya >0.30 **and**
grey MAE >6.0 = hard cut; motion = mean abs frame diff, 320 px grey, per second; "in motion" =
frame-pair MAE >1.5; palette = k-means k=5 on 0.5 s samples; luminance = mean grey 0–255).
`transition_peaks` is a second, diagnostic detector (MAE ≥10, ≥4× neighbours, hist ≥0.15):
it catches some gradual zooms and overcounts animated cards — see §4.

| slug | dur s | size / aspect / fps | hard cuts (c/s) | transition peaks | ASL s (median shot) | motion mean (within-shot) | in-motion | lum. mean | palette (hex · share) |
|---|---|---|---|---|---|---|---|---|---|
| linear-agent | 54.85 | 1920×960 · 2.00 · 60 | 4 (0.07) | 6 | 10.97 (9.75) | 0.47 (0.45) | 0.087 | 13.2 | #010101 .41 · #0d0e10 .36 · #191c20 .21 · #525557 .02 · #a8aaac .01 |
| vercel-v0 | 47.47 | 1920×1080 · 1.78 · 60 | 0 (0.00) | 0 | 47.47 (47.47) | 0.60 (0.60) | 0.136 | 242.2 | #ffffff .93 · #1e1e1e .03 · #dcdede .02 · #010101 .02 · #787f8d .01 |
| notion-agents | 90.00 | 1920×1080 · 1.78 · 24 | 13 (0.14) | 17 | 6.43 (5.33) | 1.69 (1.51) | 0.221 | 240.4 | #ffffff .58 · #f6f6f3 .35 · #0b7de4 .04 · #1d1c1b .01 · #9e9996 .01 |
| notion-agents-v | 66.98 | 608×1080 · 0.56 · 24 | 26 (0.39) | 22 | 2.91 (2.67) | 3.96 (2.71) | 0.449 | 180.6 | #f8f6f5 .56 · #b3978a .18 · #4a241b .10 · #060202 .09 · #8e6358 .07 |
| raycast-2026 | 38.53 | 1920×1080 · 1.78 · 30 | 7 (0.18) | 9 | 4.82 (4.78) | 1.85 (1.64) | 0.235 | 24.7 | #030303 .55 · #181818 .26 · #333232 .11 · #676461 .04 · #a9a8a2 .04 |
| framer-thats | 37.46 | 1920×1080 · 1.78 · 24 | 9 (0.24) | 5 | 3.75 (3.10) | 4.43 (4.07) | 0.630 | 18.0 | #020203 .74 · #111d38 .16 · #0569c5 .06 · #826b69 .03 · #e7e9eb .02 |
| framer-f1-v | 31.33 | 608×1080 · 0.56 · 30 | 2 (0.06) | 0 | 10.44 (6.40) | 5.01 (4.89) | 0.670 | 12.5 | #010101 .88 · #22262c .06 · #aec7db .03 · #6c6e72 .02 · #1267ab .02 |
| figma-config25 | 81.12 | 1920×1080 · 1.78 · 24 | 59 (0.73) | 81 | 1.35 (1.25) | 6.53 (4.54) | 0.382 | 141.9 | #211914 .33 · #f1eff5 .27 · #dfd4ad .18 · #858c91 .17 · #db700f .05 |

Audio [measured, ffmpeg loudnorm]: integrated loudness −29.0 LUFS (linear-agent, ambient) …
−13.2 (raycast-2026), most others −15…−18; true peak ≤+0.3 dBTP except framer-f1-v (+2.0, hot
vertical). LRA 3.2 (framer-thats, steady music bed) … 15.4 (raycast-2026). Tempo estimate
(spectral-flux autocorrelation, low confidence, half/double-time ambiguity): framer-thats ≈152 BPM,
framer-f1-v ≈161, vercel-v0 and notion-agents-v ≈199; figma/notion reads ≈60–65 (likely half-time
of ~120–130). Linear-agent: no reliable pulse (ambient) [measured-estimate].

Per-clip motion profile [measured]: within-shot motion is bursty in every clip — e.g. figma-config25
spikes to 12–27/s in montage seconds and ~0 in title holds; linear-agent never exceeds 2.6/s (slow
camera + typed text); framer-f1-v sustains 5–20/s (continuous 3D orbit). Full per-second arrays in
`measure.json`.

## 3. The grammar (synthesis)

**Structure** [page + read]: (1) *Hook/name in the first ~5 s* — median 4.5 s to state what's new
across Demosmith's 9 [page]; Linear/Framer open directly on product or logo. (2) *Product reveal by
~8–16 s* (median 8 s; 8/9 within 16 s) [page]. (3) *One job, watched end-to-end* — a single task in
the real UI (Linear Agent: prompt → issue list → spec; Notion Agents: prompt → bug tracker) [read/page].
(4) *Feature beats* — one idea per beat, 5–10 s each, each opened by a headline card or a zoom
(Notion AI 2024: new feature every ~10 s) [page]. (5) *Scale/social-proof beat near the end* —
wall of agents (Notion), grid of generated results (v0), montage of launches (Figma); stats are rare
and small (Framer F1 key counts 5→252→"14.5k" on the device screen) [read]. (6) *Outro ≤5 s*:
logo (drawn, typed, or faded) + optional one-line tagline + URL/CTA. Only ~2/6 visible endings in
Demosmith's set actually ask for anything; Notion is the exception (every film has a CTA in
Launchscene's n=6) [page].

**Pacing** [measured]: hard-cut ASL is meaningless on continuous pieces, so read it with the sheet:
montage grammar = ASL 1.3 s, 0.7 cuts/s (Figma); screen-demo grammar = median shot 2.7–5.3 s,
0.14–0.39 cuts/s (Notion, Raycast); continuous-camera grammar = 0–2 hard cuts in 31–55 s with the
"cuts" replaced by zooms (Linear, Vercel, Framer F1). In-motion fraction: 0.09 (Linear, near-still
camera) … 0.67 (Framer F1, perpetual orbit). Target for a new generator: pick one grammar per
reference; do not average them.

**Transitions** [read]: continuous push-in/zoom into a UI region is the house transition (Linear,
Raycast close crops, Vercel prompt→result); hard cuts are reserved for beat changes (Figma cards,
Notion state changes "Thinking"→"Crafting"); logo outros use draw-on (Vercel triangle), type-out
(Linear "Linear. At your command."), or fade (Raycast diamond, Framer mark). Wipes/masks appear as
cards sliding in Figma's montage, not as full-screen templates.

**Type** [read]: one line at a time, large, sentence-case, on the product's ground colour; prompts
are *typed inside the real input box* (Linear, Vercel, Notion) so type doubles as demo; feature
names become title cards ("Figma Sites", "Figma Make/Draw/Buzz"); end cards are logo + at most one
short line. No lower-third paragraphs, no subtitles-as-story except the vertical presenter clips.

**UI treatment** [read]: five treatments recur — (a) *tilted plane in perspective* on a dark void
(Linear); (b) *flat capture with a brand frame* (Notion's blue border, Vercel's white page);
(c) *extreme close crop* that fills the frame with one widget (Raycast search box/emoji grid);
(d) *cursor as actor* — clicks Publish (Framer, ~32 s), opens panels (Figma), summons agents
(Notion); (e) *3D product orbit* for hardware-ish launches (Framer F1 keyboard). Floating-card
montages (Figma, Vercel results grid) are used for the scale beat, never as the main grammar.

**Camera / VFX** [read]: slow push-ins and lateral drifts on a locked-off plane (Linear); orbiting
product shots with rim light (Framer F1); otherwise the camera is static and the *UI* moves (typing,
scrolling, state changes). The sheets look clean — no visible film grain or heavy glow in these
eight; depth comes from perspective tilt and drop shadows, glow only on outro logos (Linear).
Motion blur is implied by fast zooms in the montage pieces rather than smeared frames [read].

**Colour** [measured]: strongly bimodal. Dark grammar: mean luminance 12–25, top colour near-black
with 41–88% share, one brand accent ≤6% (Framer blue #1267ab, Raycast greys). Light grammar:
luminance 141–242, white 58–93% share, one accent (Notion blue #0b7de4 at 4%). Figma is the
exception — a true multi-colour montage (top share only 33%). Generator rule: background = the
reference's dominant colour; accent ≤~6% of pixels.

**Sound** [measured + page]: music-led, mostly voice-free (5/9 in Demosmith, 5/6 Linear films)
[page]; loudness clusters −15…−18 LUFS with peaks ≈0 dBTP, i.e. a −14 LUFS master with headroom
fits; Linear's ambient bed (−29 LUFS) is the deliberate exception. Tempo estimates 150–200 BPM for
the energetic shorts [measured-estimate]. Cuts/transitions land on beats and UI events (clicks,
pops, risers into reveals) [read]; verticals are louder/hotter (Framer F1 −6.8 LUFS) — normalise
per platform, don't copy the level.

Aspect: 16:9 default; 2:1 for Linear's premium crops; 9:16 verticals reframe the same grammar
(presenter + screen, or product orbit) rather than centre-cropping the 16:9 cut [measured/read].

## 4. Read-vs-measure disagreements (kept, per CLAUDE.md §1)

| Clip | Read (sheet) | Measure | Resolution |
|---|---|---|---|
| vercel-v0 | ~6 clear transitions (logo→prompt→build→code→grid→outro) | 0 hard cuts, 0 peaks, ASL 47.5 s | Transitions are continuous zooms on a white ground; histogram detector correctly says "no hard cuts". Use read for shot count. |
| linear-agent | ~8 scene changes | 4 hard cuts, 6 peaks | Half the changes are slow zooms/dissolves inside one plane; peaks catch 2 more. |
| figma-config25 | fast card montage throughout | 59 hard cuts vs 81 peaks | Peaks overcount animated title cards; strict count matches the sheet better. |
| framer-f1-v | many camera moves, 2–3 obvious scene changes | 2 hard cuts, 0 peaks | Agreement: it's one continuous 3D shot sequence, not cuts. ASL 10.4 s overstates edit pace. |
| notion-agents(-v) | state-change beats every few seconds | 13/26 hard cuts, 17/22 peaks | Detectors agree within noise; vertical cuts more often (presenter/screen alternation). |

## 5. Reproduction

```powershell
cd eval\refs\launch
yt-dlp -f "bv*[height<=1080]+ba/b[height<=1080]/b" --merge-output-format mp4 -o <slug>.mp4 <url>
# sheet: ffmpeg -i <slug>.mp4 -filter_script:v <slug>.ffscript -frames:v 1 -q:v 3 <slug>_sheet.jpg
#   ffscript = fps=2,scale=384:-2,drawtext=...text='%{pts\:hms}'...,tile=8xN:padding=4:margin=4
.venv\Scripts\python.exe measure.py   # -> measure.json
```

Files delivered: 8 mp4 + 8 contact sheets + `measure.py` + `measure.json` in `eval/refs/launch/`
(gitignored, research only); this report at `docs/research/2026-12-09-launch-video/references.md`.
No git commit made.
