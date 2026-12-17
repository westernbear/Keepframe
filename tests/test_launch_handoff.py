from copy import deepcopy

import pytest

from keepframe.launch.ingest import ingest
from keepframe.web.launch_api import _pin_demo_inputs
from tests.test_launch_demo_evidence import demo  # noqa: F401 - pytest fixture


@pytest.mark.parametrize(("prompt", "brand", "headline"), [
    ("Title: A clearer release review\nShow the existing workflow.", None, "A clearer release review"),
    ("제목: 먼저 승인할 것부터\n실제 작업 화면을 보여줘.", None, "먼저 승인할 것부터"),
    ("Title: Put the queue to work\nProduct: Workline\nShow the first route.", "Workline", "Put the queue to work"),
])
def test_a_named_title_is_not_a_product_identity(tmp_path, prompt, brand, headline):
    product = ingest(None, prompt, tmp_path)
    assert product["name"] == brand
    assert product["headline"] == headline


def test_a_close_can_carry_exact_recorded_frame_and_separate_approved_copy(demo):
    from keepframe.launch.witness import direct_recorded_edit

    _, board, shot = demo
    shot["params"]["clip"]["frame_times_s"] = [0., .35, .75]
    shot["params"]["demo"].update(
        focus={"at_s": .35, "rect": [.66, .50, .24, .18]},
        action="Review request", outcome="Approved", outcome_at_s=.75,
        takeaway="One clear place to review",
    )
    logo = board["shots"][-1]["params"]
    logo["compact"] = True
    direct_recorded_edit(board)
    assert logo["payoff"]["text"] == "Approved"
    assert logo["payoff"]["editor_takeaway"] == "One clear place to review"
    assert logo["handoff"]["frame"] == shot["params"]["clip"]["frames"][-1]
    assert logo["handoff"]["source"] == "recorded_frame"
    assert logo["handoff"]["from_shot"] == shot["id"]


def test_editor_takeaway_needs_a_user_supplied_outcome(demo):
    _, baseline, shot = demo
    edited = deepcopy(baseline)
    clip = next(s for s in edited["shots"] if s["id"] == shot["id"])
    clip["params"]["demo"]["takeaway"] = "Guaranteed faster shipping"
    with pytest.raises(ValueError, match="outcome"):
        _pin_demo_inputs(edited, baseline)


@pytest.mark.browser
def test_handoff_preserves_real_frame_and_reading_hierarchy(demo, tmp_path):
    from playwright.sync_api import sync_playwright

    from keepframe.launch.compose import compose
    from keepframe.launch.render import _open
    from keepframe.launch.witness import direct_recorded_edit

    _, board, shot = demo
    shot["params"]["clip"]["frame_times_s"] = [0., .35, .75]
    shot["params"]["demo"].update(
        focus={"at_s": .35, "rect": [.66, .50, .24, .18]},
        action="Review", outcome="Approved", outcome_at_s=.75,
        takeaway="A clear approval trail",
    )
    close = board["shots"][-1]
    close["params"]["compact"] = True
    direct_recorded_edit(board)
    html = compose(board, tmp_path / "close.html")
    with sync_playwright() as p:
        browser, page = _open(p, html, board["size"], gpu=False)
        page.evaluate("f => window.__seek(f)", (close["start"] + .08) * board["fps"])
        ghost = page.locator(f"#{close['id']} img[data-witness-handoff]")
        assert ghost.count() == 1 and ghost.get_attribute("src") == shot["params"]["clip"]["frames"][-1]
        assert float(ghost.evaluate("node=>+getComputedStyle(node.parentElement).opacity")) > .35
        inspection = page.evaluate("""([time,fps,id]) => {
            const root=document.getElementById(id), image=root.querySelector('img[data-witness-handoff]').parentElement;
            const words=root.querySelector('[data-witness-takeaway]').parentElement;
            const brand=root.querySelector('.kf-witness-brand');
            const trace=root.querySelector('.kf-handoff-trace');
            let overlaps=0, gap=0, longest=0;
            for(let i=0; i<=32; i++){
                window.__seek((time + i*.02)*fps);
                const old=+getComputedStyle(image).opacity, next=+getComputedStyle(words).opacity;
                if (old > .20 && next > .40) overlaps++;
                const line=trace ? +getComputedStyle(trace).opacity : 0;
                gap = old < .42 && next < .42 && line < .55 ? gap+1 : 0;
                longest=Math.max(longest,gap);
            }
            return [overlaps,parseFloat(getComputedStyle(brand).fontSize),longest];
        }""",[close["start"],board["fps"],close["id"]])
        assert inspection[0] == 0, inspection
        assert inspection[1] >= 12, inspection
        assert inspection[2] <= 2, inspection
        page.evaluate("f => window.__seek(f)", (close["start"] + .55) * board["fps"])
        main = page.locator(f"#{close['id']} [data-witness-takeaway]")
        assert main.text_content() == "A clear approval trail"
        assert float(main.evaluate("node=>parseFloat(getComputedStyle(node).fontSize)")) > 24
        assert float(ghost.evaluate("node=>+getComputedStyle(node.parentElement).opacity")) < .1
        browser.close()
