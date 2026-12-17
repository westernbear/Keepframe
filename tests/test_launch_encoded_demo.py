"""Negative controls keep the same board and change only the encoded product region."""
import cv2
import numpy as np
import pytest


@pytest.mark.parametrize(("change", "expected_ok"), [("none", True), ("freeze", False), ("wrong_screen", False)])
def test_product_proof_checks_the_encoded_video_not_just_board_or_browser(tmp_path, change, expected_ok):
    from keepframe.launch.verify import _encoded_product_playback

    frames = tmp_path / "rendered"
    frames.mkdir()
    watermarks = np.full((90, 160, 3), (22, 30, 42), np.uint8)
    before = watermarks.copy()
    before[11:76, 17:140] = (240, 239, 229)
    before[56:69, 31:78] = (65, 142, 202)
    after = before.copy()
    after[56:69, 31:78] = (160, 198, 45)
    after[52:70, 96:129] = (173, 208, 104)
    proof = [{"shot_id": "s1", "samples": [
        {"frame": i, "box": [17, 11, 140, 76]} for i in (1, 3, 5)
    ]}]

    path = tmp_path / "export.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 90))
    for i in range(6):
        ref = before if i < 3 else after
        cv2.imwrite(str(frames / f"f_{i:05d}.png"), ref)
        if change == "freeze":
            actual = before
        elif change == "wrong_screen":
            actual = ref.copy()
            actual[11:76, 17:140] = np.flip(actual[11:76, 17:140], axis=0)
        else:
            actual = ref
        out.write(actual)
    out.release()

    actual = _encoded_product_playback(path, frames, proof)
    assert actual[0]["shot_id"] == "s1"
    assert actual[0]["ok"] is expected_ok, actual


@pytest.mark.parametrize("broken", [False, True])
def test_encoded_result_has_readable_continuous_surface_across_close(tmp_path, broken):
    from keepframe.launch.verify import _encoded_product_playback
    frames = tmp_path / "rendered"
    frames.mkdir()
    path = tmp_path / "result.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160,90))
    roi = [25,19,145,69]
    for i in range(34):
        frame = np.full((90,160,3), 32, np.uint8)
        frame[19:69,25:145] = (235,216,196)
        color = (80,50,170) if i < 7 else (40,130,60)
        cv2.rectangle(frame,(40,27),(75,49),color,2)
        cv2.line(frame,(80,49),(110,29),color,3)
        cv2.imwrite(str(frames / f"f_{i:05d}.png"),frame)
        encoded = frame.copy()
        if broken and i == 24:
            encoded[19:69,25:145] = 38
        out.write(encoded)
    out.release()
    probe = {"shot_id":"s", "samples":[{"frame":i,"box":roi} for i in (3,8)],
             "detail":{"required_read_s": .95, "ready_s":1.4,
                       "held_s":1.7,"same_surface":True,
                       "samples":[{"frame":i,"box":roi} for i in (17,24,31)]}}
    result=_encoded_product_playback(path,frames,[probe])[0]
    assert result["outcome_detail"]["ok"] is (not broken)
    assert result["ok"] is (not broken)
    # Repeating one decoded frame is not evidence of a held product result.
    probe["detail"]["samples"] = [probe["detail"]["samples"][0]] * 4
    repeated = _encoded_product_playback(path,frames,[probe])[0]
    assert not repeated["outcome_detail"]["ok"]
