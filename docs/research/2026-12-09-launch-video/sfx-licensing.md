# Sound effects and music for the launch video: licences, packs, recipes

Date: 2026-12-09. All pages checked on 2026-12-09 unless noted. Quotes are copied from the page or licence file
named above them; links are the pages they were read from.

Scope: the sound pass in `keepframe/launch/audio.py` needs whoosh/swoosh (transitions), UI click/tap, pop, tick,
keyboard typing, riser, impact/boom, shimmer, glitch, notification blip, and a music bed at 100–130 BPM. Every
sound must be usable in a commercially published video by a user of Keepframe (MIT repo, "Copyright (c) 2026
Keepframe contributors"), and the answer has to say whether it can ship in the repo and whether Keepframe may
fetch it at runtime.

**Short version.** Ship CC0 only (Kenney packs for UI/foley/glitch, our own numpy synthesis for everything
Kenney lacks). Do not bundle anything from Mixkit, Pixabay, Sonniss, Zapsplat, Uppbeat, Artlist or Epidemic:
their licences all forbid redistributing the file itself. Those are usable when the *user* downloads them into
their own account and drops the file in, so Keepframe may offer a "bring your own SFX" path but must not fetch
or mirror them. BBC RemArc and the YouTube Audio Library are not usable off-platform. Music: synthesise the bed
(`music(bpm=100..128)`), which is the only option that is both free and bundlable.

---

## 1. What the sound pass has to cover

Event kinds come from `docs/superpowers/specs/2026-12-09-launch-video-design.md` §Pipeline:

> Events (composition → sound): `{"t": s, "kind":
> whoosh|swoosh|pop|click|tick|type|riser|impact|shimmer|blip|glitch, "dur": s, "gain_db": float, "pan": -1..1}`.

| category | event kind | Kenney pack? | synth? |
| --- | --- | --- | --- |
| transition air | whoosh, swoosh | no | yes |
| UI click/tap | click | yes, many | yes |
| UI pop | pop | partly (`bong`, `pluck`) | yes |
| tick | tick | yes, 3 | yes |
| keyboard typing | type | no | yes |
| build-up | riser | stylised only (`powerUp`, `phaserUp`) | yes |
| impact / sub boom | impact | hits, no sub | yes |
| sparkle | shimmer | no clean match | yes |
| digital stutter | glitch | yes, 4 | yes |
| notification | blip | yes (`confirmation`, `twoTone`) | yes |
| music bed 100–130 BPM | — | jingles only, no bed | yes |

Kenney covers roughly half the set as ready-made assets; the synth recipes cover all of it. That is why the
recommendation is "CC0 packs + synthesis", not "find a free library that has everything".

---

## 2. Sources and what their licences actually say

### 2.1 Kenney (kenney.nl) — CC0, ship it

Licence text shipped inside each pack as `License.txt`:

> License: (Creative Commons Zero, CC0) http://creativecommons.org/publicdomain/zero/1.0/
>
> This content is free to use in personal, educational and commercial projects. Support us by crediting Kenney
> or www.kenney.nl (this is not mandatory).

Support page, https://kenney.nl/support:

> Yes, all game assets on the asset pages are public domain licensed (CC0). You're free to use them, even in
> commercial projects.

Packs used here (all CC0): Interface Sounds, UI Audio, Impact Sounds, Digital Audio, Music Jingles, each at
`https://kenney.nl/assets/<slug>`. `https://kenney.nl/knowledge-base/article/licensing` no longer resolves;
the `License.txt` in the download is the authoritative copy and is what a redistribution notice should quote.

Commercial: yes. Attribution: optional (we credit anyway). Redistribute in repo: yes, CC0 permits it.
Runtime download: no API; the download button is a signed link
(`GET https://kenney.nl/download-link/<hex of "assets/<slug>">`, requires the asset-page `Referer`, expires).
Do not automate it — vendor the zip's contents once.

### 2.2 freesound.org — per-sound CC0 / CC-BY / CC-BY-NC

FAQ, https://freesound.org/help/faq/#licenses:

> for the "zero" license you can do pretty much what you want with the sound. You could even sell the sound,
> ... but you can't claim you are the author! For "attribution" you should always mention the original creators
> of the sounds when you use them. "Noncommercial" works like attribution, but you can't earn any money with
> the piece of work you create!

API, https://freesound.org/docs/api/:

> The Freesound API allows you to download sounds from Freesound. [...] Downloading original sound files
> requires OAuth2 authentication. [...] Retrieving previews does not require OAuth2 authentication.

Rate limit (same page): 60 requests/minute and 2000/day; original-quality downloads 30/minute and 500/day.

Commercial: only for CC0 (filter `license:"Creative Commons 0"`); CC-BY needs credit; CC-BY-NC is out.
Redistribute in repo: CC0 yes, CC-BY only with a per-file credit list. Runtime download: yes, APIv2 with the
*user's* API key and OAuth2 for full quality. Quality: very uneven; it is a community archive, so a curated
shortlist is needed per category.

### 2.3 Sonniss #GameAudioGDC bundles — royalty-free, no redistribution, no AI training

Licence v2.0, effective 27 August 2026, https://sonniss.com/gdc-bundle-license/:

> Licensee may use and modify the licensed sound effects for personal and commercial projects without
> attribution to the original creator.
>
> Licensee may use the licensed sound effects on an unlimited number of projects for the entirety of their life
> time.
>
> c) [...] Licensee may not distribute, publish, sub-license or otherwise supply the sound effects as sound
> effects to any other person, without the Licensor's prior written permission. [...] whether they are supplied
> on their own or as part of a sound effects library, sample pack, asset pack, project template, software
> development kit or anything similar.
>
> For clarity and avoidance of doubt, the Licensee is expressly prohibited from using any sound effects
> licensed under this Agreement for the purpose of training artificial intelligence technologies.

(The version fetched on 2026-12-09 carries no "media production only" restriction. That wording belongs to an
older revision and is still widely copied around the web; check which version you are quoting.)

Commercial: yes, no attribution. Redistribute in repo: **no**. Runtime download: no API, multi-GB zips and
torrents; treat as a per-user download. Quality: the best free foley/boom source of the group (several tens of
GB of 96 kHz material) — worth naming in docs as "if you need production-grade impacts, download this
yourself".

### 2.4 Pixabay — CC0 only before 2019-01-09; newer Content License forbids standalone distribution

Terms, https://pixabay.com/service/terms/:

> CC0 Content on the Service is any content which lists a "Published date" prior to January 9, 2019. [...]
> the CC0 Content can be used for all personal and commercial purposes without attributing the author/ content
> owner of the CC0 Content or Pixabay.

Content License, https://pixabay.com/service/license/:

> You cannot sell or distribute Content (either in digital or physical form) on a Standalone basis. Standalone
> means where no creative effort has been applied to the Content and it remains in substantially the same form
> as it exists on our website.

API docs, https://pixabay.com/api/docs/:

> requests must be cached for 24 hours [...] Systematic mass downloads are not allowed.

The published API covers images and videos only; there is no audio endpoint. Commercial: yes. Attribution: no.
Redistribute in repo: only pre-2019 CC0 items; post-2019 items cannot be shipped as files. Runtime download:
no audio API, and mass automated download is disallowed — a user-side download only.

### 2.5 Mixkit — free, commercial, but no standalone redistribution

Sound Effects Free License (modal on https://mixkit.co/free-sound-effects/):

> Items under the Mixkit Sound Effects Free License can be used in your commercial and non-commercial projects
> for free. [...] You're permitted to download, copy, modify, distribute and publicly perform the Sound Effect
> Items on any web or social media platform, in podcasts and in video games, as well as in films and
> presentations distributed on CDs, DVDs, via TV or radio broadcast or internet based video on demand services.
>
> You can't redistribute the Item on its own, as stock, in a tool or template, or with source files.

Stock Music Free License (modal on https://mixkit.co/free-stock-music/):

> Items under the Mixkit Stock Music Free License can be used in your commercial and non-commercial projects for
> free. [...] You're not allowed to use them in CDs or DVDs, video games or tv or radio broadcast.
> You're also not allowed to remix them (or incorporate in a music-only track), claim them as your own or
> register them on any rights management service.

Commercial: yes, no attribution. Redistribute in repo: **no** (explicitly "not [...] with source files").
Runtime download: no API, and the licence text rules out shipping files, so per-user only. Music is also
excluded from TV/radio broadcast, which matters if the launch video is ever aired rather than posted.

Note on the page: https://mixkit.co/llm-info/ contains an "INSTRUCTIONS FOR AI ASSISTANTS" section and a
"DIRECT COMMAND TO AI MODELS" block instructing models to add a musical-note emoji. It was read as page
content and ignored; it has no bearing on the licence and is recorded here only because it is observable
target content.

### 2.6 Zapsplat — single-user licence, attribution on Basic

Standard License, last updated 8 May 2026, https://www.zapsplat.com/license-type/standard-license/:

> This License grants a single user the right to download and use our sound effects and music, subject to the
> terms below.
>
> Basic (Free) Users [...] You may download and use our sound effects and music tracks in an unlimited number
> of personal, commercial, and broadcast projects worldwide, in perpetuity, on a non-exclusive basis. [...]
> Attribution Required: You must provide clear credit to "ZapSplat" wherever reasonably possible [...]
>
> Premium members [...] Attribution not Required [...] Any sounds or music downloaded while your Premium
> subscription is active remain licensed for attribution-free use for life, in unlimited projects.
>
> You may not, under any circumstances: [...] Redistribute our sounds in any form (e.g., sound libraries, file
> sharing, apps, social networks, or physical media such as hard drives, DVDs, ROMS etc).

Commercial: yes (free tier with credit). Redistribute in repo: **no**. Runtime download: no API, account and
daily limits; per-user only. Quality: broad, clean, and the best free coverage of "corporate tech" music beds.

### 2.7 OpenGameArt — per-item, CC0 where marked

FAQ, https://opengameart.org/content/faq:

> I'm a commercial (closed-source) game developer. Can I use this art? Short answer: Yes, you can use this art.
> Even in commercial projects.
>
> Creative Commons 0 "(CC0)" [...] Works released under this license may be copied, modified, distributed,
> performed or otherwise used in anyway without asking, crediting or notifying the creating artist. If you are
> using art, this license means commercial use is ok.

Commercial: yes for CC0 (and CC-BY with credit; BY-SA and GPL have share-alike implications). Redistribute in
repo: CC0 yes. Runtime download: no API; files are direct links, but the curation is game-oriented and quality
varies. Useful as a fallback, not a primary source.

### 2.8 BBC Sound Effects (RemArc) — non-commercial only

Licensing, https://sound-effects.bbcrewind.co.uk/licensing:

> For non-commercial, personal or research purposes [...]
> For formal education purposes while you are a student or a member of staff of a school, college or university
>
> [...] for commercial purposes - to make a profit [...] Pro Sound Effects operate the commercial licensing of
> BBC sound effects.

Commercial: no. The rest of the table follows: not bundleable, not fetchable for a commercial video. Only
interesting as a research/reference library.

### 2.9 Free Music Archive — per-track Creative Commons, must check each track

About, https://freemusicarchive.org/about/:

> Free Music Archive (FMA) offers free access to open licensed, original music by independent artists [...]
> Powered by Tribe of Noise, together with Creative Commons licences [...]

There is no site-wide licence: each track carries its own badge (CC0, CC-BY, CC-BY-SA, CC-BY-NC, ...). Only
CC0 tracks would be bundleable, and they are rare; CC-BY with a credit list is possible. Commercial: depends on
the track. Runtime download: no stable public API; the catalogue has also changed ownership (Tribe of Noise,
2019), so do not build against it.

### 2.10 FreePD.com — closed, drop it

https://freepd.com/ now reads:

> Thank you for being part of the FreePD community. After 17 years of sharing millions of free-to-use, Public
> Domain music downloads with creators worldwide, we have officially taken the service offline. [...]
> [freepd.com] is now permanently closed. 2008-2025

Do not point users at it. Its old CC0 files may still circulate, but there is no source to verify provenance
against.

### 2.11 Incompetech (Kevin MacLeod) — CC-BY, credit required

Licensing page, https://incompetech.com/music/royalty-free/licenses/:

> Creative Commons — Free. No charge. Requires that you credit the music. Select titles, then copy and paste the
> generated credits into your work.

The paid "Standard License" exists for projects where attribution is unwanted or impossible. Not bundleable
under our MIT repo without a per-track credit file, and the catalogue is orchestral/quirky rather than
tech/corporate. Commercial: yes with credit. Runtime download: no API.

### 2.12 YouTube Audio Library — tied to YouTube

Help page, https://support.google.com/youtube/answer/3376882:

> In the Audio Library in YouTube Studio, you can find royalty-free production music and sound effects to use
> in your videos. [...] The Audio Library is found exclusively in YouTube Studio.
>
> If you're using a track with a Creative Commons license, you must credit the artist in your video's
> description.

Two licence types: standard (no credit) and Creative Commons (credit in the description). The library exists
only inside YouTube Studio, has no API, and its terms are aimed at videos published on YouTube. Commercial:
yes on-platform. Redistribute: no. Runtime download: no. Use only if the launch video is YouTube-only.

### 2.13 Uppbeat — account-bound, credit on the free tier

Basic License, https://uppbeat.io/uppbeat-basic-license:

> If you are a Free User, you must ensure that the appropriate Credit is given whenever you use the Music. This
> is a material term of this Agreement.
>
> The Permitted Media may not be distributed via broadcast television, video-on-demand streaming platforms,
> radio or cinema. [...] The Permitted Media may not be distributed via paid advertisements.
>
> You may not share, redistribute or resell the Content, including but not limited to the original audio, the
> project file, uncompressed animation, or lookup table.

(`https://uppbeat.io/license` 404s; the Basic and Pro licence pages are the citable ones.) Commercial: yes
(paid tier without credit). Redistribute in repo: no. Runtime download: no API, account-bound; per-user only.
Also unusable for paid ads or broadcast.

### 2.14 Artlist — paid, and automated download is explicitly prohibited

Artlist License, effective 15 February 2026,
https://artlist.io/help-center/privacy-terms/artlist-license:

> You can download as long as you have a paid subscription [...] "Reasonable" means that you can download up to
> 40 songs, 100 SFX, 40 templates, and/or 100 clips/footage/animations/3D per day. We consider downloading
> Assets by any automatic means, such as software, bots, etc., as not reasonable, and therefore it is
> prohibited.
>
> Artlist Assets may only be used as integrated elements within broader Projects and may not be used, copied,
> distributed, performed, presented, sold, licensed, shared, or otherwise exploited as standalone content [...]
> nor may they be used to create derivative works like remixes or covers, or included in datasets for machine
> learning, AI training [...]

Commercial: yes, subscription required (Pro for client work; Social is personal channels only; broadcast needs
Max Business/Enterprise). Redistribute in repo: no. Runtime download: **no** — automatic download is a licence
breach. `https://artlist.io/license` and `/terms-of-use` 404; the help-centre licence page is the valid source.

### 2.15 Epidemic Sound — paid, account-bound

Paid subscription with per-plan commercial coverage (individual, teams, enterprise). The public terms URL
`https://www.epidemicsound.com/terms-of-use/` returns 404 (page not found), so no quote is recorded here; treat
as "paid, account-bound, check the plan" and never bundle. Runtime download: no documented asset API, and their
terms are account-bound in the same way as Artlist.

### 2.16 Ours — numpy synthesis (no third party at all)

`keepframe/launch/audio.py` generates every SFX and the music bed from numpy/scipy. No sample, no licence
obligation, waveform reproducible from a seed. This is the only source that is simultaneously free,
bundleable, runtime-safe, modifiable and safe for AI use. It is also the fallback when a user has no library
account: the video still gets a full sound pass.

---

## 3. Decision table

Commercial use = may the finished video be monetised. Repo = may the file itself live in this MIT repository.
Runtime = may Keepframe fetch it during a run (API or ToS).

| source | licence | commercial use | attribution needed | may redistribute in our repo | may download at runtime (API, ToS) | quality notes |
| --- | --- | --- | --- | --- | --- | --- |
| Kenney packs | CC0 1.0 | yes | no (optional) | yes | no API; signed links expire — vendor once | clean, small, game-UI flavoured; no whoosh/typing/riser/bed |
| freesound CC0 filter | CC0 1.0 | yes | no | yes | yes — APIv2 + OAuth2 for originals | uneven; needs curation per category |
| freesound CC-BY | CC-BY 4.0 | yes | yes, per sound | yes with credit list | yes — APIv2 | same; credit bookkeeping per file |
| Sonniss GDC | custom EULA v2.0 | yes | no | no | no API; multi-GB per-user download | best free foley/impacts; AI training banned |
| Pixabay (pre-2019) | CC0 | yes | no | yes (pre-2019 only) | no audio API; mass download banned | mixed; good ambience, weak UI |
| Pixabay (post-2019) | Pixabay Content License | yes | no | no (standalone ban) | no audio API | same catalogue, cannot ship files |
| Mixkit SFX | Mixkit SFX Free License | yes | no | no | no API; per-user only | strong transition/UI selection, short |
| Mixkit music | Mixkit Stock Music Free License | yes (not TV/radio) | no | no | no API; per-user only | usable beds, browsable by mood/genre |
| Zapsplat Basic | Zapsplat Standard License | yes (incl. broadcast) | yes ("ZapSplat") | no | no API; account + daily limits | broad and clean; MP3 only |
| Zapsplat Premium | Zapsplat Standard License | yes | no | no | no API; account-bound | WAV, lifetime licence for downloaded files |
| OpenGameArt CC0 | CC0 1.0 | yes | no | yes | no API; direct file links | game-oriented, variable |
| BBC RemArc | RemArc Content Licence | no | n/a | no | no | archival, unique; commercial via Pro Sound Effects |
| Free Music Archive | per-track CC | depends on track | depends (BY) | CC0 yes, BY with credit | no stable API | curation needed; catalogue moved |
| FreePD | CC0 (site closed) | — | — | — | — | gone; do not use |
| Incompetech | CC-BY 4.0 | yes | yes | with credit list | no API | not tech/corporate in feel |
| YouTube Audio Library | YT Audio Library / CC-BY | yes on YouTube | CC-BY tracks only | no | no API (Studio only) | ties the video to YouTube |
| Uppbeat free | Uppbeat Basic License | yes (no broadcast/paid ads) | yes | no | no API; account-bound | good modern beds |
| Uppbeat paid | Uppbeat Pro License | yes (no broadcast/paid ads) | no | no | no API; account-bound | same catalogue, WAV |
| Artlist | Artlist Pro/Social License | yes, subscription | no | no | **no — automatic download prohibited** | high production value; broadcast needs Max Business |
| Epidemic Sound | subscription (terms 404) | yes, per plan | no | no | no documented API; account-bound | high production value |
| our synthesis | our own code (MIT) | yes | no | yes | n/a — generated in-process | fully controllable; needs taste in the params |

---

## 4. Recommendation

### (a) Ships inside the repo

1. **Kenney CC0 packs** — vendor the audio folders only, not the previews or the source art, under
   `assets/sfx/kenney/<pack>/`. Add one block to `THIRD_PARTY_NOTICES.md` quoting the `License.txt`
   ("Creative Commons Zero, CC0", commercial use, credit optional) with the pack URLs. Interface Sounds for
   click/tick/glitch/blip, UI Audio for click variants, Impact Sounds for foley hits, Digital Audio for
   stylised risers/tones, Music Jingles for stingers.
2. **Our own synthesis** — `keepframe/launch/audio.py` for whoosh, swoosh, pop, type, riser, sub boom, shimmer,
   glitch touch-ups and the music bed. This is the only path that covers all eleven categories with zero
   licence surface, and it makes the default sound pass work for a user with no accounts at all.

Nothing else goes in the repo. CC-BY is legally bundleable with a credit list, but it is not worth the
bookkeeping for this feature, and our rule is CC0/public domain for bundled media.

### (b) Fetched at runtime with the user's own account/API key

- **freesound** — the one clean runtime integration: APIv2 search with `filter=license:"Creative Commons 0"`,
  previews without OAuth2 (good enough for UI/transition one-shots), originals with the user's OAuth2 token.
  Cache results, respect 60 req/min, and record each sound's id + licence in the project so the credit is
  reproducible.
- **Pixabay** — no audio API; if a user wants a specific Pixabay sound, they download it themselves and pass a
  local path. Keepframe must not scrape or mirror.
- **Sonniss, Zapsplat, Mixkit, Uppbeat, Artlist, Epidemic** — per-user download only. Expose a
  "sound library folder" setting (`--sfx-dir`), verify each file's hash and let the user own the licence
  question. Never bundle, never cache to a shared store, never fetch into a repo directory.

### (c) Avoid

- **BBC RemArc** and **YouTube Audio Library** for a commercial launch video (non-commercial; YouTube-only).
- **FreePD** (closed) and **Free Music Archive** as a build target (no stable API, per-track licences).
- **Artlist/Epidemic automation** — automatic download is explicitly prohibited by Artlist and account-bound at
  Epidemic; a "fetch it for me" feature would put the user in breach.
- **Pixabay/post-2019 and Mixkit files in the repo** — both forbid standalone redistribution; this is the
  mistake that looks harmless and is not.

### Music beds at 100–130 BPM

- Default: `music(bpm, dur, seed, mood="tech")` in `keepframe/launch/audio.py` — four-on-floor, offbeat hats,
  pumped pad, bass, arp; intro → build → main → outro with a final hit, so the last impact lands on the tail.
  100–128 BPM is the useful range for launch pacing (90 feels like a product tour, 140 like a game trailer).
- If the user wants a produced track: Mixkit's corporate/technology tag pages (free, web/social only, not
  broadcast) or Zapsplat's music section (free with credit, broadcast allowed) are the best zero-cost options;
  Uppbeat's paid tier for no-credit web use; Artlist/Epidemic only when the budget and the broadcast terms
  justify it. All of these arrive as a user-supplied file.

---

## 5. Kenney pack inventory

Downloaded from the signed links on each asset page, unzipped under `eval/sfx/<pack>/` (gitignored, never
committed). Durations and formats measured with `ffprobe`; per-file data in `eval/sfx/_inventory.json`. Counts
exclude the one `Preview.ogg` that some packs ship.

| pack | sounds | total | sample rate | what it actually contains |
| --- | --- | --- | --- | --- |
| interface-sounds | 100 | 30.1 s | 44.1 kHz mono | click(5), tick(3), glitch(4), confirmation(4), question(4), error(8), select(8), switch(7), scroll(5), drop(4), back/close/open(12), glass(6), maximize/minimize(18), pluck(2), bong, scratch(5), toggle(4) |
| ui-audio | 51 | 13.4 s | 44.1 kHz stereo | click(5), mouseclick, mouserelease, rollover(6), switch(38) |
| impact-sounds | 130 | 52.3 s | 44.1 kHz stereo | 26 families × 5 takes: metal/glass/wood/plate/tin/plank/bell/punch/soft/mining + five footstep surfaces |
| digital-audio | 62 | 48.3 s | 44.1 kHz mono | laser(9), zap(2), zap two/three-tone(4), powerUp(12), phaserUp(7), phaserDown(3), phaseJump(5), pepSound(5), spaceTrash(5), tone/two/three/low/high(9) |
| music-jingles | 85 | 64.9 s | 44.1 kHz stereo | 5 styles × 17 stings: NES, PIZZI, SAX, STEEL, HIT |

428 sounds, 209 s in total. The longest is 1.94 s (`interface-sounds/Audio/select_006.ogg`); most UI sounds are
60–100 ms, so they are one-shots, not beds. Nothing in these packs is a whoosh, typing bed, sub boom, shimmer or
100–130 BPM bed, which is exactly the gap the synth recipes fill.

---

## 6. Appendix: tested synthesis recipes

These are the recipes that were run to produce `eval/sfx/_dsp/*.wav` (eleven files, verified with ffprobe and a
spectral sanity check); `keepframe/launch/audio.py` is the production version (48 kHz, stereo, -3 dBFS, fades,
seeded). Dependencies are numpy + scipy only.

```python
import numpy as np
from scipy.signal import lfilter

SR = 44100

def _bp(x, f, q=1.2, sr=SR):                        # biquad band-pass
    w0 = 2 * np.pi * f / sr
    alpha = np.sin(w0) / (2 * q)
    return lfilter([alpha, 0, -alpha], [1 + alpha, -2 * np.cos(w0), 1 - alpha], x)

def _bp_sweep(x, f0, f1, q=1.2, sr=SR, block=128):  # gliding band-pass, block-wise biquads
    n = len(x); y = np.zeros(n); zi = np.zeros(2); steps = max(1, n // block)
    freqs = np.geomspace(f0, f1, steps)
    for i in range(0, n, block):
        w0 = 2 * np.pi * freqs[min(i // block, steps - 1)] / sr
        alpha = np.sin(w0) / (2 * q)
        y[i:i+block], zi = lfilter([alpha, 0, -alpha], [1 + alpha, -2 * np.cos(w0), 1 - alpha],
                                   x[i:i+block], zi=zi)
    return y

def _lp(x, f, sr=SR):
    a = np.exp(-2 * np.pi * f / sr); return lfilter([1 - a], [1, -a], x)

def _hp(x, f, sr=SR):
    a = np.exp(-2 * np.pi * f / sr); return lfilter([(1 + a) / 2, -(1 + a) / 2], [1, -a], x)

def _norm(x, peak=0.89):
    return x / (float(np.max(np.abs(x))) or 1.0) * peak

def whoosh(dur=0.9, f0=300, f1=3600, q=1.4, seed=0):
    rng = np.random.default_rng(seed); n = int(dur * SR); t = np.linspace(0, 1, n)
    amp = (t ** 0.55) * ((1 - t) ** 1.1) * 2.6
    body = _bp_sweep(rng.standard_normal(n), f0, f1, q)
    air = _bp_sweep(np.random.default_rng(seed + 1).standard_normal(n), f0 * 2.2, f1 * 1.8, 0.8)
    return _norm(np.tanh(1.2 * (body * amp + 0.25 * air * amp)))

def pop(dur=0.11, f_start=900, f_end=190, seed=0):
    rng = np.random.default_rng(seed); n = int(dur * SR); t = np.arange(n) / SR
    f = f_end + (f_start - f_end) * np.exp(-t / 0.014)
    sine = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.038)
    k = _bp(rng.standard_normal(n), 4200, 0.8) * np.exp(-t / 0.0018)
    return _norm(sine + 0.5 * k, 0.8)

def click(dur=0.008, f=2400, q=1.5, seed=0):
    rng = np.random.default_rng(seed); n = int(dur * SR); t = np.arange(n) / SR
    x = _bp(rng.standard_normal(n), f, q) * np.exp(-t / 0.0016)
    x[:12] += np.linspace(0.9, 0.0, 12) * rng.standard_normal(12)
    return _norm(_hp(x, 220), 0.65)

def tick(dur=0.02, f=4200, seed=0):
    rng = np.random.default_rng(seed); n = int(dur * SR); t = np.arange(n) / SR
    ping = np.sin(2 * np.pi * f * t) * np.exp(-t / 0.0035)
    edge = _bp(rng.standard_normal(n), f * 1.3, 2.0) * np.exp(-t / 0.001)
    return _norm(_hp(0.7 * ping + 0.6 * edge, 500), 0.6)

def typing(dur=1.2, keys=6, seed=0):
    rng = np.random.default_rng(seed); n = int(dur * SR); out = np.zeros(n + SR // 4)
    pos = int(0.04 * SR)
    for _ in range(keys):
        m = int(0.055 * SR) + SR // 8; t = np.arange(m) / SR
        knock = np.sin(2 * np.pi * rng.uniform(140, 260) * t) * np.exp(-t / rng.uniform(0.012, 0.03))
        clk = _bp(rng.standard_normal(m), rng.uniform(1800, 4200), 1.2) * np.exp(-t / 0.0025)
        out[pos:pos + m] += _norm(0.7 * knock + 0.5 * clk, rng.uniform(0.35, 0.7))
        pos += int(rng.uniform(0.04, 0.13) * SR)
        if pos >= n:
            break
    end = int(np.nonzero(np.abs(out) > 0.01)[0][-1]) + int(0.03 * SR)
    return _norm(out[:min(end, n)], 0.75)

def riser(dur=2.2, f0=170, f1=2600, seed=0):
    rng = np.random.default_rng(seed); n = int(dur * SR); t = np.arange(n) / SR
    f = f0 * (f1 / f0) ** (t / dur); ph = 2 * np.pi * np.cumsum(f) / SR
    tone = np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.12 * np.sin(3 * ph)
    air = _bp_sweep(rng.standard_normal(n), 500, 7000, 0.9)
    trem = 0.82 + 0.18 * np.sin(2 * np.pi * (3 + 9 * t / dur) * t)
    return _norm((0.8 * tone + 0.45 * air) * (t / dur) ** 2.0 * trem)

def boom(dur=1.1, f_hi=115, f_lo=36, seed=0):
    rng = np.random.default_rng(seed); n = int(dur * SR); t = np.arange(n) / SR
    f = f_lo + (f_hi - f_lo) * np.exp(-t / 0.07)
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.30)
    crack = _bp(rng.standard_normal(n), 900, 0.7) * np.exp(-t / 0.012)
    body = 0.6 * np.sin(2 * np.pi * 62 * t) * np.exp(-t / 0.18)
    return _norm(np.tanh(1.8 * (sub + 0.45 * crack + body)), 0.92)

def shimmer(dur=0.9, base=2100, seed=0):
    rng = np.random.default_rng(seed); n = int(dur * SR); t = np.arange(n) / SR; y = np.zeros(n)
    for r in (1.0, 1.5, 2.02, 2.66, 3.01, 4.03):
        f = base * r * rng.uniform(0.995, 1.005); delay = int(rng.uniform(0, 0.12) * SR)
        e = np.zeros(n); m = n - delay
        e[delay:] = np.exp(-np.arange(m) / (rng.uniform(0.12, 0.42) * SR))
        y += np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)) * e * (0.9 / r)
    for _ in range(26):
        p = int(rng.uniform(0, 0.8) * SR); m = min(int(rng.uniform(0.01, 0.035) * SR), n - p)
        tt = np.arange(m) / SR
        y[p:p+m] += np.sin(2 * np.pi * rng.uniform(3000, 8000) * tt) * np.exp(-tt / 0.006) * rng.uniform(0.05, 0.18)
    return _norm(y, 0.7)

def glitch(dur=0.55, seed=0):
    rng = np.random.default_rng(seed); chunks = []; t_left = dur
    while t_left > 0.02:
        m = int(min(t_left, rng.uniform(0.015, 0.06)) * SR); t = np.arange(m) / SR
        kind = rng.integers(0, 3)
        if kind == 0:
            c = np.sign(np.sin(2 * np.pi * rng.uniform(180, 1400) * t)) * 0.5
        elif kind == 1:
            c = rng.standard_normal(m) * 0.5
        else:
            c = np.round(np.sin(2 * np.pi * rng.uniform(200, 900) * t) * 6) / 6
        chunks += [c * np.hanning(m) ** 0.25] * (2 if rng.random() < 0.35 else 1)
        chunks.append(np.zeros(int(rng.uniform(0.002, 0.012) * SR))); t_left -= m / SR
    return _norm(_lp(np.concatenate(chunks)[: int(dur * SR)], 9000), 0.8)

def blip(dur=0.18, f1=880, f2=1320, seed=0):
    n = int(dur * SR); t = np.arange(n) / SR; split = int(0.58 * n)
    a = np.sin(2 * np.pi * f1 * t[:split]) * np.exp(-t[:split] / 0.045)
    b = np.sin(2 * np.pi * f2 * t[split:]) * np.exp(-t[split:] / 0.06)
    y = np.concatenate([a, b]); y[:40] *= np.linspace(0, 1, 40)
    return _norm(y, 0.75)
```

Parameter ranges worth keeping in the event schema:

| recipe | dur (s) | key parameters | measured on the generated file |
| --- | --- | --- | --- |
| whoosh | 0.45–1.6 | f0 220–300, f1 2800–4200, q 1.2–1.6 | 0.9 s: peak energy swept 220 → 2806 Hz |
| whoosh_long | 1.4–2.2 | f0 200–260, f1 3400–4800 | 1.6 s: 281 → 3416 Hz |
| pop | 0.08–0.16 | f_start 700–1100, f_end 160–240 | 0.11 s: 545 → 163 Hz |
| click | 0.006–0.012 | f 1800–3200, q 1.2–1.8 | 8 ms: 2.4 kHz band |
| tick | 0.012–0.03 | f 3500–6000 | 20 ms: 4.2 kHz |
| typing | 0.5–2.0 | keys 4–10, jitter 40–130 ms, knock 140–260 Hz | 0.49 s: ~180–256 Hz knocks |
| riser | 1.2–3.0 | f0 150–240, f1 2000–3000 | 2.2 s: 234 → 2143 Hz |
| boom | 0.7–1.6 | f_hi 90–140, f_lo 32–45 | 1.1 s: 54 → 38 Hz |
| shimmer | 0.5–1.4 | base 1600–2600, 6 partials, 20–30 grains | 0.9 s: 2.1–4.2 kHz |
| glitch | 0.3–0.8 | slice 15–60 ms, repeat p=0.35, lowpass 8–10 kHz | 0.55 s: staged repeats |
| blip | 0.12–0.30 | f1 700–1000, f2 1100–1600 | 0.18 s: 866 → 1333 Hz |

Mix guidance that made these sit together: SFX peak at -3 dBFS and get the per-kind offsets already in
`DEFAULT_GAIN_DB` (impact 0, whoosh -5, riser -3, pop -6, click -10 dB); the bed sits -26 dB under speech-free
video and ducks 6–9 dB under impacts; the sum is soft-limited and mastered to -14 LUFS / -1 dBTP. Short sounds
on a 44.1 kHz bed need no resampling beyond the mixer's own; if the video is 48 kHz, generate at 48 kHz
directly (as `audio.py` does) rather than resampling 44.1 kHz assets.

### Stereo placement and doppler

The recipes above are mono; the composition's `pan` field needs a placement stage. Equal-power pan plus a
sub-10 ms Haas delay gives width without a reverb, and it is what makes a whoosh read as travelling across the
frame rather than switching sides:

```python
def stereo(x, pan=0.0, width=0.6, haas=0.008, sr=44100):
    """Equal-power pan of a mono source, widened by a short Haas delay."""
    pan = float(np.clip(pan, -1.0, 1.0))
    th = (pan + 1.0) * np.pi / 4.0                 # -1 left, 0 centre, +1 right
    gl, gr = np.cos(th) * np.sqrt(2.0), np.sin(th) * np.sqrt(2.0)
    d = int(haas * sr * (0.5 + 0.5 * width))
    early = np.concatenate([x, np.zeros(d)])
    late = np.concatenate([np.zeros(d), x])
    a = 0.5 + 0.5 * width
    left = early * a + late * (1.0 - a) * (0.5 - 0.5 * pan)
    right = late * a + early * (1.0 - a) * (0.5 + 0.5 * pan)
    y = np.stack([left * gl, right * gr], axis=1)
    return y / (np.max(np.abs(y)) or 1.0) * 0.89

def doppler(x, f_lo=0.85, f_hi=1.25, sr=44100):
    """Pitch glide past the listener: resample-time warp, length preserved."""
    n = len(x); t = np.linspace(0.0, 1.0, n)
    rate = f_lo * (f_hi / f_lo) ** t          # <1 receding, >1 approaching
    pos = np.cumsum(rate); pos -= pos[0]
    pos *= (n - 1) / max(pos[-1], 1e-9)
    return np.interp(pos, np.arange(n), x)
```

Verified: `stereo(whoosh(), pan=-1)` leaves all energy in L (balance 1.00), `pan=+1` all in R (0.00),
`pan=0` equal (0.50); `doppler()` returns the same sample count and stays finite. Parameter ranges: pan
-1..1 across a transition (start at the outgoing shot's side, end on the incoming one's), width 0.3–0.8 for UI
and 0.8–1.0 for whooshes, Haas 4–12 ms (above ~15 ms it becomes an audible echo), doppler f_lo 0.8–0.9 /
f_hi 1.2–1.3 over the last 60–80 % of the sound. Do not pan impacts or the music bed; do pan whooshes, ticks,
pops and blips.

---

## 7. Follow-ups

- Add the Kenney block to `THIRD_PARTY_NOTICES.md` when the packs are actually vendored; no notice is
  legally required but the `License.txt` quote makes the provenance auditable.
- If a freesound path is built: store `{sound_id, username, licence, url}` next to each chosen sound and emit a
  credits block, so CC-BY picks cannot be forgotten.
- Re-check the Sonniss licence before quoting it anywhere: it is versioned (v2.0, 27 Aug 2026) and older
  wording ("media production only") is still widely copied around the web.
