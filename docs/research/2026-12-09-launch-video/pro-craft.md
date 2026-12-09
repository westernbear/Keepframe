# Pro craft vs template: what a motion-design studio does that an automated generator must reproduce

Date: 2026-12-09 · Project: Keepframe · Scope: web research for the launch-video pipeline
(`docs/superpowers/specs/2026-12-09-launch-video-design.md`, `docs/qa/launch/README.md`).
No code was changed for this report.

**Tags on every number**

- **[S]** — stated by the cited source. The URL is inline next to it.
- **[I]** — my inference or synthesis, not stated by a source. Treat it as a hypothesis to measure.
- **[P]** — from this project's own documents or measurements.

Where a source is a vendor study with a small sample, or a third party's arithmetic on a
platform's percentages, the "Strength of evidence" section at the end says so.

---

## 0. The difference, in one paragraph

A template video is **one preset applied to N elements**: everything enters together, on the same
ease, at the same scale, for the same length, with a music bed on top. A studio film is a set of
**decisions about when each element moves, why, and what the viewer is looking at when it
happens**: elements are staged in a hierarchy, motion decelerates into rest, shots have different
jobs and therefore different lengths, the camera is already looking at the thing before it changes,
and the sound is spotted to the action rather than looped under it.

The difference is measurable, which is the point of this report. The clearest single statistic:
across 48 short ads measured frame by frame, the **median mean shot length is 0.83 s**, and a film
that was rejected outright did not make its first cut until **1.08 s** ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].
That rejection was not about speed. It was about the fact that *nobody had decided what each shot
was for*, so every shot ran until the next one was ready [S].

The template tells that follow from this:

| Tell | What it looks like | Source |
|---|---|---|
| Every element enters at once | flat, noisy, no hierarchy | [Jitter, BM-01](https://help.jitter.video/en/articles/16072573-bm-01-staggering-the-motion-trick-that-changes-everything) [S] |
| Linear or stock Easy Ease on everything | motion starts and stops abruptly, feels mechanical | [School of Motion](https://schoolofmotion.com/blog/automatic-follow-through-after-effects) [S] |
| No holds; text leaves before it is read | viewer never finishes a sentence | [Netflix timed-text guide](https://partnerhelp.netflixstudios.com/hc/en-us/articles/217350977-English-USA-Timed-Text-Style-Guide) [S] |
| Constant drift, grain, or idle motion everywhere | the eye never gets rest, so nothing stands out | [P] `docs/qa/launch/README.md`: our first outputs measured motion_frac 0.92 (grain + constant drift) against 0.08 for a calm reference |
| Template colours, type and background left as shipped | the piece looks like a product of the template, not the brand | [Gradiently](https://gradiently.design/guide/motion-graphics-templates) [S] |
| Aggressive bounce, decorative layers | "cheap" reads as a taste and restraint problem | [We Design Motion](https://wedesignmotion.com/blog/design/youtube-video-templates-that-don-t-look-templated) [S] |
| Music only; every movement gets a whoosh | no punctuation, or punctuation with no meaning | [Motion The Agency](https://www.motiontheagency.com/blog/sound-design-examples-before-after-in-motion) [S] |
| Cursor teleports, clicks with no visible affordance | the demo stops reading as a real interaction | [product-demo-director](https://github.com/SkillMedev/motion-video-direction/blob/main/skills/product-demo-director/SKILL.md) [S] |
| Letterboxed frames, mixed aspect | instantly unfinished | [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/) [S] |

---

## 1. Pre-production: the decisions that exist before any pixel moves

### 1.1 The studio pipeline

The standard 2D motion pipeline is eight stages: **brief → script and boards → styleframes →
animatic → animation → sound → review rounds → delivery** ([ArtofStyleframe](https://artofstyleframe.com/blog/motion-graphics-production-workflow/)) [S].
Each stage locks something, and a change after it is scoped as new work rather than absorbed:

| Stage | What it locks | Typical effort [S] |
|---|---|---|
| Brief / script | message, audience, length, platform, voice | ~1 week discovery and script |
| Storyboard | shot list, what each shot proves, order | ~1 week boards + styleframes |
| Styleframes | look: type, colour, texture, lighting | 3–5 days for 2D, closer to a week with a 3D look |
| Animatic | **timing**: every panel held for its final duration against scratch VO | 3–4 days |
| Animation | picture-locked render | 2–3 weeks |
| Sound | music, SFX, mix | remainder |
| Review / delivery | platform encodes, safe areas | remainder |

Three styleframes is the usual count: **opening state, busiest mid-piece shot, end card**. More
than five means the art direction has not settled ([ArtofStyleframe](https://artofstyleframe.com/blog/motion-graphics-production-workflow/)) [S].
An animatic is the storyboard cut to the recorded or scratch voiceover at real duration, so every
panel holds exactly as long as its shot will [S]. That is the stage that makes timing a decision
instead of an accident.

Studios describe the same ordering as gates. Giant Ant's process is "a series of gates ... such as
the style-frame phase, which a project is meant to pass through only once, with clients approving
work in progress at each stage" ([Made Good Designs, quoting Giant Ant](https://madegooddesigns.com/giant-ant-brand-guidelines)) [S].
Giant Ant's own framing is that "story, script, voice, pacing, sound design and music" matter as
much as "styleframes and transitions that get the applause" ([Motionographer](https://motionographer.com/2017/01/02/the-ethos-of-giant-ant)) [S].

### 1.2 Structure that real launch videos use

Launchscene measured 8,404 tech launch videos and grouped them into 170 shared structures
([Launchscene script templates](https://launchscene.app/blog/launch-video-script-template)) [S]:

- **~22 s** (88 films, median 22 s, 38% VO): product 0:00–0:03 · features and demo 0:03–0:19 · CTA 0:19–0:22.
  In the features beat: 64% kinetic type, 60% 3D mockup, 45% cursor demo.
- **~43 s** (116 films, 47% VO): hook 0:00–0:04 · product 0:04–0:08 · features/demo 0:08–0:38 · CTA 0:38–0:43.
  Features beat: 77% kinetic type, 70% 3D mockup, 55% UI zoom.
- **~71 s** (105 films, 91% VO): hook 0:00–0:04 · problem 0:04–0:23 · product 0:23–0:30 ·
  features/demo 0:30–1:05 · CTA 1:05–1:11.

The median tech launch video is **66 s**, half run **42–100 s**, and **55%** end on an explicit call
to action ([Launchscene](https://launchscene.app/blog/how-to-make-a-product-launch-video)) [S].
Brand-specific portraits over 6 films each: Linear median **34 s** (17% with voice), Notion **76 s**,
Raycast **107 s**, Apple **64 s**; all launches median **71 s** ([Launchscene](https://launchscene.app/blog/apple-linear-notion-raycast-launch-video-style)) [S].
Treat those as portraits, not statistics [S].

A useful detail for a generator: across **775** launch films the opening lasts **4.1 s** at the
median (half between 2.4 and 7.9 s), **61%** put text on screen in the first shot, and **45%** show
the product within three seconds ([Launchscene](https://launchscene.app/blog/video-hook-examples)) [S].
Asset-portrait differences: Apple uses a 3D mockup in **all 19** of its films (69% overall), Notion
shows a cursor in **all 6**, and Linear zooms into the interface in **5 of 6**
([Launchscene](https://launchscene.app/blog/apple-linear-notion-raycast-launch-video-style)) [S].

Brand placement: first brand appearance at **20–30% of runtime** is a sensible default window, on an
18 s film 3.6–5.4 s, after the hook resolves. Two measurements sit either side of it: **22%** median
first product mention across 68 competitor transcripts, and 8.7% for one luxury reference film where
a known wordmark lands at 1.3 s of 15 s as a recognition event ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].
The window itself is Sutra's synthesis, not a measurement [S]. The end card is a repeat, not an
introduction [S].

### 1.3 What an automated system must emulate

1. **A beat sheet with roles, not a shot list with templates.** Each beat names its job (hook,
   problem, product, feature, payoff, CTA) and the evidence it shows. The role determines the
   template; the template never determines the role. [I]
2. **A locked duration before look development.** Pick the film length from the target platform
   (§2.1), then allocate beats to it from a measured structure (§1.2), then lock. Everything after
   that is execution. [S] for the stage order, [I] for the implementation.
3. **A style lock from 3 frames.** Opening, busiest shot, end card, rendered at delivery resolution.
   More than five is a sign the style has not settled [S].
4. **An animatic equivalent: a timed event list.** For the generator this is the timeline itself:
   every element has an in, a hold, an out, and a sound event. If it is not in the event list it
   does not happen. [I]
5. **A gate order where changing your mind is cheap.** Script and timing disagreements must be
   resolvable from the event list before rendering, not from a finished MP4. [I]
6. **Words before pictures.** Write the copy, then plan the shots that prove it [S] ([Launchscene](https://launchscene.app/blog/launch-video-script-template)).

---

## 2. Timing

### 2.1 Shot length and film length

**Shot-length bands** from 48 short ads measured frame by frame ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S]:

| Shot length | What it can carry | What breaks |
|---|---|---|
| 0.1–0.3 s | one word, one gesture, one step of colour | anything a stranger must identify from scratch |
| 0.4–0.8 s | the workhorse: one recognisable action or product turn | two ideas in one shot |
| 0.9–1.6 s | a beat with an internal arc | a held shot with nothing happening = slideshow |
| 1.7–2.5 s | ceiling for a picture beat | generated footage without an arc |
| 2.6–3.0 s | text cards only | anything without words |
| > 3 s | a single take with a real arc | everything else |

Median mean shot length across those 48 ads: **0.83 s**; product-led films cluster at **0.13–0.35**
(the article's units for this cluster are ambiguous) [S]. A 15-second film in the same idiom lands
around **12–15 cuts** [S]. Shot length has fallen over the decades in visual media generally:
feature-film average shot length is now about **4 s**, against about 10 s in the 1950s
([SceneOS](https://sceneos.io/kb/average-shot-length/), citing Stephen Follows) [S]; action films
median **3.2 s**, drama **5.7 s**, music videos **1.72 s** [S].

**Film length by platform** (what real launch films do, not what converts best):

| Platform / format | Length | Source |
|---|---|---|
| Tech launch video (general) | median 66 s, half 42–100 s | [Launchscene](https://launchscene.app/blog/how-to-make-a-product-launch-video) [S] |
| Apple launch film | median 64 s | [Launchscene](https://launchscene.app/blog/apple-linear-notion-raycast-launch-video-style) [S] |
| Linear launch film | median 34 s | same [S] |
| 9:16 social / Reels / Shorts | 15–60 s is the common working range; TikTok's own in-feed sweet spot is 21–34 s | [Hootsuite](https://blog.hootsuite.com/social-media-video-length), [Vidova](https://vidova.ai/blog/how-long-should-a-video-ad-be) [S] |
| YouTube Shorts | 15–40 s sweet spot | [Vidpal](https://www.vidpal.ai/blog/ideal-video-length-for-every-platform) [S] |

These platform ranges describe what people make, not what performs; the sources themselves say the
launch library measures construction, not results [S].

### 2.2 Hold times for text

The rules converge from four independent directions:

| Rule | Number | Source |
|---|---|---|
| Minimum dwell per word | **0.35 s/word**, floor **1.2 s**, at full opacity (fades excluded) | [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/) [S] |
| Accessibility minimum | **13 characters/s**, i.e. 2.3 s for a 30-character line; max 30 chars/line, max 3 lines | [legibility.info](https://legibility.info/rules-for-text-in-videos) [S] |
| Netflix subtitles | **20 chars/s** adult, **17** children; 42 chars/line; min 20 frames (5/6 s), max 7 s | [Netflix](https://partnerhelp.netflixstudios.com/hc/en-us/articles/217350977-English-USA-Timed-Text-Style-Guide) [S] |
| BBC subtitles | **160–180 words/min**, ~37 chars/line | [CaptionCraft summary](https://www.captioncraft.studio/guides/subtitle-guidelines) [S] |
| Observed launch-video text | median **1.3 s** on screen, median **2 words**, median **1.3 words/s**; half 0.75–2.35 s; **31%** under 1 s; **29 text changes/min** | [Launchscene](https://launchscene.app/blog/how-long-should-text-stay-on-screen) [S] |
| Text height | median **6.7%** of frame height, half 4.1–12.2% | same [S] |
| Text behaviour while visible | **76% still**, 13% scales, 11% slides | same [S] |

The practical reconciliation [I]: hold a piece of text for `max(1.2 s, 0.35 s × words)`, never run
above ~3 words/s, and prefer a longer hold or a shorter line over smaller type. Kinetic type works
because a sentence is broken into 1–3-word beats that replace each other, not because the words fly
around [S].

### 2.3 Entrance, exit, transition durations

| Move | Duration | Source |
|---|---|---|
| Material mobile transition, typical | **300 ms** (large/complex full-screen 375 ms) | [Material 1](https://m1.material.io/motion/duration-easing.html) [S] |
| Element entering the screen | **225 ms** | same [S] |
| Element leaving the screen | **195 ms** | same [S] |
| Anything over 400 ms | "may feel too slow" | same [S] |
| Desktop | **150–200 ms** | same [S] |
| Tablet / wearable | **+30% / −30%** vs mobile | same [S] |
| M3 duration bands | short 50–200, medium 250–400, long 450–600, extra-long 700–1000 ms | [Material 3 tokens](https://m3.material.io/styles/motion/easing-and-duration/tokens-specs) [S] |
| Text reveal | **15–25 frames** | [animation principles reference](https://github.com/dylantarre/animation-principles/blob/main/docs/01-by-domain/video-motion-graphics.md) [S] |
| Logo animation | **30–60 frames** | same [S] |
| Scene transition | **10–20 frames** | same [S] |
| Lower third in / out | **12–18 / 8–12 frames** | same [S] |

Exits are about half as long as entrances in the M3 recipe ([Material 3](https://m3.material.io/styles/motion/easing-and-duration/tokens-specs)) [S] and Jitter's guidance is the
same in kind: slow-down for entrances, accelerate for exits, smooth/natural for moves within the
frame, linear only for things that never stop ([Jitter, BM-03](https://help.jitter.video/en/articles/16072578-bm-03-fix-robotic-animations-with-the-right-easing-curve)) [S].

### 2.4 Stagger

- Text: **1–2 frames per letter, 2–4 frames per word** ([kinetic typography guide](https://devsign8.com/kinetic-typography-guide)) [S].
- Lead with the main element; secondary elements follow to create hierarchy and flow
  ([Jitter, BM-01](https://help.jitter.video/en/articles/16072573-bm-01-staggering-the-motion-trick-that-changes-everything)) [S].
- In After Effects a stagger of 2 means piece 1 starts at its in point, piece 2 two frames later,
  piece 3 four frames later ([Motion Fun](https://motionfun.net/docs/spellbound/guides/prepare-for-animation)) [S].
- Practical cap [I]: total stagger should not exceed ~30% of the shot, or the last element arrives after the viewer has moved on.

### 2.5 Easing curves actually used

**Material 1** ([m1.material.io](https://m1.material.io/motion/duration-easing.html)) [S]:

| Curve | CSS | After Effects (outgoing / incoming velocity) | Use |
|---|---|---|---|
| Standard | `cubic-bezier(0.4, 0.0, 0.2, 1)` | 40% / 80% | most on-screen moves |
| Deceleration | `cubic-bezier(0.0, 0.0, 0.2, 1)` | 0% / 80% | entering |
| Acceleration | `cubic-bezier(0.4, 0.0, 1, 1)` | 40% / 0% | leaving |
| Sharp | `cubic-bezier(0.4, 0.0, 0.6, 1)` | 40% / 40% | exiting elements that may return |

**Material 3** ([tokens](https://m3.material.io/styles/motion/easing-and-duration/tokens-specs)) [S]:
standard/emphasized `cubic-bezier(0.2, 0, 0, 1)`, emphasized decelerate `cubic-bezier(0.05, 0.7, 0.1, 1)`,
emphasized accelerate `cubic-bezier(0.3, 0, 0.8, 0.15)`, legacy `cubic-bezier(0.4, 0, 0.2, 1)`.

The After Effects equivalent is worth keeping because it is directly implementable in a graph
editor: for the standard curve, set the outgoing handle to **40%** influence and the incoming handle
to **80%** [S]. That asymmetry (fast start, long settle) is what "professional" easing looks like:
most of the curve is spent arriving, not departing.

### 2.6 Overshoot, anticipation, follow-through

- Anticipation: **2–4 frames** of reverse motion before the primary action; a slight scale-down before a scale-up [S] ([animation principles reference](https://github.com/dylantarre/animation-principles/blob/main/docs/01-by-domain/video-motion-graphics.md)).
- Follow-through / overlapping: secondary elements continue **4–8 frames** past the primary stop [S].
- Exaggeration: scale overshoots to **120–150%** before settling [S].
- A take/pose example from character animation: ~90% ease into the anticipation pose over 4 frames, a linear accent over 7, ~70% ease into the settle over 7 at 24 fps ([School of Motion](https://schoolofmotion.com/blog/how-to-animate-character-takes)) [S]. Useful as a shape even for UI: slow in, fast accent, longer settle.

### 2.7 Beat grid and BPM

- At 24 fps, **15 frames = 96 BPM exactly**, the cleanest integer grid; put cuts on whole frames
  against it and the sound lands for free ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].
- At 120 BPM one beat is **0.5 s**, a 4-beat bar **2 s**; at 90 BPM, 0.67 s and 2.67 s; at 128 BPM,
  0.47 s and 1.88 s ([Vidova](https://vidova.ai/blog/best-beat-sync-video-editors)) [S].
- Most montages cut on **bars**, not every beat [S]; a cut on every beat at 128 BPM is a new shot
  every half second, too fast for most clips [S]. Reserve single-beat cuts for a build or a drop [S].
- 100–140 BPM is the most workable range for fast-cut social edits ([Hollyland](https://store.hollyland.com/blogs/creator-hub/beat-edit-in-premiere-pro)) [S].

### 2.8 For the generator

- Choose the film length first, then beat durations, then shot lengths from the beat.
- Give each shot a band (§2.1), not a fixed duration. The band follows the shot's job.
- Enforce a dwell floor for every text element at full opacity; measure it after animation, not before.
- Stagger every group of siblings; never start a group on one frame.
- Use the curve family, not one curve: decelerate for entrances, accelerate for exits, standard for moves.

---

## 3. Composition and typography

### 3.1 Safe areas

**Horizontal 16:9** (YouTube, LinkedIn feed, websites): title/graphics safe is **90%** of the frame,
action safe **93%** (SMPTE ST 2046-1, EBU R 95). On 1920×1080 that is 1728×972 (96 px side, 54 px
top/bottom margins) and 1786×1004 ([Digital Signage standards summary](https://digitalsignage.com/digital_signage/docs/standards/safe-area-and-margins-for-signage-design/), [Netflix studio partner](https://studiopartner.netflix.net/studio/title-safe-and-safe-action)) [S].
The older 4:3 convention was 80% title / 90% action; many tools still draw 80/90, and 80% is the
safest bet when a film will be watched full-screen on a phone ([EKS](https://eks.tv/title-safe-still-matters/)) [S].

**9:16 vertical, 1080×1920**:

| Platform | Top | Bottom | Left | Right | Clear area | Source |
|---|---|---|---|---|---|---|
| Instagram / Facebook Reels, Stories, 9:16 feed | **14% = 269 px** | **35% = 672 px** | **6% = 65 px** | **6% = 65 px** | **950×979** | Meta Ads Guide, quoted by [Jem Social](https://www.jem.social/blog/instagram-reels-safe-zone), [Mark Studios](https://www.markstudios.com/tools/instagram-reels-safe-zone) [S] |
| Reels with a disclaimer | 14% | **40% = 768 px** | 6% | 6% | — | [Meta, quoted by Solidlabs](https://www.solidlabs.com/social-safe-zones) [S] |
| YouTube Shorts ads | **288 px** | **672 px** | **48 px** | **192 px** | **840×960** | Google Ads template, quoted by [Pixfit](https://pixfit.ai/ad-sizes/demand-gen-safe-zones), [Mark Studios](https://www.markstudios.com/tools/youtube-shorts-safe-zone) [S] |
| LinkedIn full-screen vertical (measured) | **260 px** | **560 px** | **112 px** | **210 px** | **758×1100** | measured by [Ghostwriting AI](https://www.ghostwriting-ai.com/posts/linkedin-video-size) from LinkedIn's player; LinkedIn itself publishes no margins [S/I] |

Meta's own wording is to leave the top 14%, bottom 35% and 6% on each side free of text, logos and
other key elements ([Meta Business Help Center](https://www.facebook.com/business/help/980593475366490/)) [S].
Google's own safe-zone template is on its Ads Help page ([Google Ads](https://support.google.com/google-ads/answer/9128498)) [S];
the pixel values above are third-party arithmetic on that template. LinkedIn's help page only says
to keep the edges free of key elements and gives the 1:2.4–2.4:1 aspect range
([LinkedIn Help](https://www.linkedin.com/help/linkedin/answer/a7174587)); the pixel numbers are a
measurement of its player, not a published spec [I].

Practical consequence [I]: on 9:16, the usable middle is roughly a square (950×979 on Reels,
840×960 on Shorts). Design the key frame in that square, treat the rest as bleed, and put anything
that must be read there.

### 3.2 Type size

| Rule | Number | Source |
|---|---|---|
| Cap height at delivery | **≥ 5% of frame height**, measured off the ink | [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/) [S] |
| Body text, 1920×1080, viewed full-screen on a phone | **40–60 px** | [legibility.info](https://legibility.info/rules-for-text-in-videos) [S] |
| Titles | **≥ 50% larger than body** | same [S] |
| Vertical video body / labels | **≥ 5% of frame height** (~60 px at 1080×1920); titles/hooks **8–14%** | [MobileStudio](https://mobilestudio.site/blog/best-font-size-for-video-text) [S] |
| Vertical video minimum | ~**36 px** at 1080×1920; 48–72 px primary, 32–40 px secondary | [Zella](https://zellahq.com/blog/how-to-add-text-and-titles-to-a-video) [S] |
| Observed in launch films | median text **6.7%** of frame height (4.1–12.2% half) | [Launchscene](https://launchscene.app/blog/how-long-should-text-stay-on-screen) [S] |

### 3.3 Line length, line count, leading

- Max **30 characters per line, max 3 lines** at once ([legibility.info](https://legibility.info/rules-for-text-in-videos)) [S].
- For video overlays, **20–35 characters per line** is the one-glance range ([Deus](https://deus.video/resources/make-text-readable-on-video)) [S].
- Captions: **2–4 words per line**; hooks 5–8 ([Lume](https://lumeedit.com/blog/text-on-screen-fonts-and-sizes-for-phones)) [S].
- Reading text (not captions) wants **45–90 characters per line** ([Butterick](https://practicaltypography.com/line-length.html)) [S]; mobile web 45–75 ([Boomastudio](https://boomastudio.com/blog/mobile-typography-best-practices)) [S].
- Leading: **140–150%** of font size on mobile ([Boomastudio](https://boomastudio.com/blog/mobile-typography-best-practices)) [S]; 1.5–1.6 for body text ([Accessible Metrics](https://www.accessiblemetrics.com/blog/accessible-typography-and-readable-text-a-guide-to-typography-that-works-for-everyone/)) [S].

### 3.4 Contrast and colour

- WCAG AA: **4.5:1** for normal text, **3:1** for large text (≥18 pt, or 14 pt bold)
  ([W3C 1.4.3](https://w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)) [S].
- Text over video must meet that ratio **at every point behind the letters**, not against the
  average of the frame ([Accessibility.build](https://accessibility.build/guides/text-over-images)) [S].
  That argues for a scrim, a blur, or a solid plate under text, and for checking the worst frame.
- Avoid red/green and complementary-colour pairs for text; avoid changing contrast or colour mid-frame
  ([legibility.info](https://legibility.info/rules-for-text-in-videos)) [S].
- Sutra's delivery contract checks **4.5:1 at delivery width and 3:1 at 360 px**, on the worst local
  ground, because most of the loss at 360 px is resampling, not design ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].

### 3.5 Composition

- **One focal point per shot.** Eye trace is the technique: the main subject's movement leads the
  viewer's attention to where they should look next ([School of Motion](https://schoolofmotion.com/blog/eye-tracing-animation)) [S].
- **No two adjacent shots may share a scale class.** Macro, macro, macro reads as one long shot no
  matter how many times you cut it ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].
- Keep a **motif for no more than three shots** before the film changes its mind [S].
- A **beat of colour** every few seconds [S].
- Text position should stay constant across the film where possible, preferably lower edge, unless
  it covers important image content ([legibility.info](https://legibility.info/rules-for-text-in-videos)) [S].

### 3.6 For the generator

- Lay out inside the platform mask first (Reels 950×979, Shorts 840×960, 16:9 1728×972), then compose.
- Set type by frame-height percentage, never by a fixed px value.
- Assert contrast on the worst local background, not the mean.
- Vary shot scale class between neighbours, and cap motif repeats at three.

---

## 4. Presenting UI

### 4.1 Record, recreate, or hybrid

The tradeoff, from the product-demo direction notes ([product-demo-director](https://github.com/SkillMedev/motion-video-direction/blob/main/skills/product-demo-director/SKILL.md)) [S]:

| Dimension | Screen-record | Recreate |
|---|---|---|
| Cursor control | none (real path) | total (animated layer) |
| Timing | real latency, spinners | deterministic per frame |
| Data | real, may need redaction | chosen, fake-but-honest |
| Zoom quality | limited by capture resolution | pixel-perfect at any zoom |
| Credibility | "this is the real product" | must look real to be honest |
| States not shipped yet | impossible | easy |

Record **at 2× the final resolution** if recording, so you can push in without mush [S]. Recreate
when you need a clean cursor path, deterministic timing, partial states, or pixel-perfect zoom [S].
The hybrid (real texture, authored cursor/callouts on top) is common and underused [S]. The honesty
line: never recreate a state the product cannot reach [S].

What studios do in practice: across 591 launch films, Notion shows a cursor in **all 6**, Linear
zooms into the interface in **5 of 6**, and Apple uses a 3D mockup in **all 19**
([Launchscene](https://launchscene.app/blog/apple-linear-notion-raycast-launch-video-style)) [S].

### 4.2 One change per beat, camera first

- List every state change (focus moves, field fills, toggle flips, tile updates, toast appears).
  If two land on the same frame, separate them in time or subordinate one. "Turn on the flag" is
  four beats, not one [S].
- **The camera must already be framed on the element before it changes.** If the toggle flips and
  then you zoom to it, you missed the moment [S].
- Every change gets a held read: minimum **0.4 s** between changes in the demo linter [S].
- Give each change a legibility treatment: hold, slow-down, focus pull, highlight, or count-up; at
  most two at once [S].
- Slow the key change to **1.3–1.6×** its real duration, speed-ramp the boring parts to compensate [S].
- Focus pull: dim or blur everything else for about **10 frames**, then relax [S]. (The project's 10-frame focus pull is from the same source.)
- Cause and effect get a beat between them. Toggle flips (hold), then tile updates (hold) [S].

### 4.3 Cursor choreography

- Move with intent and a slight arc; accelerate out of rest and decelerate into the target [S].
- **Settle 6–10 frames before clicking** [S].
- Show the click: one affordance only (cursor scale-down/up, radial ripple, or press state on the
  target), never all three [S].
- One cursor, one path. If it must be in two places, cut; a hard cut reads cleaner than a 4-frame dash [S].
- Retire the cursor when it is not the subject; a static cursor competing with the real subject splits attention [S].
- A worked timing map for a 6 s interaction: 0–0.8 s rest/context, 0.8–1.5 s move, 1.5–1.8 s pause over target (hover appears),
  1.8–2.0 s press (button responds on the input frame), 2.0–3.2 s loading, 3.2–6.0 s result hold
  ([DEmotion](https://trydemotion.com/blog/cursor-click-animation-after-effects)) [S]. Button press can be
  100% → 98% and back over a few frames [S].

### 4.4 Camera language over the UI

Keep a consistent vocabulary so the viewer learns it ([product-demo-director](https://github.com/SkillMedev/motion-video-direction/blob/main/skills/product-demo-director/SKILL.md)) [S]:

- **Push in** to commit to a region *before* the change: the push is anticipation, the change is the payoff.
- **Pan/track** only to follow the cursor between regions too far apart for one frame.
- **Pull out** to re-establish context after a detail beat.
- **Callouts** (ring, label, connector, spotlight) point at what words would otherwise have to name.

Practical zoom numbers are not well sourced. A workable rule [I]: the focal element should occupy
roughly a third to a half of the frame width after the push; keep push speed slow enough that a
0.5 s move covers no more than ~10% of frame width, and never zoom and change state on the same frame.

### 4.5 Device mockups, tilt, depth

- Apple uses a 3D mockup in all 19 of its launch films (69% of launches overall)
  ([Launchscene](https://launchscene.app/blog/apple-linear-notion-raycast-launch-video-style)) [S].
- Tilt values from mockup tooling: a moderate **−8° to −12°** rotate-X reads as looking down at a
  device; ~**15°** isometric is a common "premium" presentation angle
  ([Byteframe](https://byteframe.app/blog/guide-to-3d-perspective-isometric-ui-mockups), [UtilDash](https://utildash.com/3d-screenshot-mockup-generator)) [S].
  Another tool defaults to 40° turn for an isometric dashboard ([Perspecto](https://perspecto.io/examples)) [S].
- Depth of field: blur the non-subject, pull focus to the subject when it changes (§4.2) [S].
- Shadows and reflections sell the device more than the frame does; a floating phone with no contact shadow reads as a sticker [I].

### 4.6 Simplifying UI

- Remove menus that do not matter, zoom on the area that does, slow down the interaction
  ([Raymotion](https://raymotion.fr/en/blog/software-demo-or-motion-design)) [S].
- Prefer a recreated component screen for the hero moment and real screenshots for texture [S].
- Never invent UI the product does not have; a recreated UI must represent real behaviour [S].

---

## 5. Continuity and transitions

- **Match cut**: link two shots through a shared visual anchor: shape, silhouette, motion direction,
  or composition. It works best when the next shot advances the idea rather than repeating it
  ([StudioBinder](https://www.studiobinder.com/blog/match-cuts-creative-transitions-examples/),
  [School of Motion](https://schoolofmotion.com/blog/match-cuts),
  [DEmotion](https://trydemotion.com/blog/match-cuts-motion-graphics-product-videos)) [S].
- **Cut mid-motion**: if two elements share the same speed and direction and you cut in the middle of
  the motion, the brain reads it as one continuous move ([Jitter, BM-05](https://help.jitter.video/en/articles/16072575-bm-05-match-cuts)) [S].
- **Shared-element transition**: the same object persists across states, e.g. Material's container
  transform, where a card's bounds morph into a page's bounds and the contents swap
  ([Material 3 transition patterns](https://m3.material.io/styles/motion/transitions/transition-patterns),
  [Android shared elements](https://developer.android.com/develop/ui/compose/animation/shared-elements)) [S].
  For UI films this is the strongest transition type because it carries the viewer's object across the cut.
- **Direction consistency**: keep the reading direction (left-to-right) and the dominant motion
  direction across a cut; reverse only for a deliberate reversal [I, consistent with Jitter's
  same-speed/same-direction rule].
- **Scale-class variety**: adjacent shots must not share a scale class (macro/macro/macro reads as
  one shot) ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].
- **One transition vocabulary**: 3–5 types for a 20 s film, reused with meaning, rather than a new
  effect per cut [I]. Transition length 10–20 frames [S].
- **Whip transitions** only when the incoming content is already moving on the same frame as the
  outgoing; otherwise the cut exposes an empty frame ([P] `docs/qa/launch/README.md` fixed exactly
  this: "empty frames at whip transitions (incoming content now moves during the transition)").
- **Colour/light continuity**: one grade across shots, one light direction [I].

For the generator: choose the transition from the relationship between the two shots (same object →
shared element; same motion → match cut; new chapter → hard cut or deliberate wipe), never from a
random pool [I].

---

## 6. Finishing and VFX

- **Motion blur**: After Effects defaults to a **180° shutter angle and −90° shutter phase**, i.e. a
  50% exposure, which at 24 fps is 1/48 s and is the filmic standard ([Adobe manual](https://www.manualsdir.com/manuals/753844/adobe-after-effects.html?page=231),
  [Keyframe docs](https://www.keyframe.world/docs/animation/motion-blur), [ProVideo Coalition](https://www.provideocoalition.com/tip_create_cinematic_motion_blur_in_after_effects_and_in_life/)) [S].
  360° is a full frame of blur; the default 16 samples per frame and adaptive limit 128 are what
  smoothness of the blur depends on [S]. Stepped echoes appear when samples are too low [S].
  Our renderer's adaptive 3–16 sub-frames is the same idea ([P] `docs/qa/launch/README.md`).
- **Grain**: start around **10–30% opacity** for a scanned grain plate (15–30% for subtle film,
  40–60% for pronounced), soft-light/overlay; "grain should be felt, not noticed"
  ([HolyGrain](https://holygrain.com/blog/what-is-film-grain-intensity),
  [Vindral](https://composer-docs.vindral.com/operators/operators-film-grain.html)) [S].
- **Chromatic aberration**: a subtle edge-only amount, e.g. the normalized amount **0.012** in one effect recipe
  ([Omnimotion](https://omnimotion.app/docs/effects/recipes.html)) [S]; at delivery that is 1–2 px of R/B separation
  [I]. More than that reads as a glitch, which is a different effect.
- **Glow**: threshold the highlights, not the whole layer; glow is for light sources and bright type
  ([Derek Lieu](https://www.derek-lieu.com/blog/2014/04/26/25-simple-tricks-for-better-motion-graphics)) [S].
- **Light sweep**: once, on a word or a logo, as an accent; not on every element [S].
- **Colour grading**: correct first, then grade; adjust hue rather than over-saturating; one look
  across the film ([Figma Weave](https://www.figma.com/resource-library/color-grading/)) [S].
  Grade for the text, not against it: a grade that raises contrast under white type is doing two jobs.
- **Vignette / depth of field**: darken the edges to hold the focal point ([Motion Grades](https://medium.com/motiongradesmarketing/5-color-grading-techniques-that-produce-stunning-results-98670838fd35)) [S].
- **Render health**: no blank frames, no stepped ghosts on whips, no banding in gradients, no clipped
  highlights on text [P/I].

For the generator: finishing is where restraint matters most. Every effect should have a threshold
and a reason; if it is visible without a comparison, it is too strong [I].

---

## 7. Sound

### 7.1 Music

- One bed, chosen for tone first: an energetic track can undermine a premium brand, and a slow cinematic one can make a fast demo feel sluggish ([Motion The Agency](https://www.motiontheagency.com/blog/sound-design-examples-before-after-in-motion)) [S].
- Tie the edit to the music: cut on bars, use single beats for builds and drops; 100–140 BPM is the workable fast-cut range ([Hollyland](https://store.hollyland.com/blogs/creator-hub/beat-edit-in-premiere-pro)) [S].
- Give the mix room to reading: Sutra documents a mix that drops sub content by two thirds and lifts mids under a type build, then slams back on the payoff ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].
- End on the logo hit; the last 2 s should be at ≥0.60 of the peak 2 s RMS ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].

### 7.2 SFX spotting

Sound punctuates action. For each event, the expected sound ([Motion The Agency](https://www.motiontheagency.com/blog/sound-design-examples-before-after-in-motion)) [S]:

| Action | Sound |
|---|---|
| Transition / camera move | whoosh, swoosh |
| Button press / toggle | click (at the contact frame) |
| Element appears | pop |
| Counter / number change | tick |
| Typing | type / key clicks |
| Build to a reveal | riser |
| Logo / big change | impact, sub boom |
| Sparkle / highlight | shimmer |
| Digital stutter / morph | glitch |
| Notification | blip |

Rules:

- One sound per action; layer 2–3 for a big hit [I].
- Do not sound every movement. When every animation has a whoosh or click, audio becomes distracting ([Motion The Agency](https://www.motiontheagency.com/blog/sound-design-examples-before-after-in-motion)) [S].
- First sound at frame 0. Across 48 ads the median time to first sound was **0.018 s**, and there was never a fade-in; across 133 films in three studies, no exception ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].
- The click must land at the exact frame of contact, and the interface should react on the same frame ([Motion The Agency](https://www.motiontheagency.com/blog/sound-design-examples-before-after-in-motion), [DEmotion](https://trydemotion.com/blog/cursor-click-animation-after-effects)) [S].

### 7.3 Ducking and mix levels

| Item | Value | Source |
|---|---|---|
| Duck depth, music under VO | **6–12 dB** (3–6 dB for a mix fix) | [Carbonated Audio](https://carbonatedaudio.com/vocal-ducking), [Gazillion](https://gazillionindustries.com/sidechain-compression/) [S] |
| Duck attack / release / ratio | **10–30 ms / 300–800 ms / 4:1** | [Continuum](https://continuummusicstudio.com/sidechain-compression) [S] |
| Dialogue level | **−12 to −10 dB**, peaks < −6 dB | [Video Intelligen](https://videointelligen.com/posts/mixing-dialogue-music-and-sfx-levels-for-web-video) [S] |
| Music level | **−18 to −22 dB** | [WeVideo](https://wevideo.com/blog/how-to-set-audio-levels) [S] |
| SFX level | **−10 to −20 dB** (peaks to −8) | [WeVideo](https://wevideo.com/blog/how-to-set-audio-levels) [S] |
| Master peak | never above **0 dBFS**; true peak ≤ **−1 dBTP** | [Coya](https://coyamusic.com/what-volume-level-db-is-best-for-sound-effects), [Magic Master](https://magicmaster.pro/blog/lufs-targets-for-streaming-platforms) [S] |

### 7.4 Loudness targets

| Destination | Integrated | True peak |
|---|---|---|
| Spotify / YouTube Music / streaming standard | **−14 LUFS** | ≤ −1 dBTP |
| Apple Music | **−16 LUFS** | ≤ −1 dBTP |
| Amazon Music | −15 LUFS | ≤ −1 dBTP |
| TikTok | **−16 LUFS** (third-party table) | ≤ −1 dBTP |
| Podcasts (Apple / Spotify) | −16 LUFS | ≤ −2 / −1 dBTP |
| Broadcast (EBU R128) | −23 LUFS | −1 dBTP |

Table from [Magic Master](https://magicmaster.pro/blog/lufs-targets-for-streaming-platforms) [S]; EBU R128 also in [Soundbridge](https://www.soundbridge.io/es/loudness-normalization-a-mixing-and-mastering-guide) [S].
YouTube and Spotify normalize to about −14 [S]. Instagram publishes no target; it normalizes like the others, and one informal test found content above about −16 LUFS and/or −4 dBTP at higher risk of extra compression
([Reddit test, low confidence](https://reddit.com/r/socialmedia/comments/1dvsluw/how_tiktok_and_instagrams_audio_compression_works)) [S/I].
For a launch film shipped to multiple platforms, the safe delivery is **−14 LUFS integrated, −1 dBTP true peak**, with a separate −16 version only if a platform demands it [I].

### 7.5 For the generator

- Spot SFX from the timeline's own event list (which Keepframe already does), but enforce **one sound per event, no orphan sounds, no event without a sound**.
- Put the first sound within 2 frames of frame 0.
- Sidechain the music under every VO and under dense type moments; the duck must be measurable.
- Check the mix on a phone speaker, not only headphones [S].

---

## 8. Common amateur mistakes, and how a reviewer spots them

| # | Tell | How it reads on screen | What the pro does | Source |
|---|---|---|---|---|
| 1 | Linear interpolation | motion starts at full speed and stops dead | ease out on entrance, ease in on exit | [School of Motion](https://schoolofmotion.com/blog/new-to-2d-character-animation-here-are-the-most-common-mistakes-and-how-to-avoid-them) [S] |
| 2 | Everything animates at once | no hierarchy, noisy | lead element, staggered secondaries | [Jitter](https://help.jitter.video/en/articles/16072573-bm-01-staggering-the-motion-trick-that-changes-everything) [S] |
| 3 | No holds | text leaves before it is read | hold at full opacity per the dwell floor | [Sutra](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/), [Netflix](https://partnerhelp.netflixstudios.com/hc/en-us/articles/217350977-English-USA-Timed-Text-Style-Guide) [S] |
| 4 | Constant idle motion | grain/drift on every frame; the eye never rests | motion only where something happens; calm holds | [P] `docs/qa/launch/README.md` (motion_frac 0.92 vs 0.08) |
| 5 | Uniform shot lengths | metronomic, no rhythm | shot length follows the job | [Sutra](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/) [S] |
| 6 | Text too small or too fast | unreadable on a phone | frame-height-based sizing, longer hold | [legibility.info](https://legibility.info/rules-for-text-in-videos) [S] |
| 7 | Template design untouched | default type, stock colours, same layout as the template | replace colours, type, background | [Gradiently](https://gradiently.design/guide/motion-graphics-templates) [S] |
| 8 | Over-bouncy / over-decorated | springs on everything, glows with no light source | restraint; one effect with a reason | [We Design Motion](https://wedesignmotion.com/blog/design/youtube-video-templates-that-don-t-look-templated) [S] |
| 9 | Cursor teleports / no click affordance | the interaction does not read | settle, then one visible click cue | [product-demo-director](https://github.com/SkillMedev/motion-video-direction/blob/main/skills/product-demo-director/SKILL.md) [S] |
| 10 | Two changes on one frame; camera arrives after the change | cause and effect are ambiguous | one change per beat, camera first | same [S] |
| 11 | Empty frame at a transition | a flash of nothing | incoming content already moving | [P] `docs/qa/launch/README.md` |
| 12 | Music overpowers VO / every move has SFX / abrupt audio cuts | words unintelligible or audio exhausting | duck 6–12 dB, spot selectively, fade scenes | [Motion The Agency](https://www.motiontheagency.com/blog/sound-design-examples-before-after-in-motion) [S] |
| 13 | Slow start with no event in frame 0 | viewer leaves before anything happens | an event in the first frame or a cut < 0.25 s | [Sutra](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/) [S] |
| 14 | Letterboxed or wrong-aspect frames | instantly unfinished | full bleed, one aspect | [Sutra](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/) [S] |
| 15 | No end card, or an unreadable CTA | no next step | end card held long enough to read twice | [SingingAds](https://singingads.com/glossary/end-card) [S] |
| 16 | White-on-white cards, invisible highlights | elements vanish | contrast check on the worst ground | [P] `docs/qa/launch/README.md`, [WCAG](https://w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) |
| 17 | Doubled logo + wordmark | brand looks sloppy | one lockup, one mark | [P] `docs/qa/launch/README.md` |

A reviewer's fast pass, in order [I]: (1) listen with eyes closed: is there a sound at 0 and does the music breathe? (2) watch at 2× without sound: do the cuts have different lengths and do the entrances stagger? (3) pause on the busiest frame: is the text readable and inside the safe area? (4) check the first 3 s and the last 3 s. Most amateur tells are visible in that pass.

---

## 9. The 15 highest-impact rules for an automated generator

Prioritised by expected effect on perceived quality for a 15–60 s SaaS launch film. Each has a
numeric target, a way to measure it automatically from the render or the timeline, and sources.
Targets marked [S] are from a source; targets marked [I] are my choice of operating point inside a
sourced range.

### 1. Hold every text element long enough to read

- **Target**: dwell at full opacity ≥ `max(1.2 s, 0.35 s × words)` [S]; ≤ 3 words/s and ≤ 20 chars/s [S]; 1–3 words per beat is the observed norm [S].
- **Measure**: OCR every frame (RapidOCR is already a project dependency); group detections into text tracks by IoU; dwell = frames where the track's opacity is full ÷ fps; words = token count; CPS = chars ÷ dwell. Flag any track below the floor.
- **Sources**: [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/), [Launchscene](https://launchscene.app/blog/how-long-should-text-stay-on-screen), [Netflix](https://partnerhelp.netflixstudios.com/hc/en-us/articles/217350977-English-USA-Timed-Text-Style-Guide), [legibility.info](https://legibility.info/rules-for-text-in-videos)

### 2. Size and place text for the smallest screen: cap height ≥ 5% and inside the platform safe box

- **Target**: cap height ≥ **5%** of frame height [S]; on 9:16 keep all text inside 950×979 (Reels), 840×960 (Shorts ads), 758×1100 (LinkedIn full-screen) [S]; on 16:9 inside 90% title safe [S].
- **Measure**: OCR bounding box height ÷ frame height; assert each box inside the platform mask; repeat at 360 px wide to catch resampling loss.
- **Sources**: [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/), [Jem Social / Meta](https://www.jem.social/blog/instagram-reels-safe-zone), [Pixfit / Google Ads](https://pixfit.ai/ad-sizes/demand-gen-safe-zones), [Ghostwriting AI / LinkedIn](https://www.ghostwriting-ai.com/posts/linkedin-video-size), [SMPTE via Digital Signage](https://digitalsignage.com/digital_signage/docs/standards/safe-area-and-margins-for-signage-design/)

### 3. Guarantee contrast on the worst local background

- **Target**: ≥ **4.5:1** for normal text, ≥ **3:1** for large text [S], measured against the darkest/lightest 5th percentile local background, not the frame mean.
- **Measure**: for each text mask, inpaint or median-filter the background behind the glyphs from neighbouring frames; compute the WCAG ratio per pixel; take the 5th percentile. Flag < 4.5 (or < 3 for large).
- **Sources**: [W3C 1.4.3](https://w3.org/WAI/WCAG22/Understanding/contrast-minimum.html), [Accessibility.build](https://accessibility.build/guides/text-over-images), [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)

### 4. Ease every entrance and exit; never leave a linear key on a move

- **Target**: entrance on decelerate, e.g. `cubic-bezier(0.05, 0.7, 0.1, 1)` or `(0, 0, 0.2, 1)` [S]; exit on accelerate, `(0.3, 0, 0.8, 0.15)` or `(0.4, 0, 1, 1)` [S]; moves within frame `(0.2, 0, 0, 1)` or `(0.4, 0, 0.2, 1)` [S]; AE equivalent incoming 80%, outgoing 40% [S].
- **Measure**: from the timeline, read the ease attached to every tween and assert it is not `linear` or `none` for position/scale/opacity. From the render, track an element's bbox per frame, fit velocity: entrance must end at ~0 velocity (last 20% of duration covers < 10% of distance), no constant-velocity run > 3 frames.
- **Sources**: [Material 1](https://m1.material.io/motion/duration-easing.html), [Material 3](https://m3.material.io/styles/motion/easing-and-duration/tokens-specs), [Jitter](https://help.jitter.video/en/articles/16072578-bm-03-fix-robotic-animations-with-the-right-easing-curve)

### 5. Stagger groups; never start siblings on the same frame

- **Target**: pairwise onset spread ≥ **2 frames** [I]; text **1–2 frames/letter, 2–4/word** [S]; total stagger ≤ 30% of the shot [I].
- **Measure**: per-element motion onset (first frame where bbox/opacity changes); sort onsets; assert the spread and the per-unit step. Flag groups with ≥ 2 elements whose onsets are identical.
- **Sources**: [Jitter](https://help.jitter.video/en/articles/16072573-bm-01-staggering-the-motion-trick-that-changes-everything), [kinetic type guide](https://devsign8.com/kinetic-typography-guide), [Motion Fun](https://motionfun.net/docs/spellbound/guides/prepare-for-animation)

### 6. One change per beat, a held read after it, and the camera arrives first

- **Target**: ≤ 1 state change per **0.4 s** window [S]; hold ≥ 0.4 s after each change [S]; camera move starts ≥ **6 frames** before the change and settles by the change frame [I, from "camera first" [S]]; key transition 1.3–1.6× real duration [S].
- **Measure**: build the event list from the timeline; slide a 0.4 s window and count changes; compare camera-transform keyframe times with change times; from the render, check that the changed region is already in frame at the change.
- **Sources**: [product-demo-director](https://github.com/SkillMedev/motion-video-direction/blob/main/skills/product-demo-director/SKILL.md), [DEmotion](https://trydemotion.com/blog/cursor-click-animation-after-effects)

### 7. Choose shot lengths by job, vary them, and cap them

- **Target**: median mean shot **0.8–2.5 s** depending on style [S]; picture beat ≤ **2.5 s**, text card ≤ **3.0 s** [S]; no two adjacent shots in the same scale class [S]; no motif > 3 shots [S]; a > 3 s shot must have an internal arc [S].
- **Measure**: ffmpeg scene score or histogram difference → cut list → ASL, per-shot durations, longest shot; classify scale class by dominant content bbox area (macro/mid/wide) and assert adjacent differ; count repeated template ids per run.
- **Sources**: [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/), [SceneOS](https://sceneos.io/kb/average-shot-length/)

### 8. Choreograph the cursor like an actor

- **Target**: settle **6–10 frames** before the click [S]; no frame-to-frame jump > ~40 px at 1080p [I]; bell-shaped speed (accelerate, decelerate) [S]; exactly one click affordance [S]; cursor fades or leaves when it is not the subject [S].
- **Measure**: track the cursor (template match or a CV blob); compute speed per frame; assert no teleport, a deceleration into the target, and a dwell ≥ 6 frames before the click event; check for a ripple/press/scale layer on the click frame.
- **Sources**: [product-demo-director](https://github.com/SkillMedev/motion-video-direction/blob/main/skills/product-demo-director/SKILL.md), [DEmotion](https://trydemotion.com/blog/cursor-click-animation-after-effects)

### 9. Render fast motion with real motion blur

- **Target**: **180° shutter, −90° phase**, ≥ 16 samples [S]; blur length = displacement × (180/360) per frame [S].
- **Measure**: from the timeline, assert shutter settings; from the render, measure the edge width of a moving element perpendicular to its motion and compare with the per-frame displacement (a sharp edge at high speed = fail).
- **Sources**: [Adobe manual](https://www.manualsdir.com/manuals/753844/adobe-after-effects.html?page=231), [Keyframe](https://www.keyframe.world/docs/animation/motion-blur), [ProVideo Coalition](https://www.provideocoalition.com/cmg_hidden_gems_chapter_8_motion_blur_and_more/)

### 10. Keep one dominant motion direction per shot, and carry it across cuts

- **Target**: ≥ 80% of moving elements share the dominant direction ±30° within a shot [I]; at a cut, the direction either continues (±30°) or reverses deliberately (150–180°) with a new scale class [I].
- **Measure**: optical flow (Farnebäck or a small RAFT) per frame; histogram of motion angles weighted by magnitude; compare the dominant angle before and after each cut.
- **Sources**: [Jitter BM-05](https://help.jitter.video/en/articles/16072575-bm-05-match-cuts), [School of Motion eye trace](https://schoolofmotion.com/blog/eye-tracing-animation)

### 11. Start sound at frame 0 and spot every action, but only actions

- **Target**: first audible event ≤ **0.1 s** (observed median 0.018 s) [S]; every transition/click/reveal has an SFX within **±1 frame** [I]; ≤ ~2 SFX/s average [I]; no orphan SFX [I].
- **Measure**: audio onset detection (spectral flux) → first onset; align SFX events to the timeline event list; count orphans and misses; SFX density = events ÷ duration.
- **Sources**: [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/), [Motion The Agency](https://www.motiontheagency.com/blog/sound-design-examples-before-after-in-motion)

### 12. Deliver at broadcast-social loudness with the music ducked

- **Target**: **−14 ± 1 LUFS** integrated, true peak ≤ **−1 dBTP** [S]; music **6–12 dB** down under VO with 10–30 ms attack, 300–800 ms release [S]; dialogue −12 to −10 dB [S].
- **Measure**: ffmpeg `ebur128` or `loudnorm` for integrated LUFS and true peak; separate stems, compare music RMS during VO vs without; estimate the duck depth and envelope.
- **Sources**: [Magic Master](https://magicmaster.pro/blog/lufs-targets-for-streaming-platforms), [Continuum](https://continuummusicstudio.com/sidechain-compression), [Video Intelligen](https://videointelligen.com/posts/mixing-dialogue-music-and-sfx-levels-for-web-video)

### 13. Put cuts on the beat grid and on whole frames

- **Target**: every cut within **±1 frame** of a beat or bar of the measured tempo [I, from the 96 BPM frame grid [S]]; tempo 90–140 BPM [S]; cuts on bars except in builds [S].
- **Measure**: onset/tempo estimation on the music stem (autocorrelation or a beat tracker); for each cut, distance to the nearest beat in frames; report the distribution and the share within ±1.
- **Sources**: [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/), [Vidova](https://vidova.ai/blog/best-beat-sync-video-editors), [Music Minutes](https://www.musicminutes.co/blog/sick-of-slow-edits-edit-a-music-video-to-the-beat-so-it-loops)

### 14. Reveal the brand in the 20–30% window and hold the end card

- **Target**: first brand appearance at **20–30%** of runtime [S], except known-brand or single-claim films [S]; end card ≥ **1.5 s** and CTA held for `0.35 s × words` [S/I]; logo holds ≥ 1 s [I].
- **Measure**: logo/wordmark template match or OCR; timestamp of the first match; end-card duration; CTA OCR + dwell.
- **Sources**: [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/), [Launchscene](https://launchscene.app/blog/launch-video-script-template), [SingingAds](https://singingads.com/glossary/end-card)

### 15. Never show a dead frame, especially at a transition

- **Target**: zero near-uniform frames [I]; at every cut the incoming content is already moving on the outgoing frame [P/S]; no black gap unless it is a deliberate beat [I].
- **Measure**: per-frame edge energy and histogram entropy; flag frames below a floor; inspect 3 frames either side of every cut.
- **Sources**: [P] `docs/qa/launch/README.md`, [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/) (first-frame event rule)

### Why this order

Rules 1–3 are correctness: unreadable text is the one failure no amount of style rescues, and all
three are cheap to check with OCR and a contrast pass. 4–6 are the "feels alive" cluster: easing,
stagger and staging are what separate animation from movement. 7–10 are the grammar of shots. 11–12
are the half of the experience people forget. 13–15 are polish and render health. If the generator
can only afford five checks, do 1, 4, 5, 6 and 11 [I].

---

## 10. Strength of evidence

| Grade | Sources | Why |
|---|---|---|
| A — spec or platform statement | WCAG, SMPTE/EBU via summaries, Netflix timed text, Material 1 and 3, Adobe AE manual, Meta/Google/LinkedIn ad guidance, Apple HIG, Butterick | normative or first-party |
| B — large measured corpus | Launchscene (591 / 775 / 8,404 films), SceneOS (Stephen Follows), Motion (550,000 ads) | large n, but annotated or filtered; treat as description, not law |
| C — small studio study | Sutra Haus (48 ads, 133 films), Jitter/School of Motion guidance, DEmotion, product-demo-director | expert practice and small samples; internally consistent but n small |
| D — vendor or third-party arithmetic | LUFS tables, safe-zone pixel values, grain opacity, tilt angles, ducking depths | useful defaults, not standards |

The places where this report is weakest, and should be re-measured on our own clips: zoom levels in
UI beats, the exact stagger ceiling, the grain/aberration amounts, and the Instagram loudness target.
Those are marked [I] above.

A last caution from the sources themselves: Sutra reports that fewer than half of its films that
clear every automated check survive the first human watching ([Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)) [S].
The checks in §9 are the floor, not the verdict.

---

## 11. Primary sources worth reading in full

- Material motion: [m1 duration & easing](https://m1.material.io/motion/duration-easing.html) · [M3 tokens](https://m3.material.io/styles/motion/easing-and-duration/tokens-specs) · [M3 transition patterns](https://m3.material.io/styles/motion/transitions/transition-patterns)
- Apple: [HIG Motion](https://developer.apple.com/design/human-interface-guidelines/motion)
- Typography and readability: [Butterick line length](https://practicaltypography.com/line-length.html) · [legibility.info video rules](https://legibility.info/rules-for-text-in-videos) · [WCAG 1.4.3](https://w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)
- Platform safe areas: [Meta Business Help](https://www.facebook.com/business/help/980593475366490/) · [Google Ads vertical video](https://support.google.com/google-ads/answer/9128498) · [LinkedIn Help](https://www.linkedin.com/help/linkedin/answer/a7174587)
- Measured launch practice: [Launchscene style](https://launchscene.app/blog/apple-linear-notion-raycast-launch-video-style) · [script templates](https://launchscene.app/blog/launch-video-script-template) · [text duration](https://launchscene.app/blog/how-long-should-text-stay-on-screen) · [hooks](https://launchscene.app/blog/video-hook-examples) · [Sutra Haus](https://sutrahaus.com/blog/how-a-15-second-ad-is-built/)
- After Effects: [motion blur manual](https://www.manualsdir.com/manuals/753844/adobe-after-effects.html?page=231) · [graph editor](https://schoolofmotion.com/blog/intro-to-the-graph-editor-in-after-effects) · [anticipation](https://schoolofmotion.com/blog/anticipation-principle-quick-tip) · [eye trace](https://schoolofmotion.com/blog/eye-tracing-animation)
- Sound: [Motion The Agency](https://www.motiontheagency.com/blog/sound-design-examples-before-after-in-motion) · [LUFS table](https://magicmaster.pro/blog/lufs-targets-for-streaming-platforms) · [sidechain ducking](https://continuummusicstudio.com/sidechain-compression)
