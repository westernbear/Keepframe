"""Unit & integration tests for general reference assimilation (`assimilate.py`), upgraded
`blueprint.py` signal extraction, `brief.py` brand parsing, and `aes_agent.py` closed-loop critique."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from keepframe.launch.aes_agent import _extract_files_from_reply, aes_language_card, critique_render, run_aes_agent
from keepframe.launch.assimilate import StyleMemory, assimilate_reference
from keepframe.launch.blueprint import extract_blueprint
from keepframe.launch.brief import parse_brief
from keepframe.session.tools import SessionContext, run_tool


def _write_synthetic_ref(path: Path, fps: int = 12, w: int = 320, h: int = 180) -> Path:
    """3-shot synthetic video: dark w/ violet accent -> wipe -> accent orange flood -> flash -> light w/ dark ink."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw = cv2.VideoWriter(str(path), fourcc, fps, (w, h))
    try:
        # Shot 0 (0..23): solid dark bg (#05060a), bright white text block + vivid violet accent pill
        for i in range(24):
            fr = np.full((h, w, 3), (10, 6, 5), dtype=np.uint8)  # BGR
            cv2.rectangle(fr, (60, 60), (260, 120), (240, 60, 140), -1)  # vivid violet/magenta accent
            cv2.putText(fr, "HELLO", (85, 102), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (250, 250, 252), 2)
            vw.write(fr)
        # Spatial left-to-right wipe transition into Shot 1 (24..28)
        shot1_base = np.full((h, w, 3), (0, 95, 252), dtype=np.uint8)  # vivid orange flood (#fc5f00)
        cv2.rectangle(shot1_base, (90, 50), (230, 130), (245, 245, 248), -1)
        for step in range(5):
            cut_x = int((step + 1) * w / 6)
            fr = np.full((h, w, 3), (10, 6, 5), dtype=np.uint8)
            fr[:, :cut_x] = shot1_base[:, :cut_x]
            vw.write(fr)
        # Shot 1 (29..47): vivid orange accent polarity flood
        for _ in range(19):
            vw.write(shot1_base)
        # 1-frame white flash (48)
        vw.write(np.full((h, w, 3), (255, 255, 255), dtype=np.uint8))
        # Shot 2 (49..71): crisp light bg with dark ink
        for _ in range(23):
            fr = np.full((h, w, 3), (248, 248, 250), dtype=np.uint8)
            cv2.rectangle(fr, (80, 65), (240, 115), (20, 20, 24), -1)
            vw.write(fr)
    finally:
        vw.release()
    return path


def test_blueprint_perceptual_palette_polarity_and_signals(tmp_path):
    vid = _write_synthetic_ref(tmp_path / "synth.mp4")
    bp = extract_blueprint(vid, out_dir=tmp_path / "bp", use_vlm=False, ocr_ref=False)
    assert bp["schema"] == "keepframe.blueprint/1"
    assert bp["n_shots"] >= 3
    shots = bp["shots"]

    # First shot: dark bg, crisp white fg, vivid purple/magenta accent, solid bg_texture, active_boxes populated
    s0 = shots[0]
    assert s0["polarity"] == "dark"
    assert s0["palette"]["bg_texture"] == "solid"
    assert s0["palette"]["accent"] is not None
    # Accent should be saturated (not muddy gray)
    hx = s0["palette"]["accent"].lstrip("#")
    r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    assert max(r, g, b) - min(r, g, b) >= 60, f"expected vivid accent, got {s0['palette']['accent']}"
    assert len(s0["composition"]["active_boxes"]) >= 1
    assert len(s0["motion"]["velocity_curve"]) == 8

    # Must detect accent polarity on the orange flood shot and light polarity on the final shot
    pols = [s["polarity"] for s in shots]
    assert "accent" in pols
    assert "light" in pols
    # Transition mix must recognize non-fade transitions (wipe or flash)
    tr_types = {s["transition_in"]["type"] for s in shots[1:]}
    assert tr_types & {"wipe", "flash", "cut", "slide", "whip"}


def test_brief_parses_brand_colon_separator():
    b = parse_brief("Keepframe: AI motion graphics studio that turns references into aes code.")
    assert b["name"] == "Keepframe"
    assert b["headline"].startswith("AI motion graphics studio")


def test_assimilate_reference_and_style_memory_roundtrip(tmp_path):
    vid = _write_synthetic_ref(tmp_path / "ref.mp4")
    ws = tmp_path / "ws"
    dossier = assimilate_reference(vid, tmp_path / "out", workspace=ws, use_vlm=False)
    assert dossier["schema"] == "keepframe.dossier/1"
    assert Path(dossier["study_sheet"]).is_file()
    assert (tmp_path / "out" / "dossier.json").is_file()
    assert dossier["grammar"]["_source"] == "measured"

    mem = StyleMemory(ws / "style_memory")
    listed = mem.list()
    assert len(listed) == 1
    assert listed[0]["ref_hash"] == dossier["ref_hash"]
    loaded = mem.load(dossier["ref_hash"])
    assert loaded is not None
    assert loaded["blueprint"]["n_shots"] == dossier["blueprint"]["n_shots"]


def test_aes_agent_code_extraction_and_language_card():
    card = aes_language_card()
    assert "ae.comp(" in card and "ae.layer." in card and "ae.transition(" in card
    reply = (
        "Here are the modules:\n"
        "```python path=theme.py\nBG = '#000000'\n```\n"
        "```python path=main.py\nimport aesthetic as ae\nscene = ae.comp('x')\n```\n"
    )
    files = _extract_files_from_reply(reply)
    assert set(files.keys()) == {"theme.py", "main.py"}


def test_session_agent_assimilate_tool_and_closed_loop_stub(tmp_path):
    vid = _write_synthetic_ref(tmp_path / "source.mp4")
    ctx = SessionContext(root=tmp_path, scene_id="s1", workspace=tmp_path / "ws")
    res = run_tool("assimilate_reference", ctx, {"use_vlm": False})
    assert res["ok"] is True
    assert res["payload"]["ref_hash"]
    assert Path(res["payload"]["dossier_path"]).is_file()

    # Verify closed-loop handles missing main.py gracefully
    dossier = json.loads(Path(res["payload"]["dossier_path"]).read_text(encoding="utf-8"))
    out = run_aes_agent(
        dossier,
        {"name": "Demo", "headline": "Test"},
        "Demo: Test",
        tmp_path / "agent_out",
        max_repairs=0,
        render_final=False,
        llm_fn=lambda _msgs: "no code here",
    )
    assert out["ok"] is False
    assert out["error"] == "aes_agent_no_valid_take"


def test_style_memory_cache_hit_recall_and_outcome(tmp_path):
    vid = _write_synthetic_ref(tmp_path / "ref.mp4")
    ws = tmp_path / "ws"
    d1 = assimilate_reference(vid, tmp_path / "out1", workspace=ws, use_vlm=False)
    assert d1.get("_cache") is None

    # Second call with same video & workspace reuses StyleMemory cache
    d2 = assimilate_reference(vid, tmp_path / "out2", workspace=ws, use_vlm=False)
    assert d2.get("_cache") == "style_memory"
    assert d2["ref_hash"] == d1["ref_hash"]
    assert Path(d2["study_sheet"]).is_file()

    # Record outcome & recall from StyleMemory
    mem = StyleMemory(ws / "style_memory")
    ok = mem.record_outcome(d1["ref_hash"], score=0.91, subscores={"layout": 1.0}, lessons=["Keep high contrast on dark frames."])
    assert ok is True
    recalled = mem.recall(theme_mode=d1["blueprint"]["theme_mode"], limit=3)
    assert len(recalled) == 1
    assert recalled[0]["best_score"] == 0.91
    assert "Keep high contrast on dark frames." in recalled[0]["lessons"]


def test_story_theme_does_not_force_mesh_on_neutral_dark():
    from keepframe.launch.story import theme as make_theme

    t_solid = make_theme(
        {"name": "Demo", "colors": {"primary": "#7c3aed"}},
        {"dark": True, "sat_mean": 0.05, "motion_mean": 0.01},
        read={},
    )
    assert t_solid["background"] == "solid"

    t_bp = make_theme(
        {"name": "Demo", "colors": {"primary": "#7c3aed"}},
        {"dark": True, "sat_mean": 0.25, "motion_grammar": {"bg_style": "grid"}},
        read={},
    )
    assert t_bp["background"] == "grid"


def test_session_agent_write_compile_critique_render_aes_and_audio_loop(tmp_path):
    import wave

    from keepframe.session.agent import SYSTEM

    assert "write_aes" in SYSTEM and "render_aes" in SYSTEM and "assimilate_reference" in SYSTEM

    # Generate a tiny 0.5s WAV audio file for audio-bound aes_agent & SessionAgent verification
    wav_path = tmp_path / "bgm.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(22050)
        wf.writeframes(b"\x00\x00" * 11025)

    vid = _write_synthetic_ref(tmp_path / "source.mp4")
    ws = tmp_path / "ws"
    ctx = SessionContext(root=tmp_path, scene_id="s1", workspace=ws)

    # 1. Assimilate & verify language guide + StyleMemory recall
    r_ass = run_tool("assimilate_reference", ctx, {"use_vlm": False})
    assert r_ass["ok"] is True
    r_guide = run_tool("aes_language_guide", ctx, {})
    assert r_guide["ok"] is True
    assert "ae.comp(" in r_guide["payload"]["language_card"]
    assert len(r_guide["payload"]["style_memories"]) == 1

    # 2. Path traversal must be rejected by write_aes
    bad = run_tool("write_aes", ctx, {"filename": "../escape.py", "source": "x = 1\n"})
    assert bad["ok"] is False

    # 3. Write a valid modular ae.comp program (theme.py + main.py) with scene-local audio
    (tmp_path / "aes").mkdir(parents=True, exist_ok=True)
    (tmp_path / "aes" / "bgm.wav").write_bytes(wav_path.read_bytes())
    r_w1 = run_tool("write_aes", ctx, {"filename": "theme.py", "source": "BG = '#0b0c10'\nFG = '#f5f6f7'\n"})
    assert r_w1["ok"] is True
    main_src = (
        "import aesthetic as ae\n"
        "import theme\n"
        "from aesthetic.comp import bg_color, tracks, key, track\n"
        "from aesthetic.layer import text, font\n"
        "from aesthetic.audio import track as audio_track\n"
        "s0 = ae.shot('s0', frames=15, background=bg_color(theme.BG), elements=[\n"
        "    text('title', 'Keepframe', 400, 80, font_spec=font('Inter', size_px=56, weight=700, source='bundled'),\n"
        "         color=theme.FG, tracks=tracks(x=track([key(0, 120.0)]), y=track([key(0, 140.0)])))\n"
        "])\n"
        "scene = ae.comp('demo', size=(640, 360), fps=30.0, shots=[s0], audio=[audio_track('bgm', 'bgm.wav', start=0.0, volume=0.8)])\n"
    )
    r_w2 = run_tool("write_aes", ctx, {"filename": "main.py", "source": main_src})
    assert r_w2["ok"] is True

    # 4. Compile, critique, and render PNG via SessionAgent tools (requires aes >= v3 with ae.comp support)
    import pytest

    r_comp = run_tool("compile_aes", ctx, {"program_path": "aes/main.py"})
    if not r_comp["ok"] and ("has no" in r_comp["message"] or "not found" in r_comp["message"] or "DSL" in r_comp["message"]):
        pytest.skip(f"installed aes binary does not yet support ae.comp / keepframe.scene/3: {r_comp['message']}")
    assert r_comp["ok"] is True
    assert r_comp["payload"]["schema"] == "keepframe.scene/3"

    r_crit = run_tool("critique_aes", ctx, {"program_path": "aes/main.py"})
    assert r_crit["ok"] is True
    assert r_crit["payload"]["score"] > 0.5

    r_ren = run_tool("render_aes", ctx, {"program_path": "aes/main.py", "frame": 5, "output_name": "preview.png", "samples": 1})
    assert r_ren["ok"] is True
    assert Path(r_ren["payload"]["abs_path"]).is_file()

    # 5. Closed-loop run_aes_agent stages external BGM into assets/bgm.wav, catches missing audio on attempt 0,
    #    repairs on attempt 1, renders MP4 with audio, and records outcome into StyleMemory
    dossier = json.loads(Path(r_ass["payload"]["dossier_path"]).read_text(encoding="utf-8"))
    staged_audio_src = main_src.replace("'bgm.wav'", "'assets/bgm.wav'")
    no_audio_src = main_src.replace(", audio=[audio_track('bgm', 'bgm.wav', start=0.0, volume=0.8)]", "")
    calls = {"n": 0}

    def fake_llm(msgs):
        calls["n"] += 1
        if calls["n"] == 1:
            assert "assets/bgm.wav" in msgs[-1]["content"]
            return f"```python path=theme.py\nBG = '#0b0c10'\nFG = '#f5f6f7'\n```\n```python path=main.py\n{no_audio_src}\n```"
        assert "Audio track missing" in msgs[-1]["content"]
        return f"```python path=theme.py\nBG = '#0b0c10'\nFG = '#f5f6f7'\n```\n```python path=main.py\n{staged_audio_src}\n```"

    res_agent = run_aes_agent(
        dossier,
        {"name": "Keepframe", "headline": "Native aes engine"},
        "Keepframe: Native aes engine",
        tmp_path / "agent_audio_out",
        size=(640, 360),
        fps=30,
        max_repairs=1,
        workspace=ws,
        render_final=True,
        samples=1,
        music_path=wav_path,
        beat_info={"bpm": 120.0, "drop_s": 0.25},
        llm_fn=fake_llm,
    )
    assert res_agent["ok"] is True
    assert calls["n"] == 2
    assert res_agent["critique"]["subscores"]["audio"] == 1.0
    assert Path(res_agent["mp4"]).is_file()
    mem_after = StyleMemory(ws / "style_memory").load(dossier["ref_hash"])
    assert mem_after is not None and mem_after.get("best_score") == res_agent["best_score"]


def test_blueprint_rhythm_and_depth_profile_and_flatness_critique(tmp_path):
    import pytest

    from keepframe.launch.aes_agent import critique_render

    vid = _write_synthetic_ref(tmp_path / "ref.mp4")
    bp = extract_blueprint(vid, use_vlm=False)
    assert "rhythm" in bp and "depth_profile" in bp
    assert bp["rhythm"]["cuts_per_10s"] >= 0.0
    assert bp["rhythm"]["tempo_class"] in ("rapid_montage", "dynamic_contrast", "measured", "calm")
    assert bp["depth_profile"]["tier"] in ("flat_2d", "layered_2_5d", "dimensional_3d")

    # Flat, static, monotone equal-length 4-shot 2D composition (must be flagged by critique_render!)
    flat_py = tmp_path / "flat.py"
    flat_py.write_text(
        "import aesthetic as ae\n"
        "from aesthetic.comp import bg_color, key, track, tracks\n"
        "from aesthetic.layer import text, font\n"
        "f = font('Inter', size_px=52, weight=700, source='bundled')\n"
        "shots = [\n"
        "  ae.shot(f's{i}', frames=36, background=bg_color('#0b0c10'), elements=[\n"
        "    text(f't{i}', 'Static Slide', 400, 80, font_spec=f, color='#f5f6f7', visible=(0, 35),\n"
        "         tracks=tracks(x=track([key(0, 320.0)]), y=track([key(0, 180.0)])))\n"
        "  ]) for i in range(4)\n"
        "]\n"
        "scene = ae.comp('flat_test', size=(640, 360), fps=30.0, shots=shots)\n",
        encoding="utf-8",
    )
    # Use explicit list (no f-strings in aes-dsl!)
    flat_py.write_text(
        "import aesthetic as ae\n"
        "from aesthetic.comp import bg_color, key, track, tracks\n"
        "from aesthetic.layer import text, font\n"
        "f = font('Inter', size_px=52, weight=700, source='bundled')\n"
        "def mk(sid):\n"
        "  return ae.shot(sid, frames=36, background=bg_color('#0b0c10'), elements=[\n"
        "    text(sid + '_t', 'Static Slide', 340, 72, font_spec=f, color='#f5f6f7', visible=(0, 35),\n"
        "         tracks=tracks(x=track([key(0, 320.0)]), y=track([key(0, 180.0)])))\n"
        "  ])\n"
        "scene = ae.comp('flat_test', size=(640, 360), fps=30.0, shots=[mk('s0'), mk('s1'), mk('s2'), mk('s3')])\n",
        encoding="utf-8",
    )

    c_flat = critique_render(flat_py, None, tmp_path / "crit_flat")
    if not c_flat.get("ok"):
        pytest.skip(f"installed aes binary does not yet support ae.comp / keepframe.scene/3: {c_flat.get('findings')}")
    assert c_flat["subscores"]["motion_dynamics"] < 0.70
    assert c_flat["subscores"]["cadence"] < 0.80
    assert c_flat["subscores"]["depth_craft"] < 0.80
    joined = "\n".join(c_flat["findings"])
    assert "flat/static" in joined
    assert "Monotone tempo" in joined
    assert "flat 2D" in joined

    # Dynamic varied-tempo 2.5D composition must beat flat composition clearly
    dyn_py = tmp_path / "dyn.py"
    dyn_py.write_text(
        "import aesthetic as ae\n"
        "from aesthetic.comp import bg_color, camera, key, track, tracks\n"
        "from aesthetic.layer import shape, text, font\n"
        "f = font('Inter', size_px=52, weight=700, source='bundled')\n"
        "def mk(sid, n, bg, tx, col, tr):\n"
        "  return ae.shot(sid, frames=n, background=bg_color(bg),\n"
        "    camera=camera(zoom=track([key(0, 0.86), key(n-1, 1.16)]), roll=track([key(0, -4.0), key(n-1, 4.0)])),\n"
        "    elements=[\n"
        "      shape(sid + '_c', 360, 140, fill=col, corner_radius=20, shadow=[ae.fx.shadow(dy=16, blur=32)], visible=(0, n-1),\n"
        "            tracks=tracks(x=track([key(0, 240.0), key(n-1, 400.0)]), y=track([key(0, 180.0)]),\n"
        "                          rx=track([key(0, 22.0), key(n-1, -8.0)]), ry=track([key(0, -20.0), key(n-1, 16.0)])),\n"
        "            vfx=[ae.fx.sheen(progress=track([key(0, -0.2), key(n-1, 1.2)]))]),\n"
        "      text(sid + '_t', tx, 280, 64, font_spec=f, color='#ffffff', visible=(0, n-1),\n"
        "           tracks=tracks(x=track([key(0, 240.0), key(n-1, 400.0)]), y=track([key(0, 180.0)])))\n"
        "    ], transition_in=tr)\n"
        "scene = ae.comp('dyn_test', size=(640, 360), fps=30.0, shots=[\n"
        "  mk('s0', 16, '#07080d', 'Punch', '#6366f1', None),\n"
        "  mk('s1', 46, '#f4f6fb', 'Sweep', '#0ea5e9', ae.transition('flash', duration=4)),\n"
        "  mk('s2', 18, '#7c3aed', 'Drop', '#11131e', ae.transition('whip_pan', duration=4)),\n"
        "  mk('s3', 56, '#07080d', 'Payoff', '#ec4899', ae.transition('zoom_through', duration=6)),\n"
        "])\n",
        encoding="utf-8",
    )
    c_dyn = critique_render(dyn_py, None, tmp_path / "crit_dyn")
    assert c_dyn["ok"] is True
    assert c_dyn["subscores"]["cadence"] > c_flat["subscores"]["cadence"]
    assert c_dyn["subscores"]["depth_craft"] > c_flat["subscores"]["depth_craft"]
    assert c_dyn["subscores"]["motion_dynamics"] > c_flat["subscores"]["motion_dynamics"]
    assert c_dyn["score"] > c_flat["score"] + 0.15


def test_critique_flags_unused_visual_assets_and_sparse_craft(tmp_path: Path):
    """Critique must detect unused staged visual assets and reward multi-layer sprite/SVG craft."""
    import cv2
    import numpy as np
    import pytest

    from keepframe.launch.aes_agent import critique_render

    prog_dir = tmp_path / "sparse_prog"
    (prog_dir / "assets").mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(prog_dir / "assets" / "hero.png"), np.full((64, 64, 3), 180, dtype=np.uint8))
    sparse_py = prog_dir / "main.py"
    sparse_py.write_text(
        "import aesthetic as ae\n"
        "from aesthetic.comp import bg_color, key, track, tracks\n"
        "from aesthetic.layer import text, font\n"
        "f = font('Inter', size_px=42, weight=700, source='bundled')\n"
        "def mk(sid):\n"
        "  return ae.shot(sid, frames=20, background=bg_color('#0b0c10'), elements=[\n"
        "    text(sid + '_t', 'Plain', 220, 60, font_spec=f, color='#ffffff', visible=(0, 19),\n"
        "         tracks=tracks(x=track([key(0, 320.0)]), y=track([key(0, 180.0)])))\n"
        "  ])\n"
        "scene = ae.comp('sparse', size=(640, 360), fps=30.0, shots=[mk('s0'), mk('s1'), mk('s2')])\n",
        encoding="utf-8",
    )
    c_sparse = critique_render(sparse_py, None, tmp_path / "crit_sparse")
    if not c_sparse.get("ok"):
        pytest.skip(f"installed aes binary does not yet support ae.comp: {c_sparse.get('findings')}")
    assert "asset_richness" in c_sparse["subscores"]
    assert any("Unused staged visual assets" in f for f in c_sparse["findings"])

    rich_py = prog_dir / "rich.py"
    rich_py.write_text(
        "import aesthetic as ae\n"
        "from aesthetic.comp import bg_color, key, track, tracks\n"
        "from aesthetic.layer import sprite, svg, svg_path, shader, particles, text, font\n"
        "f = font('Inter', size_px=42, weight=700, source='bundled')\n"
        "def mk(sid):\n"
        "  return ae.shot(sid, frames=20, background=bg_color('#0b0c10'), elements=[\n"
        "    shader(sid + '_sh', 'dot_grid', 640, 360, colors=('#00000000', '#38bdf844'), visible=(0, 19),\n"
        "           tracks=tracks(x=track([key(0, 320.0)]), y=track([key(0, 180.0)]))),\n"
        "    particles(sid + '_pt', width=640.0, height=360.0, shape_kind='sparkle', count=20, visible=(0, 19),\n"
        "              tracks=tracks(x=track([key(0, 320.0)]), y=track([key(0, 180.0)]))),\n"
        "    sprite(sid + '_sp', 'assets/hero.png', 160, 160, visible=(0, 19),\n"
        "           tracks=tracks(x=track([key(0, 200.0)]), y=track([key(0, 180.0)]))),\n"
        "    svg(sid + '_sv', (0, 0, 100, 100), [svg_path('M 10 50 L 90 50', stroke='#38bdf8', stroke_width=6.0)], 80, 80, visible=(0, 19),\n"
        "        tracks=tracks(x=track([key(0, 440.0)]), y=track([key(0, 120.0)]))),\n"
        "    text(sid + '_t', 'Rich', 220, 60, font_spec=f, color='#ffffff', visible=(0, 19),\n"
        "         tracks=tracks(x=track([key(0, 440.0)]), y=track([key(0, 210.0)])))\n"
        "  ])\n"
        "scene = ae.comp('rich', size=(640, 360), fps=30.0, shots=[mk('s0'), mk('s1'), mk('s2')])\n",
        encoding="utf-8",
    )
    c_rich = critique_render(rich_py, None, tmp_path / "crit_rich")
    assert c_rich["ok"] is True
    assert c_rich["subscores"]["asset_richness"] > c_sparse["subscores"]["asset_richness"] + 0.40
    assert not any("Unused staged visual assets" in f for f in c_rich["findings"])
