"""One chat call for the launch pipeline: the workspace's configured LLM first, then the Hugging Face router when
`HF_TOKEN` is set (the user's own token and credits). Fail soft: returns (text, messages)."""
from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path

HF_URL = "https://router.huggingface.co/v1/chat/completions"
HF_TEXT = os.environ.get("KEEPFRAME_HF_TEXT_MODEL", "Qwen/Qwen3-235B-A22B-Instruct-2507")
HF_VISION = os.environ.get("KEEPFRAME_HF_VISION_MODEL", "Qwen/Qwen3-VL-235B-A22B-Instruct")


def _workspace_client(workspace: Path | None, vision: bool):
    from ..session.llm import NullClient, make_llm, vision_llm
    from ..session.provider import load_llm_settings
    if vision:
        return vision_llm(workspace)
    saved = load_llm_settings(workspace)
    c = make_llm(saved, workspace) if saved is not None else make_llm()
    return None if isinstance(c, NullClient) else c


def _hf(messages: list[dict], vision: bool, max_tokens: int, timeout: float) -> str:
    body = {"model": HF_VISION if vision else HF_TEXT, "messages": messages, "max_tokens": max_tokens,
            "temperature": 0.4}
    req = urllib.request.Request(HF_URL, json.dumps(body).encode(), {
        "Authorization": "Bearer " + os.environ["HF_TOKEN"], "Content-Type": "application/json"})
    r = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    return r["choices"][0]["message"]["content"] or ""


def chat(messages: list[dict], *, workspace: Path | None = None, vision: bool = False, max_tokens: int = 2000,
         timeout: float = 120) -> tuple[str, list[dict]]:
    msgs: list[dict] = []
    try:
        c = _workspace_client(workspace, vision)
    except Exception as e:  # noqa: BLE001
        c = None
        msgs.append({"code": "llm_config", "text": repr(e)[:200]})
    if c is not None:
        for wait in (0, 4):   # free tiers return 429/504 often; one short retry, then the fallback
            time.sleep(wait)
            try:
                return c.complete(messages, []).content or "", msgs
            except Exception as e:  # noqa: BLE001
                err = e
        msgs.append({"code": "llm_workspace_failed", "text": repr(err)[:200]})
    if os.environ.get("HF_TOKEN"):
        for wait in (0, 8):
            time.sleep(wait)
            try:
                return _hf(messages, vision, max_tokens, timeout), msgs + [{"code": "llm_hf", "text": HF_VISION if vision else HF_TEXT}]
            except Exception as e:  # noqa: BLE001
                err = e
        msgs.append({"code": "llm_hf_failed", "text": repr(err)[:200]})
    return "", msgs + [{"code": "llm_none", "text": "no LLM answered"}]
