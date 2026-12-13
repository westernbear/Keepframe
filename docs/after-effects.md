# After Effects Integration

Install the signed CEP extension once and pair once per server. **Send to AE** (`AE로 보내기`) builds an editable composition from the selected scene version. Keepframe owns the comp and warns before overwriting hand edits to its managed layers. User layers and user effects on retained layers survive updates.

## Verify against AE

**Verify against AE** (`AE와 비교`) compares the existing AE comp with Keepframe's render of the selected scene version. When AE has another version, Keepframe sends the selected one first.

- Compares 16 sampled frames, or all frames for a shorter scene.
- Passes when mean normalized RGB L1 is `≤ 0.025` and every frame's L1 is `≤ 0.04` (`VERIFY_MEAN_MAX` and `VERIFY_FRAME_MAX`).
- AE 26.5 live checks measured a worst mean of `0.0115` and worst frame of `0.0188`; the thresholds are twice those values, rounded up to a multiple of `0.005`.
- Text regions with a substituted requested font are excluded from that score and reported separately in the web **After Effects** card.
- Open **Details** (`자세히`) for the thresholds, up to three worst-frame image comparisons, and localized font-region differences. Latest-job warnings have their own closed disclosure with a count; past jobs show only their outcome and time.

Precomposing or deleting a Keepframe layer in AE makes the next send create it again in the main comp without a hand-edit warning, so precompose Keepframe layers only after the final send.

## Compatibility & Upgrading

Target: AE 24.0+ on Windows. The current bundle's manifest requires AE 24.1+. See the [build, install, and live-check guide](qa/ae-extension/live-check.md). Final render, package, and live agent control arrive in later slices.

When upgrading, remove the old `Scripts/ScriptUI Panels/keepframe_panel.jsx` from the After Effects installation, install the new ZXP, then fully quit and restart AE. The `KEEPFRAME_AE_RELAY_*` environment variables are no longer used.

## Docker ZXP Signing

Docker images build and sign the ZXP themselves (a Wine stage in `Dockerfile`), so **AE 확장 다운로드** works out of the box. Each image build makes a new self-signed certificate; to keep one publisher identity across upgrades, sign from a source checkout with `scripts/build_zxp.sh` (it keeps its certificate in `~/.config/keepframe`) and mount that `keepframe.zxp` over `keepframe/ae/static/keepframe.zxp` inside the container.
