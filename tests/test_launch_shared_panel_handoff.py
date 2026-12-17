"""Evidence from the same stable native UI can move between adjacent ordered cuts."""
import numpy as np

from keepframe.launch.witness import link_stable_panel_handoffs


def pair(monkeypatch):
    source = np.full((120,160,3), 45, dtype=np.uint8)
    frames = [source.copy() for _ in range(10)]
    monkeypatch.setattr("keepframe.launch.witness._read_frame",lambda path: frames[int(path)])
    clip = {"frames": [str(n) for n in range(10)], "frame_times_s":[.4*n for n in range(10)], "w":160, "h":120}
    outgoing = {"id":"first", "sequence":{"group":"base","index":1,"count":2}, "dur":2.25,
                "params":{"clip":clip,"direction":{"play_in_s":0., "play_out_s":1.6, "result_sample_s":.8,
                  "paired_panels":[{"role":"control","viewport":[.1,.12,.8,.26]},
                    {"role":"result","viewport":[.1,.48,.8,.21],"crop":[.44,.2,.52,.48],
                     "protected_rect":[.5,.25,.42,.38]}]}}}
    incoming = {"id":"next", "in":"cut", "sequence":{"group":"base","index":2,"count":2}, "dur":1.8,
                "params":{"clip":clip,"direction":{"play_in_s":2., "play_out_s":3.6,
                  "present_frame":{"viewport":[.1,.21,.8,.34],"crop":[.41,.17,.56,.75],
                                   "protected_rect":[.45,.22,.5,.58]}}}}
    return [outgoing,incoming], frames


def test_moves_the_same_stable_result_to_the_next_shot_geometry(monkeypatch):
    shots, _ = pair(monkeypatch)
    link_stable_panel_handoffs(shots,24)
    a,b = (s["params"]["direction"] for s in shots)
    move=a["panel_handoff"]
    assert move["target"]["viewport"]==b["present_frame"]["viewport"]
    assert move["target"]["crop"]==b["present_frame"]["crop"]
    assert move["from_s"]>=1.6
    assert move["motion_s"] > move["from_s"]
    assert move["until_s"] <= shots[0]["dur"]-1/24+1e-5
    assert b["panel_handoff_entry"]=="first"


def test_does_not_imitate_continuity_when_result_changes_between_source_clips(monkeypatch):
    shots, frames = pair(monkeypatch)
    frames[5][32:65, 84:129] = 255
    link_stable_panel_handoffs(shots,24)
    assert "panel_handoff" not in shots[0]["params"]["direction"]
    assert "panel_handoff_entry" not in shots[1]["params"]["direction"]


def test_preserves_original_cut_when_next_step_needs_a_different_region(monkeypatch):
    shots, _ = pair(monkeypatch)
    shots[1]["params"]["direction"]["present_frame"]["protected_rect"]=[.1,.15,.22,.65]
    link_stable_panel_handoffs(shots,24)
    assert "panel_handoff" not in shots[0]["params"]["direction"]


def test_rendered_handoff_rejects_visibly_changed_seam_even_with_matching_geometry(tmp_path):
    import cv2

    from keepframe.launch.verify import _encoded_panel_handoff

    frames = tmp_path / "frames"
    frames.mkdir()
    size = (160, 120)
    movie = tmp_path / "native_jump.mp4"
    writer = cv2.VideoWriter(str(movie), cv2.VideoWriter_fourcc(*"mp4v"), 24, size)
    for n in range(8):
        image = np.full((120, 160, 3), 25, dtype=np.uint8)
        image[16:84, 24:124] = 215 if n >= 5 else 64
        cv2.imwrite(str(frames / f"f_{n:05d}.png"), image)
        writer.write(image)
    writer.release()

    video = cv2.VideoCapture(str(movie))
    try:
        check = _encoded_panel_handoff(video, frames, {
            "boundary": 5, "same_view": True,
            "samples": [{"frame": n, "box": [24, 16, 124, 84]} for n in (2, 3, 4, 5)],
        })
    finally:
        video.release()
    assert check["same_view"]
    assert check["encoded_samples"] == 4
    assert check["pixel_error_max"] < 8
    assert check["boundary_average_difference"] > 100
    assert not check["ok"]


def test_legacy_handoff_cannot_target_a_hidden_coherent_layer(monkeypatch):
    shots,_=pair(monkeypatch)
    shots[1]["params"]["direction"]["coherent_proof"]={"views":[{"role":"coherent-control"}]}
    link_stable_panel_handoffs(shots,24)
    assert "panel_handoff" not in shots[0]["params"]["direction"]
    assert "panel_handoff_entry" not in shots[1]["params"]["direction"]
