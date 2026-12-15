from __future__ import annotations

import json
import re
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qs

from keepframe.admin.auth import COOKIE, cookie_header
from keepframe.admin.policy import ASSET_GEN_CAP, RETRY_CAP, policy_note
from keepframe.log import describe, get
from keepframe.session.chatgpt_oauth import ChatGPTOAuth, clear_litellm_auth, preserve_chatgpt_tokens
from keepframe.session.models import catalog_public, list_models
from keepframe.session.provider import ProviderConfig
from keepframe.web.spa import render_spa_html

if TYPE_CHECKING:
    from keepframe.admin.auth import MemoryAuth
    from keepframe.admin.memory import MemoryAdmin

log = get("keepframe.admin")
STATIC = Path(__file__).resolve().parent.parent / "web" / "static"

ADMIN_PAGES = {
    "/admin": "app/index.html",
    "/admin/": "app/index.html",
    "/admin/login": "app/index.html",
    "/admin/tenants": "app/index.html",
    "/admin/queue": "app/index.html",
    "/admin/quarantine": "app/index.html",
    "/admin/audit": "app/index.html",
    "/admin/llm": "app/index.html",
}

_LOGIN_PATHS = {"/admin/api/login"}
_PUBLIC_HTML = {"/admin", "/admin/", "/admin/login"}


def _session_id(handler: BaseHTTPRequestHandler) -> str | None:
    raw = handler.headers.get("Cookie", "")
    prefix = f"{COOKIE}="
    for part in raw.split(";"):
        part = part.strip()
        if part.startswith(prefix):
            return part[len(prefix) :]
    return None


def _quarantine_item(item) -> dict:
    return {
        "id": item.id,
        "filename": item.filename,
        "tenant_id": item.tenant_id,
        "rejected_at": item.rejected_at,
        "reason": item.reason,
    }


class AdminRoutes:
    def __init__(self, admin_svc: MemoryAdmin, admin_auth: MemoryAuth, oauth_flow: ChatGPTOAuth | None = None) -> None:
        self.admin_svc = admin_svc
        self.admin_auth = admin_auth
        self.oauth_flow = oauth_flow or ChatGPTOAuth()

    def _llm_models(self, handler: BaseHTTPRequestHandler, provider: str, base_url: str, api_key: str) -> None:
        saved = self.admin_svc.get_llm_settings()
        if not provider:
            provider = saved.provider
        if not api_key and saved.provider == provider:
            api_key = saved.api_key
        if not base_url and saved.provider == provider:
            base_url = saved.base_url
        try:
            models, source = list_models(provider, base_url=base_url, api_key=api_key)
        except RuntimeError as e:
            log.warning("model list failed: %s", describe(e))
            handler.json(502, {"error": "model_list_failed", "models": [], "source": "error", "provider": provider})
            return
        handler.json(200, {"models": models, "source": source, "provider": provider})

    def _require(self, handler: BaseHTTPRequestHandler) -> str | None:
        sid = _session_id(handler)
        if not sid:
            handler.json(401, {"error": "unauthorized"})
            return None
        email = self.admin_auth.get(sid)
        if not email:
            handler.json(401, {"error": "unauthorized"})
            return None
        return email

    def handle_get(self, handler: BaseHTTPRequestHandler, u) -> bool:
        path = u.path

        if path in ADMIN_PAGES:
            p = STATIC / ADMIN_PAGES[path]
            if not p.is_file():
                handler.json(404, {"error": f"{ADMIN_PAGES[path]} missing"})
                return True
            sid = _session_id(handler)
            if path not in _PUBLIC_HTML and not (sid and self.admin_auth.get(sid)):
                handler.send_response(302)
                handler.send_header("location", "/admin/login")
                handler.send_header("content-length", "0")
                handler.end_headers()
                return True
            handler.send(
                200,
                render_spa_html(p, handler.headers.get("Accept-Language")),
                "text/html; charset=utf-8",
                cache="no-cache, must-revalidate",
                headers=(("Vary", "Accept-Language"),),
            )
            return True

        if path == "/admin/api/policy":
            if self._require(handler) is None:
                return True
            handler.json(
                200,
                {"retry_cap": RETRY_CAP, "asset_gen_cap": ASSET_GEN_CAP, "note": policy_note()},
            )
            return True

        if path == "/admin/api/tenants":
            if self._require(handler) is None:
                return True
            tenants = [asdict(t) for t in self.admin_svc.list_tenants()]
            handler.json(200, {"tenants": tenants})
            return True

        m = re.fullmatch(r"/admin/api/tenants/([^/]+)", path)
        if m:
            if self._require(handler) is None:
                return True
            tid = m.group(1)
            try:
                tenant = self.admin_svc.get_tenant(tid)
            except KeyError:
                handler.json(404, {"error": "not found"})
                return True
            members = [asdict(m) for m in self.admin_svc.list_members(tid)]
            handler.json(200, {"tenant": asdict(tenant), "members": members})
            return True

        if path == "/admin/api/jobs":
            if self._require(handler) is None:
                return True
            handler.json(200, {"jobs": self.admin_svc.list_jobs()})
            return True

        if path == "/admin/api/quarantine":
            if self._require(handler) is None:
                return True
            items = [_quarantine_item(i) for i in self.admin_svc.list_quarantine()]
            handler.json(200, {"items": items})
            return True

        if path == "/admin/api/audit":
            if self._require(handler) is None:
                return True
            events = [asdict(e) for e in self.admin_svc.list_audit()]
            handler.json(200, {"events": events})
            return True

        if path == "/admin/api/audit.csv":
            if self._require(handler) is None:
                return True
            body = self.admin_svc.audit_csv().encode("utf-8")
            handler.send(200, body, "text/csv; charset=utf-8")
            return True

        if path == "/admin/api/llm":
            if self._require(handler) is None:
                return True
            handler.json(
                200,
                {"settings": self.admin_svc.get_llm_settings().public_dump(), "catalog": catalog_public()},
            )
            return True

        if path == "/admin/api/llm/models":
            if self._require(handler) is None:
                return True
            qs = parse_qs(u.query)
            provider = (qs.get("provider") or [""])[0]
            base_url = (qs.get("base_url") or [""])[0]
            self._llm_models(handler, provider, base_url, "")
            return True

        if path == "/admin/api/llm/oauth/start":
            actor = self._require(handler)
            if actor is None:
                return True
            provider = (parse_qs(u.query).get("provider") or ["chatgpt"])[0]
            if provider != "chatgpt":
                handler.json(400, {"error": "unsupported oauth provider"})
                return True
            host = handler.headers.get("Host") or "127.0.0.1:8765"
            origin = f"http://{host}"
            try:
                url = self.oauth_flow.begin(actor, origin, self.admin_svc)
            except RuntimeError as e:  # ponytail: fixed Korean messages from begin(), no paths; code them if it ever wraps another error
                handler.json(409, {"error": str(e)})
                return True
            handler.json(200, {"url": url, "provider": "chatgpt"})
            return True

        if re.fullmatch(r"/admin/api/quarantine/[^/]+/video", path):
            if self._require(handler) is None:
                return True
            handler.json(404, {"error": "not found"})
            return True

        if path.startswith("/admin"):
            handler.json(404, {"error": "not found"})
            return True

        return False

    def handle_post(self, handler: BaseHTTPRequestHandler, u) -> bool:
        path = u.path

        if path == "/admin/api/login":
            try:
                data = json.loads(handler.read_body().decode("utf-8") or "{}")
            except json.JSONDecodeError:
                handler.json(400, {"error": "bad json"})
                return True
            sid = self.admin_auth.login(data.get("email", ""), data.get("password", ""))
            if not sid:
                handler.json(401, {"error": "invalid credentials"})
                return True
            handler.send_response(200)
            handler.send_header("content-type", "application/json; charset=utf-8")
            body = json.dumps({"ok": True}, ensure_ascii=False).encode("utf-8")
            handler.send_header("content-length", str(len(body)))
            handler.send_header("Set-Cookie", cookie_header(sid))
            handler.end_headers()
            handler.wfile.write(body)
            return True

        if path == "/admin/api/logout":
            if self._require(handler) is None:
                return True
            sid = _session_id(handler)
            if sid:
                self.admin_auth.logout(sid)
            handler.json(200, {"ok": True})
            return True

        m = re.fullmatch(r"/admin/api/tenants/([^/]+)/suspend", path)
        if m:
            actor = self._require(handler)
            if actor is None:
                return True
            tid = m.group(1)
            try:
                tenant = self.admin_svc.suspend_tenant(tid, actor)
            except KeyError:
                handler.json(404, {"error": "not found"})
                return True
            handler.json(200, {"tenant": asdict(tenant)})
            return True

        if path == "/admin/api/llm":
            actor = self._require(handler)
            if actor is None:
                return True
            try:
                data = json.loads(handler.read_body().decode("utf-8") or "{}")
            except json.JSONDecodeError:
                handler.json(400, {"error": "bad json"})
                return True
            try:
                config = ProviderConfig.model_validate(data.get("settings", {}))
            except Exception as e:  # pydantic ValidationError: its text echoes the submitted values (the API key), so log the field names only
                log.warning("invalid settings: %s", [err["loc"] for err in e.errors()] if hasattr(e, "errors") else type(e).__name__)
                handler.json(400, {"error": "invalid_settings"})
                return True
            config = preserve_chatgpt_tokens(config, self.admin_svc.get_llm_settings())
            self.admin_svc.set_llm_settings(config, actor)
            handler.json(200, {"settings": config.public_dump(), "catalog": catalog_public()})
            return True

        if path == "/admin/api/llm/models":
            actor = self._require(handler)
            if actor is None:
                return True
            try:
                data = json.loads(handler.read_body().decode("utf-8") or "{}")
            except json.JSONDecodeError:
                handler.json(400, {"error": "bad json"})
                return True
            self._llm_models(
                handler,
                str(data.get("provider") or ""),
                str(data.get("base_url") or ""),
                str(data.get("api_key") or ""),
            )
            return True

        if path == "/admin/api/llm/oauth/disconnect":
            actor = self._require(handler)
            if actor is None:
                return True
            clear_litellm_auth()
            prev = self.admin_svc.get_llm_settings()
            if prev.chatgpt_connected() or prev.provider == "chatgpt":
                self.admin_svc.set_llm_settings(ProviderConfig(), actor)
            handler.json(200, {"settings": self.admin_svc.get_llm_settings().public_dump(), "catalog": catalog_public()})
            return True

        if path.startswith("/admin"):
            handler.json(404, {"error": "not found"})
            return True

        return False

    def handle_delete(self, handler: BaseHTTPRequestHandler, u) -> bool:
        if u.path == "/admin/api/audit":
            if self._require(handler) is None:
                return True
            handler.json(404, {"error": "not found"})
            return True
        if u.path.startswith("/admin"):
            handler.json(404, {"error": "not found"})
            return True
        return False
