"""Use the same intended mix; alter only timing in the final encoded output."""
import subprocess
import wave

import numpy as np
import pytest


@pytest.mark.parametrize(("delay_ms", "passed"), [(0, True), (250, False)])
def test_expected_mix_alignment_survives_encoding_but_rejects_delay(tmp_path, delay_ms, passed):
    from keepframe.launch.verify import _encoded_audio_alignment

    rate = 8000
    rng = np.random.default_rng(11)
    signal = np.zeros(rate * 4, np.float32)
    for i, start in enumerate((0.32, 0.82, 1.67, 2.09, 2.72, 3.48)):
        n = int((0.085 + i * 0.016) * rate)
        at = round(start * rate)
        t = np.arange(n) / rate
        pulse = np.sin(2 * np.pi * (390 + i * 78) * t) * 0.25 + rng.standard_normal(n) * 0.04
        signal[at:at + n] += pulse * np.hanning(n)
    path = tmp_path / "mix.wav"
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes((signal * 32760).astype("<i2").tobytes())

    mp4 = tmp_path / "output.mp4"
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=darkblue:s=160x90:r=15:d=4",
        "-i", str(path), "-af", f"adelay={delay_ms}:all=1", "-t", "4", "-c:v", "libx264", "-c:a", "aac", str(mp4),
    ], check=True)
    check = _encoded_audio_alignment(mp4, path)
    assert check["checked"]
    assert check["ok"] is passed, check
    assert abs(check["lag_ms"] - delay_ms) < 20
