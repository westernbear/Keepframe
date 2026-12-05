# Contributing to Keepframe

Use the [quickstart](README.md#quickstart) to run the maker UI. Install `.[dev]` in the same virtual environment and run the relevant Python tests before opening a pull request.

```bash
python -m pip install '.[dev]'
python -m pytest -m 'not browser and not gpu and not ocr'
```

For frontend changes, run `npm ci`, `npm run typecheck`, `npm test`, `npm run lint`, and `npm run build` from `frontend/`. Commit the rebuilt static app when your changes affect it.

Include a concise description, reproduction steps or a synthetic sample, and the checks you ran. Use the [support guide](SUPPORT.md) for bug reports and questions, and the [security policy](SECURITY.md) for private vulnerability reports. Follow the [code of conduct](CODE_OF_CONDUCT.md).
