# Keepframe Documentation

Keepframe generates SaaS launch videos from product URLs and reference clips, and turns flat 2D motion graphics and UI screen recordings into editable scenes for MP4 export or After Effects.

- [Interactive Web Demo](https://westernbear.github.io/Keepframe/) (zero-install browser preview)
- [Quickstart](../README.md#quickstart)
- [Installation & Docker Deployment](installation.md)
- [Worked Reference-to-MP4 Example](example.md)
- [Launch Videos & QA](qa/launch/README.md)
- [After Effects Extension Guide](after-effects.md) · [Install & Live Check](qa/ae-extension/live-check.md)
- [CLI Command Reference](cli.md)
- [Architecture, API & Limits](architecture.md)
- [Support & Bug Reports](../SUPPORT.md)
- [Release and Launch Checklist](releasing.md)

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `pip install` cannot find the project | Run it from the cloned `Keepframe` directory inside the virtual environment, or install from PyPI. |
| OCR dependencies fail to install | Use Python 3.12 for the `[ocr]` extra. |
| Chromium is missing during rendering | Run `playwright install chromium` in the same environment. |
| MP4 render or verification reports missing executables | Check that both `ffmpeg` and `ffprobe` are on your `PATH`. |
| Changing UI language | Initial UI language follows your browser's `Accept-Language` header (`ko` for Korean browsers, `en` otherwise); switch anytime via the header language toggle. |
| Agent editing asks for a model connection | Configure a provider in the app for agent-driven edits. The demo review and worked CLI example run without one. |

Evaluations and known limits: [core-flow evaluation](qa/core-flow/README.md), [round-2 evaluation](qa/round2/README.md), [reference review QA](qa/reference-analysis/README.md), and [launch studio review](qa/create/keepframe-launch-review.md).
