# Keepframe documentation

Keepframe reconstructs flat 2D motion graphics and UI screen recordings as editable scenes. Start with the local demo or use the example to run analysis, make a text edit, and export MP4.

- [Install and try the demo](../README.md#quickstart)
- [Worked reference-to-MP4 example](example.md)
- [After Effects extension setup](qa/ae-extension/live-check.md)
- [CLI command reference](../README.md#cli)
- [Reference analysis and correction](../README.md#reference-analysis-review)
- [Expected input limits](../README.md#limits)
- [Support and bug reports](../SUPPORT.md)

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `pip install` cannot find the project | Run it from the cloned `Keepframe` directory inside the virtual environment. |
| OCR dependencies fail to install | Use Python 3.12 for the `[ocr]` extra. |
| Chromium is missing during rendering | Run `playwright install chromium` in the same environment. |
| MP4 render or verification reports missing executables | Check that both `ffmpeg` and `ffprobe` are on your `PATH`. |
| UI opens in Korean | Use the header language toggle. |
| Agent editing asks for a model connection | Configure a provider in the app for agent-driven edits. The demo review and worked CLI example run without one. |

The [reference review QA](qa/reference-analysis/README.md), [core-flow evaluation](qa/core-flow/README.md), and [round-2 evaluation](qa/round2/README.md) document tested workflows and known limitations.
