# Installation & Deployment

## Python

The base package requires Python 3.11+. Use Python 3.12 for the OCR extra. For clip analysis and MP4 output, install [FFmpeg](https://ffmpeg.org/) and put `ffmpeg` and `ffprobe` on your `PATH`. Install Chromium for product/site capture (`ingest`, `brand`); rendering itself uses the [`aesthetic-plusplus`](https://github.com/westernbear/aesthetic-plusplus) `aes` binary — build it (`cargo build --release` in that repo) and expose it via `KEEPFRAME_AES_BIN` or `PATH`.

Use the [source checkout](#from-a-source-checkout-linux) for a fresh install. After a PyPI release is available, you can use `uvx keepframe serve --workspace ./data/workspace --no-admin` to open the built-in sample. For capture, install Keepframe and Chromium in the same virtual environment.

```bash
python -m pip install "keepframe[ocr]"
playwright install chromium
keepframe serve --workspace ./data/workspace --no-admin
```

### From a source checkout (Linux)

```bash
git clone https://github.com/westernbear/Keepframe.git
cd Keepframe
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install '.[ocr]'
playwright install chromium
keepframe serve --workspace ./data/workspace --no-admin
```

- Base package only (Python 3.11+, skips OCR): `python -m pip install .`
- Optional GPU sprite refinement: `python -m pip install '.[gpu]'`
- Agent LLM integration (`litellm`): `python -m pip install '.[llm]'`

### NVIDIA CUDA OCR (`onnxruntime-gpu`)

NVIDIA OCR needs `[ocr]` plus a CUDA 12 `onnxruntime-gpu` wheel (`<1.27`; 1.27+ requires CUDA 13). Uninstall **both** ORT packages first, or a leftover CPU wheel breaks `GraphOptimizationLevel`. Do not run `pip install '.[ocr]'` again afterwards (it pulls CPU `onnxruntime` back).

```bash
pip install -e '.[ocr]'
pip uninstall -y onnxruntime onnxruntime-gpu
pip install 'onnxruntime-gpu>=1.19,<1.27'
python -c "import torch; from onnxruntime import GraphOptimizationLevel, get_available_providers, get_device; print(get_device(), get_available_providers())"
python -c "import torch; from rapidocr_onnxruntime import RapidOCR; print('ocr ok')"
```

## Docker & Docker Compose

### Prebuilt GHCR image

Use this command only after the public GHCR image is available. Until then, build from the source checkout with Docker Compose.

```bash
docker run --rm -p 127.0.0.1:8765:8765 -v "$PWD/data/workspace:/data/workspace" ghcr.io/westernbear/keepframe:latest serve --workspace /data/workspace --host 0.0.0.0 --no-admin
```

### Docker Compose

```bash
cp .env.example .env
docker compose up -d
```

Compose uses `ghcr.io/westernbear/keepframe:latest` by default (`KEEPFRAME_IMAGE` / `KEEPFRAME_TAG`), exposes port `8765`, mounts `./data/workspace`, and runs analyze/render in-process (`KEEPFRAME_JOB_RUNNER=thread`). Before the image is published, use `docker compose up -d --build` from your local checkout.

Enable the admin UI profile:

```bash
docker compose --profile admin up -d
```

GPU refinement requires an NVIDIA GPU, the NVIDIA Container Toolkit, and the `gpu` image layer (Intel iGPUs are not used). The GPU overlay sets `KEEPFRAME_DEVICE=cuda` so sprite refinement does not silently fall back to CPU:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
```

## Web UI Development

The web UI is a React single-page app in `frontend/` (Vite, React 19, TypeScript, Tailwind CSS 4). The Python server serves its prebuilt bundle from `keepframe/web/static/app/`, which is committed so `keepframe serve` needs no Node toolchain.

The UI language follows the browser's `Accept-Language` header automatically (`ko` for Korean browsers, `en` otherwise), and users can switch anytime via the header language toggle.

After editing anything under `frontend/`, including `frontend/src/i18n/ko.json` and `en.json`, rebuild the committed bundle:

```bash
cd frontend
npm ci
npm run typecheck && npm test && npm run lint   # types, Vitest unit tests, oxlint
npm run build                                   # writes ../keepframe/web/static/app
```

Pages live in `frontend/src/pages/`, logic in `frontend/src/lib/` (unit-tested with Vitest), shared header/navigation/command menu (`Ctrl/⌘+K`)/dialogs in `frontend/src/components/app/`, and UI primitives in `frontend/src/components/smoothui/` and `frontend/src/components/unlumen-ui/`. `npm run dev` serves the app at `http://127.0.0.1:5173/static/app/` and proxies API requests to a running `keepframe serve`. Browser tests (`pytest -m browser`) run against the committed build.
