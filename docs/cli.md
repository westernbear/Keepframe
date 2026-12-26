# CLI Reference

## Commands

| Command | Role |
| --- | --- |
| `serve` | Maker UI. `/admin` on by default; `--no-admin` turns it off |
| `analyze` | Video to IR |
| `compose` | Scene JSON to HTML + GSAP |
| `render` | `aes` (aesthetic-plusplus) frames, optional MP4 |
| `verify` | Schema, keep predicates, frame compare |
| `correct` | Review ops on a scene |
| `synth` | Synthetic scene |
| `gate-m1` / `gate-m2` | Synthetic gates |
| `gate-m2-real` | Real-clip evaluation; `--max-frames` defaults to 150 |
| `score` | Print a scene as a Motion Score (`keepframe.score/2`) |
| `launch` | Reference + prompt + product URL to a launch video with sound |
| `style-extract` | Scene to style DNA JSON |
| `style-diff` | Compare two style DNA files |
| `brand-fetch` | Site to `brand.json`; `--browser-fallback` when static finds nothing |
| `create` | Reference scene + brand to a new project; `--brand-accent`, `--no-fit`, `--clean`, `--review` |
| `render-project` | Compose, render, verify, and stitch every scene in `project.json` |
| `polish` | Deterministic quality checks; `--out` writes the autofixed scene |
| `eval-create` | Synthetic creation gate |

## Common Workflows

### Analyze, compose, render, verify, and correct

```bash
keepframe analyze --video ref.mp4 --start 0 --end 90 --out ./out
keepframe analyze --video ui.mp4 --start 0 --end 90 --out ./ui-out --ui --no-captions
keepframe compose --scene ./out/scenes/s1/scene.json --out ./out/comp.html
keepframe render --scene ./out/scenes/s1/scene.json --html ./out/comp.html --out ./out/frames --mp4
keepframe verify --scene ./out/scenes/s1/scene.json --render-json ./out/frames/render.json
keepframe correct --root ./out --scene s1 --op text --args '{"element_id":"e3","text":"New title"}'
```

- `--end` is inclusive.
- `render --backend aes` (the default) draws the scene with the [aesthetic-plusplus](https://github.com/westernbear/aesthetic-plusplus) `aes` binary (`--aes-bin` / `KEEPFRAME_AES_BIN` / `PATH`); `verify` probes layer geometry through `aes inspect` by default (`--probe-backend none` turns it off).
- `keepframe verify --reference` compares motion by element id.
- `correct` ops: `reassign`, `mask`, `bbox`, `text`.
- `analyze --ui` enables UI parsing; `--no-captions` skips optional VLM captions.
- `analyze --ocr-max-side N` caps the longest side of the OCR detection input in pixels. It is an opt-in speed/accuracy trade-off (default off); smaller detection images can lose text tracks. In round 2, capping changed `envato1` from 9→5 and `ig2` from 15→8 text tracks and cost `envato1` `+0.0116` `mean_l1`. Leave it unset for full-size OCR detection.

### Launch video generation

```bash
keepframe launch --ref ref.mp4 --url https://example.com --prompt "AI issue triage" --out ./launch --duration 20
keepframe launch --ref ref.mp4 --url https://example.com --out ./launch-9x16 --size 1080x1920
keepframe launch --mode aes-agent --ref ref.mp4 --url https://example.com --prompt "Keepframe: Motion graphics studio" --out ./launch-aes --workspace ./data/workspace
```

- `--mode template|aes-agent`: `template` (default) lowers the blueprint through Keepframe's launch templates (`keepframe.scene/2`); `aes-agent` assimilates the reference into `dossier/dossier.json` (`keepframe.dossier/1`) and `<workspace>/style_memory/`, stages resolved BGM and product assets into `assets/`, and runs a closed-loop `ae.comp` (`keepframe.scene/3`) compile → `aes inspect` → keyframe critique → repair loop.
- `--music track.mp3` uses your own licensed track; edits align to its beats and the logo lands on its drop (in `aes-agent` mode, the track and BPM/drop metadata are staged into `assets/bgm.*` for `ae.audio.track(...)`).
- Rendering uses the `aes` binary (aesthetic-plusplus, `--engine aes`, the only launch engine); site capture still needs Playwright's Chromium.
- `--workspace` uses that workspace's LLM settings (and persistent `style_memory/` store) to write copy or `ae.comp` programs; without one, `template` mode cuts copy from the page text.
- A hand-written `ref.read.json` (template mode) or `ref.dossier.json` (assimilation mode) next to the reference overrides the vision model's read.
- Evaluation report: [launch QA](qa/launch/README.md).

### Evaluation

Real-clip evaluation caps each clip with `--max-frames`. Prompt evaluation previews typed edits on project copies without executing them:

```bash
keepframe gate-m2-real --clips eval/clips --out eval/out/final --max-frames 150
python scripts/eval_prompts.py --project eval/out/final/ig2 --scene s1 --workspace ./data/workspace
```

Results: [core-flow evaluation](qa/core-flow/README.md), [round-2 evaluation](qa/round2/README.md).
