# Recreate a 2D reference and change its text

This example analyzes a two-second synthetic reference, changes the detected text from **New** to **Now**, and renders an MP4. The example uses the default `content_only` preset, which keeps measured motion type, direction, distance, duration, and temporal relations.

[Download the reference MP4](assets/example/reference.mp4) · [Download the edited MP4](assets/example/edited.mp4)

![Frame 30 of the synthetic reference on the left, and the reconstructed frame with Now on the right](assets/example/frame-30.png)

The reconstruction approximates the appearance of the original. The verifier checks the kept motion predicates and the rendered layer observations for this example.

## Reproduce the example

From the repository root, activate the environment from the [source installation guide](installation.md#from-a-source-checkout-linux). Run these commands on Linux with the OCR extra installed. Captions and GPU refinement are disabled for this walkthrough. Use a fresh output directory so the analysis starts at version `v1`.

```bash
work="$(mktemp -d)"
keepframe analyze --video docs/assets/example/reference.mp4 --start 0 --end 59 --out "$work" --no-captions --no-refine
keepframe correct --root "$work" --scene s1 --op text --args '{"element_id":"e4","text":"Now"}'
scene="$work/scenes/s1/scene.v2.json"
keepframe compose --scene "$scene" --out "$work/edited.html"
keepframe render --scene "$scene" --html "$work/edited.html" --out "$work/edited" --mp4
keepframe verify --scene "$scene" --render-json "$work/edited/render.json"
printf '%s\n' "$work/edited/render.mp4"
```

The edit targets `e4`, the **New** text track in the verified run. If OCR on your system assigns different IDs, inspect the saved `scene.v1.json` and use the corresponding text element. The Linux CPU run produced 60 H.264 frames at 640×360 and passed all 203 active keep predicates.
