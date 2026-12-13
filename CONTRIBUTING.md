# Contributing to Keepframe

Use the [source installation guide](docs/installation.md#from-a-source-checkout-linux) to run the maker UI. Install the test dependencies in the same environment and run the relevant Python tests before opening a pull request.

```bash
python -m pip install '.[dev,llm]'
python -m pytest -m 'not browser and not gpu and not ocr and not network'
```

For frontend changes, run `npm ci`, `npm run typecheck`, `npm test`, `npm run lint`, and `npm run build` from `frontend/`. Commit the rebuilt static app when your changes affect it.

Include a concise description, reproduction steps or a synthetic sample, and the checks you ran. Use the [support guide](SUPPORT.md) for bug reports and questions, and the [security policy](SECURITY.md) for private vulnerability reports. Follow the [code of conduct](CODE_OF_CONDUCT.md).

## Good first issues

New to Keepframe? Look for open tasks labeled [`good first issue`](https://github.com/westernbear/Keepframe/labels/good%20first%20issue) — scoped to take roughly 1–2 hours with clear verification steps, including:

- Bundled font and launch-video motion preset additions
- macOS / Windows local installation and setup ergonomics
- UI copy refinements and additional localization support

Keep changes focused and include the checks you ran. See the [release checklist](docs/releasing.md) for publishing and community follow-up.
