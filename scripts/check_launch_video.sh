#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

report() { printf '::orx:: %s\n' "$1"; }
report '{"plan":["setup","smoke","edit_eval"]}'
report '{"phase":"setup"}'

if [[ -n "${KEEPFRAME_CHECK_PYTHON:-}" ]]; then
    python_bin="$KEEPFRAME_CHECK_PYTHON"
else
    if ! command -v ffmpeg >/dev/null || ! command -v ffprobe >/dev/null; then
        apt-get update
        apt-get install -y --no-install-recommends ffmpeg
    fi
    uv venv --allow-existing --python 3.12 out/launch-check-env
    python_bin=out/launch-check-env/bin/python
    uv pip install --python "$python_bin" -e '.[dev,ocr]'
    "$python_bin" -m playwright install --with-deps chromium
fi

export PYTHONUNBUFFERED=1 PYTHONUTF8=1
export KEEPFRAME_FONT_CACHE="${KEEPFRAME_FONT_CACHE:-out/launch-check-fonts}"
"$python_bin" -c 'import rapidocr_onnxruntime'

report '{"phase":"smoke"}'
"$python_bin" -m pytest -q \
    tests/test_pipeline.py::test_analyze_synthetic_video_end_to_end \
    tests/test_render_fidelity.py::test_render_fidelity_is_low_for_own_video_and_detects_twenty_pixel_shift \
    'tests/test_web_render_plans.py::test_create_local_render_plan_route[native-final]'

report '{"phase":"edit_eval"}'
"$python_bin" -m keepframe.cli eval-edits \
    --out out/launch-check --synthetic 1 --font-samples 0 --renderer browser
"$python_bin" - <<'PY'
import json
from pathlib import Path

result = json.loads(Path('out/launch-check/metrics.json').read_text(encoding='utf-8'))
gates = result['gates']['synthetic']
metrics = {
    'synthetic_gates_passed': sum(gate['passed'] for gate in gates.values()),
    'synthetic_gates_total': len(gates),
}
print('::orx:: ' + json.dumps({'m': metrics}))
PY
