"""Product ingest: a SaaS URL (or just a prompt) -> `product.json` + `assets/`.

One Playwright pass over the page: settle, dismiss cookie banners, scroll for lazy
images, then read text / computed styles / CSS custom properties, shoot the hero,
a capped full page, product-UI boxes and a mobile hero, and grab the logo.

Fail soft: every step is best-effort and appends a `messages` entry with a code
instead of raising. Text that is still missing falls back to the prompt, and that
field's `source` becomes `prompt`.
"""

from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

FIELDS = ("name", "url", "headline", "subheadline", "description", "cta", "features", "colors",
          "palette", "fonts", "logo", "screenshots", "source", "messages")
SOURCE_FIELDS = ("name", "headline", "subheadline", "description", "cta", "features", "colors",
                 "palette", "fonts", "logo", "screenshots")

MAX_UI = 6              # product-UI screenshots kept
MAX_CAPTURES = 24       # candidates captured before UI-likeness scoring
FULL_CAP = 6000          # ponytail: crop the full-page shot; a stitched capture can replace it.
ASSET_DIR = "assets"


# --- colours ------------------------------------------------------------------

_OPAQUE = {"transparent", "none", "inherit", "initial", "currentcolor", ""}
_RGB = re.compile(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)", re.I)
_HEX = re.compile(r"#([0-9a-f]{3,8})", re.I)


def _rgb(value) -> tuple[int, int, int] | None:
    """Parse `rgb()/rgba()/#hex` into 8-bit RGB; None when transparent or unrecognised."""
    if not value:
        return None
    v = str(value).strip().lower()
    if v in _OPAQUE:
        return None
    m = _RGB.search(v)
    if m:
        r, g, b = (max(0, min(255, int(round(float(m.group(i)))))) for i in (1, 2, 3))
        alpha = m.group(4)
        if alpha is not None:
            a = float(alpha[:-1]) / 100 if alpha.endswith("%") else float(alpha)
            if a < 0.2:
                return None
        return r, g, b
    m = _HEX.fullmatch(v)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) in (6, 8):
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return None


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % rgb


def _css_hex(value) -> str | None:
    """`rgb()/rgba()/#hex` -> `#rrggbb[aa]`; None when transparent or unrecognised."""
    if not value:
        return None
    v = str(value).strip().lower()
    if v in _OPAQUE:
        return None
    m = _RGB.search(v)
    if m:
        r, g, b = (max(0, min(255, int(round(float(m.group(i)))))) for i in (1, 2, 3))
        alpha = m.group(4)
        a = 1.0
        if alpha is not None:
            a = float(alpha[:-1]) / 100 if alpha.endswith("%") else float(alpha)
        if a <= 0:
            return None
        out = "#%02x%02x%02x" % (r, g, b)
        return out if a >= 0.999 else out + "%02x" % max(0, min(255, int(round(a * 255))))
    m = _HEX.fullmatch(v)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) == 8:
            if h[6:] == "00":
                return None
            return "#" + h if h[6:] != "ff" else "#" + h[:6]
        if len(h) == 6:
            return "#" + h
    return None


def _sat(rgb) -> float:
    return (max(rgb) - min(rgb)) / max(rgb) if max(rgb) else 0.0


def _palette(png: Path, k: int = 6) -> list[str]:
    img = cv2.imread(str(png), cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        return []
    step = max(1, int(max(img.shape[:2]) / 240))
    data = img[::step, ::step].reshape(-1, 3).astype(np.float32)
    k = min(k, len(data))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, labels, centers = cv2.kmeans(data, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k)
    return [_hex((int(centers[i][2]), int(centers[i][1]), int(centers[i][0]))) for i in np.argsort(-counts)]


# --- page scripts -------------------------------------------------------------

JS_TEXT = r"""() => {
  const vis = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return !!r && r.width > 2 && r.height > 2 && cs.display !== 'none' && cs.visibility !== 'hidden'
      && parseFloat(cs.opacity || '1') > 0.1; };
  const txt = el => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
  const prop = n => { const m = document.querySelector('meta[property="' + n + '"], meta[name="' + n + '"]');
    return m && m.content ? m.content.trim() : null; };
  const h1s = [...document.querySelectorAll('h1')].filter(vis);
  h1s.sort((a, b) => (parseFloat(getComputedStyle(b).fontSize) || 0) - (parseFloat(getComputedStyle(a).fontSize) || 0));
  const h1 = h1s[0] || null;
  const headline = h1 ? txt(h1) : null;
  let sub = null;
  if (h1) {
    const bottom = h1.getBoundingClientRect().bottom;
    for (const el of document.querySelectorAll('p, h2, h3')) {
      if (!vis(el) || h1.contains(el) || el.contains(h1)) continue;
      if (el.getBoundingClientRect().top < bottom - 4) continue;
      const t = txt(el);
      if (t.length < 12 || t.length > 400) continue;
      sub = t; break;
    }
  }
  let cta = null, best = -1;
  const h1r = h1 ? h1.getBoundingClientRect() : null;
  for (const el of document.querySelectorAll('a, button, [role="button"]')) {
    if (!vis(el)) continue;
    const t = txt(el);
    const words = t.split(/\s+/).length;
    if (!t || t.length > 45 || words > 5) continue;
    const r = el.getBoundingClientRect();
    if (r.width > 600 || r.height > 120) continue;   // app rows and cards are not CTAs
    const cs = getComputedStyle(el);
    const bg = cs.backgroundColor || '';
    const filled = !!bg && !/^rgba\(0,\s*0,\s*0,\s*0\)$/.test(bg) && !/,\s*0\)$/.test(bg);
    const shape = r.height >= 28 && r.height <= 90 ? 1.3 : 0.9;
    const nearH1 = h1r && r.top > h1r.top - 150 && r.top < h1r.bottom + 500 ? 1.8 : 1.0;
    const s = Math.sqrt(Math.max(1, r.width * r.height)) * shape * (filled ? 2.4 : 1.0)
            * (el.tagName === 'BUTTON' || el.getAttribute('role') === 'button' ? 1.25 : 1.0)
            * (r.top < innerHeight * 1.2 ? 1.6 : 0.8) * (words <= 4 ? 1.2 : 1.0) * nearH1;
    if (s > best) { best = s; cta = { text: t, bg: filled ? bg : null, fg: cs.color }; }
  }
  const features = [];
  const seen = new Set();
  const bodyText = el => { const t = txt(el);
    if (t.length < 20 || t.length > 400) return null;
    if (el.tagName === 'P') return t;
    return /[.!?。]\s|^[A-Z].*[.!?]$/.test(t) && t.split(/\s+/).length >= 6 ? t : null; };
  for (const h of document.querySelectorAll('h2, h3')) {
    if (!vis(h) || h.closest('nav, footer, header')) continue;
    const title = txt(h);
    if (!title || title.length > 90 || seen.has(title)) continue;
    let body = null, node = h;
    for (let i = 0; i < 8 && node && !body; i++) {
      node = node.nextElementSibling;
      if (!node) break;
      body = bodyText(node);
    }
    if (!body) {
      const scope = h.closest('section, article, li, div');
      if (scope) {
        const p = [...scope.querySelectorAll('p')].find(e => vis(e) && bodyText(e));
        if (p) body = bodyText(p);
      }
    }
    if (!body) continue;
    seen.add(title);
    features.push({ title, body });
    if (features.length >= 6) break;
  }
  return { title: document.title || null, og_site: prop('og:site_name'),
           description: prop('description') || prop('og:description'),
           headline, sub, cta, features };
}"""

JS_STYLES = r"""() => {
  const vis = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && cs.display !== 'none' && cs.visibility !== 'hidden'; };
  const root = document.documentElement, rcs = getComputedStyle(root);
  const names = new Set();
  const grab = text => { const rx = /(--[A-Za-z0-9_-]+)\s*:\s*([^;{}]+)/g; let m;
    while ((m = rx.exec(text || ''))) names.add(m[1]); };
  grab(rcs.cssText);
  for (const sheet of document.styleSheets) {
    let rules = null; try { rules = sheet.cssRules; } catch (e) { continue; }
    if (!rules) continue;
    for (const rule of rules) if (rule.cssText) grab(rule.cssText);
  }
  const vars = {};
  for (const n of names) { const v = (rcs.getPropertyValue(n) || '').trim(); if (v) vars[n] = v; }
  const body = getComputedStyle(document.body || root);
  const header = document.querySelector('header, [role="banner"], nav');
  const link = [...document.querySelectorAll('a[href]')].find(el => vis(el) && (el.innerText || '').trim());
  const fam = el => { if (!el) return null;
    const first = (getComputedStyle(el).fontFamily || '').split(',')[0].trim().replace(/^["']|["']$/g, '');
    return first || null; };
  const h1 = [...document.querySelectorAll('h1')].find(vis) || document.querySelector('h1');
  return {
    body: { bg: body.backgroundColor, fg: body.color },
    header: header ? { bg: getComputedStyle(header).backgroundColor } : null,
    link: link ? { fg: getComputedStyle(link).color } : null,
    vars, fonts: { heading: fam(h1), body: fam(document.body) },
  };
}"""

JS_LOGO = r"""(name) => {
  const norm = s => (s || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const nname = norm(name);
  const ok = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width >= 16 && r.height >= 10 && cs.display !== 'none' && cs.visibility !== 'hidden'
      && parseFloat(cs.opacity || '1') > 0.1; };
  const marks = el => ['class', 'id', 'alt', 'aria-label'].map(a => el.getAttribute(a) || '').join(' ').toLowerCase();
  const strip = el => /logo.*(cloud|wall|grid|list|strip)|logos?\b.*(cloud|wall)|customer|partner|trusted|sponsor/.test(marks(el));
  // Header only, only the top band: a logo wall further down is never a logo.
  const scope = [...document.querySelectorAll('header, nav, [role="banner"], [class*="header" i], [class*="navbar" i]')]
    .filter(el => { const r = el.getBoundingClientRect(); return r.height > 8 && r.top < 160 && r.bottom > 0; });
  const found = [];
  for (const root of scope) for (const el of root.querySelectorAll('svg, img')) {
    if (!ok(el) || strip(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.top >= 160) continue;
    const a = el.closest('a[href]');
    let rootLink = false;
    if (a) {
      try { const u = new URL(a.href, location.href);
        rootLink = u.origin === location.origin && (u.pathname === '/' || u.pathname === ''); } catch (e) {}
      if (!rootLink) {   // some sites link home from "/homepage" or "/home"
        const lab = ((a.innerText || '') + ' ' + (a.getAttribute('aria-label') || '') + ' ' +
                     (a.getAttribute('title') || '')).toLowerCase();
        rootLink = /home|homepage|logo/.test(lab);
      }
    }
    const label = norm((el.getAttribute('alt') || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' +
                       (a ? (a.innerText || a.getAttribute('aria-label') || '') : '') + ' ' + marks(el));
    const named = nname && label.includes(nname);
    const score = rootLink && named ? 4 : rootLink ? 3 : /logo|brand|wordmark|word-mark/.test(marks(el)) ? 2 : 1;
    found.push({ el, score, area: r.width * r.height });
  }
  found.sort((a, b) => b.score - a.score || b.area - a.area);
  if (found.length && found[0].score >= 3) {
    found[0].el.setAttribute('data-kf-logo', '1');
    const r = found[0].el.getBoundingClientRect();
    return { kind: 'element', count: found.length, score: found[0].score, w: Math.round(r.width), h: Math.round(r.height) };
  }
  const touch = document.querySelector('link[rel="apple-touch-icon"], link[rel="apple-touch-icon-precomposed"]');
  if (touch && touch.href) return { kind: 'url', url: touch.href, how: 'touch_icon' };
  const size = l => { const s = (l.getAttribute('sizes') || '').toLowerCase().split(/[\s,]+/)
      .map(v => v.split('x').map(Number)).filter(v => v.length === 2 && v[0] > 0 && v[1] > 0);
    return s.length ? Math.max(...s.map(v => v[0] * v[1])) : 0; };
  const icons = [...document.querySelectorAll('link[rel~="icon"]')].sort((a, b) => size(b) - size(a));
  if (icons.length && icons[0].href) return { kind: 'url', url: icons[0].href, how: 'icon' };
  if (found.length) {   // last resort stays inside the header band
    found[0].el.setAttribute('data-kf-logo', '1');
    const r = found[0].el.getBoundingClientRect();
    return { kind: 'element', count: found.length, score: found[0].score, w: Math.round(r.width), h: Math.round(r.height) };
  }
  const og = document.querySelector('meta[property="og:image"], meta[name="og:image"]');
  if (og && og.content) return { kind: 'url', url: new URL(og.content, location.href).href, how: 'og_image' };
  return { kind: null };
}"""

JS_COOKIES = r"""() => {
  const near = el => { let n = el, i = 0;
    while (n && i < 6) {
      const cls = n.className && n.className.baseVal !== undefined ? n.className.baseVal : (n.className || '');
      const sig = String(cls) + ' ' + (n.id || '') + ' ' + (n.getAttribute && (n.getAttribute('aria-label') || ''));
      if (/cookie|consent|gdpr|onetrust|privacy|banner|notice/i.test(sig)) return true;
      n = n.parentElement; i++;
    }
    return false; };
  const clickable = /(accept|agree|allow|동의|확인|수락|허용)/i;
  const reject = /(reject|decline|necessary|essential|manage|settings|거부|거절|필수|설정)/i;
  let n = 0;
  for (const el of document.querySelectorAll('button, [role="button"], a')) {
    const t = (el.innerText || el.textContent || '').trim();
    if (!t || t.length > 40 || !clickable.test(t) || reject.test(t)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 8 || r.height < 8) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (!near(el)) continue;
    try { el.click(); n++; } catch (e) {}
    if (n >= 3) break;
  }
  return n;
}"""

JS_UI = r"""() => {
  const vis = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && cs.display !== 'none' && cs.visibility !== 'hidden'
      && parseFloat(cs.opacity || '1') > 0.1; };
  const out = [];
  const seen = new Set();
  const mediaTag = tag => ['img', 'picture', 'video', 'canvas'].includes(tag);
  const add = (el, score, why, opts) => {
    opts = opts || {};
    if (!el || seen.has(el) || !vis(el) || out.length >= 120) return false;
    const r = el.getBoundingClientRect();
    if (r.width < (opts.minW || 480) || r.height < (opts.minH || 270)
        || r.height > (opts.maxH || 3000) || r.width > (opts.maxW || 5000)) return false;
    const tag = el.tagName.toLowerCase();
    if (!opts.dom && tag === 'div' && getComputedStyle(el).backgroundImage === 'none'
        && !el.querySelector('img, svg, video, canvas')) return false;
    seen.add(el);
    el.setAttribute('data-kf-sec', String(out.length));
    out.push({ i: out.length, x: r.left + scrollX, y: r.top + scrollY,
               w: Math.round(r.width), h: Math.round(r.height), tag, why,
               source: opts.source || (mediaTag(tag) ? 'media' : 'dom'), score });
    return true;
  };
  // 1) large boxes that look like product UI
  for (const el of document.querySelectorAll('img, picture, video, canvas, [class*="screenshot" i], [class*="hero" i], [class*="product" i], [class*="demo" i], [class*="dashboard" i], [class*="app-preview" i]')) {
    if (!vis(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 600 || r.height < 300 || r.height > 2400) continue;
    const tag = el.tagName.toLowerCase();
    const cls = String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : (el.className || '')).toLowerCase();
    const media = tag === 'img' || tag === 'picture' || tag === 'video' || tag === 'canvas';
    const score = media ? 3
      : /(screenshot|product|demo|dashboard|app-preview)/.test(cls) ? 2 : 1;
    add(el, score, media ? tag : 'box');
  }
  // 2) product shots anywhere in the page (feature sections, not just the hero): any
  //    <img>/<picture>/<video> at least 480x270 (enforced by add() above)
  for (const el of document.querySelectorAll('img, picture, video')) add(el, 3, el.tagName.toLowerCase());

  // 3) DOM-built app mockups: SaaS homepages often show the product as plain divs, so
  //    a box between 480x270 and 1920x1400 with many descendants, small text, a card
  //    look (rounded/border/shadow), no h1, outside page chrome and with real visual
  //    blocks (not a text-only column) is a product-UI candidate too.
  const h1 = [...document.querySelectorAll('h1')].find(vis) || null;
  const chrome = el => el.closest('header, footer, nav, [role="banner"], [role="navigation"], [role="contentinfo"]');
  const transparent = c => !c || c === 'transparent' || /^rgba\(0,\s*0,\s*0,\s*0\)$/.test(c);
  const sides = ['Top', 'Right', 'Bottom', 'Left'];
  let domKept = 0;
  for (const el of document.querySelectorAll('div, section, figure, article')) {
    if (domKept >= 12) break;
    if (!vis(el) || chrome(el)) continue;
    if (h1 && (el.contains(h1) || h1.contains(el))) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 480 || r.height < 270 || r.width > 1920 || r.height > 1400) continue;
    const cs = getComputedStyle(el);
    const rounded = (parseFloat(cs.borderTopLeftRadius) || 0) >= 4;
    const bordered = sides.some(s => (parseFloat(cs['border' + s + 'Width']) || 0) >= 1
                                   && cs['border' + s + 'Style'] !== 'none');
    const shadow = !!cs.boxShadow && cs.boxShadow !== 'none';
    if (!rounded && !bordered && !shadow) continue;
    let total = 0, small = 0, blocks = 0;
    for (const d of el.querySelectorAll('*')) {
      if (++total > 400) break;
      const dcs = getComputedStyle(d);
      if (dcs.display === 'none' || dcs.visibility === 'hidden') continue;
      let direct = '';
      for (const n of d.childNodes) if (n.nodeType === 3) direct += n.textContent;
      if (direct.trim().length > 1) {
        const fs = parseFloat(dcs.fontSize) || 0;
        if (fs > 0 && fs <= 14) small++;
      }
      const hasBorder = sides.some(s => (parseFloat(dcs['border' + s + 'Width']) || 0) >= 1);
      if (!transparent(dcs.backgroundColor) || hasBorder
          || (dcs.boxShadow && dcs.boxShadow !== 'none')
          || ['IMG', 'SVG', 'CANVAS', 'VIDEO', 'INPUT', 'BUTTON', 'TABLE', 'TR', 'TD', 'TH', 'HR'].includes(d.tagName)) blocks++;
    }
    if (total < 25 || small < 2 || blocks < 6) continue;
    const ar = r.width / Math.max(1, r.height);
    // Below media (score 3): a DOM box adds coverage but never displaces a real
    // product screenshot it overlaps.
    const score = 1.8 + (rounded ? 0.3 : 0) + (shadow ? 0.2 : 0)
                + (ar >= 1.2 && ar <= 2.2 ? 0.3 : 0) + (total <= 150 ? 0.2 : 0);
    if (add(el, score, 'dom', { dom: true, maxW: 1920, maxH: 1400 })) domKept++;
  }
  return out;
}"""


JS_UI_SPEC = r"""(idx) => {
  const root = document.querySelector('[data-kf-sec="' + idx + '"]');
  if (!root) return null;
  const rootRect = root.getBoundingClientRect();
  if (!rootRect.width || !rootRect.height) return null;
  const nodes = [];
  let budget = 9000;
  const alphaOf = c => { if (!c || c === 'transparent') return 0;
    const m = String(c).match(/rgba?\(([^)]+)\)/); if (!m) return 1;
    const p = m[1].split(/[\s,/]+/).filter(Boolean); if (p.length < 4) return 1;
    const a = parseFloat(p[3]); return p[3].indexOf('%') >= 0 ? a / 100 : a; };
  const radOf = (cs, r) => { const raw = String(cs.borderTopLeftRadius || '0');
    if (raw.indexOf('%') >= 0) return Math.min(r.width, r.height) / 2 * (parseFloat(raw) || 0) / 100;
    return parseFloat(raw) || 0; };
  const borderPick = cs => { let best = null;
    for (const s of ['Top', 'Right', 'Bottom', 'Left']) {
      const w = parseFloat(cs['border' + s + 'Width']) || 0;
      const col = cs['border' + s + 'Color'];
      if (w >= 1 && cs['border' + s + 'Style'] !== 'none' && cs['border' + s + 'Style'] !== 'hidden'
          && alphaOf(col) > 0 && (!best || w > best.w)) best = { w, color: col };
    }
    return best; };
  const plain = r => ({ left: r.left, top: r.top, right: r.right, bottom: r.bottom,
                          width: r.width, height: r.height });
  const clipOf = (el, r) => {
    let { left, top, right, bottom } = plain(r);
    left = Math.max(left, rootRect.left); top = Math.max(top, rootRect.top);
    right = Math.min(right, rootRect.right); bottom = Math.min(bottom, rootRect.bottom);
    let p = el.parentElement;
    while (p) {
      const pcs = getComputedStyle(p);
      const pr = p.getBoundingClientRect();
      if (['hidden', 'clip', 'scroll', 'auto'].includes(pcs.overflowX)) {
        left = Math.max(left, pr.left); right = Math.min(right, pr.right); }
      if (['hidden', 'clip', 'scroll', 'auto'].includes(pcs.overflowY)) {
        top = Math.max(top, pr.top); bottom = Math.min(bottom, pr.bottom); }
      if (p === root) break;
      p = p.parentElement;
    }
    if (right <= left || bottom <= top) return null;
    return { left, top, right, bottom, width: right - left, height: bottom - top };
  };
  const rel = r => [r.left - rootRect.left, r.top - rootRect.top, r.width, r.height];
  const collapse = s => String(s || '').replace(/\s+/g, ' ').trim();
  const addText = (tNode, parentEl, parentIdx, cs, clip) => {
    if (nodes.length >= 2500) return;
    const words = []; const rx = /\S+/g; let m;
    while ((m = rx.exec(tNode.textContent || ''))) words.push({ text: m[0], start: m.index });
    if (!words.length) return;
    const full = document.createRange(); full.selectNodeContents(tNode);
    const lines = [...full.getClientRects()].filter(r => r.width > 0 && r.height > 0);
    if (!lines.length) return;
    const buckets = lines.map(() => []);
    for (const wd of words) {
      const wr = document.createRange(); wr.setStart(tNode, wd.start);
      wr.setEnd(tNode, wd.start + wd.text.length);
      const rect = wr.getBoundingClientRect();
      if (!rect.width && !rect.height) continue;
      let bi = lines.findIndex(r => rect.top < r.bottom - 0.5 && rect.bottom > r.top + 0.5);
      if (bi < 0) { let bd = 1e9; lines.forEach((r, i) => { const d = Math.abs((r.top + r.bottom) / 2 - (rect.top + rect.bottom) / 2); if (d < bd) { bd = d; bi = i; } }); }
      if (bi >= 0) buckets[bi].push(wd.text);
    }
    const size = parseFloat(cs.fontSize) || 0;
    let weight = parseInt(cs.fontWeight, 10);
    if (isNaN(weight)) weight = cs.fontWeight === 'bold' ? 700 : 400;
    lines.forEach((line, i) => {
      if (!buckets[i].length) return;
      let r = plain(line);
      if (clip) { r = { left: Math.max(r.left, clip.left), top: Math.max(r.top, clip.top),
        right: Math.min(r.right, clip.right), bottom: Math.min(r.bottom, clip.bottom),
        width: Math.min(r.right, clip.right) - Math.max(r.left, clip.left),
        height: Math.min(r.bottom, clip.bottom) - Math.max(r.top, clip.top) };
        if (r.width <= 0 || r.height <= 0) return; }
      nodes.push({ kind: 'text', box: rel(r), parent: parentIdx, text: buckets[i].join(' '),
                   size, weight, color: cs.color, align: cs.textAlign || 'left' });
    });
  };
  const walk = (el, parentIdx, suppressText) => {
    if (--budget < 0 || nodes.length >= 2500) return;
    const tag = el.tagName.toLowerCase();
    if (['script', 'style', 'noscript', 'template'].includes(tag)) return;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.visibility === 'collapse') return;
    if (parseFloat(cs.opacity || '1') <= 0) return;
    const rect = el.getBoundingClientRect();
    const isRoot = el === root;
    let clip = null;
    if (rect.width > 0 && rect.height > 0) {
      clip = isRoot ? plain(rect) : clipOf(el, rect);
      if (!clip) return;
    }
    const role = el.getAttribute('role') || '';
    const ce = el.getAttribute('contenteditable');
    const isInput = tag === 'input' || tag === 'textarea' || tag === 'select'
      || (ce !== null && ce !== 'false') || role === 'searchbox' || role === 'textbox';
    const radius = rect.width > 0 ? radOf(cs, rect) : 0;
    const bgA = alphaOf(cs.backgroundColor);
    const border = borderPick(cs);
    const shadow = !!cs.boxShadow && cs.boxShadow !== 'none';
    const isMedia = tag === 'img' || tag === 'svg' || tag === 'canvas' || tag === 'video';
    let isButton = tag === 'button' || role === 'button';
    if (tag === 'a' && !isButton) {
      const pill = (radius >= 8 || radius >= 0.35 * rect.height) && rect.height >= 14 && rect.height <= 90
        && (bgA > 0 || border);
      if (pill) isButton = true;
    }
    const isPanel = !isInput && !isButton && !isMedia && clip
      && (bgA > 0 || border || shadow || (cs.backgroundImage && cs.backgroundImage !== 'none'));
    let myIdx = parentIdx;
    let childSuppress = suppressText;
    if (clip && isInput) {
      const inner = el.querySelector ? el.querySelector('input, textarea') : null;
      const src = (inner && inner.value !== undefined) ? inner : el;
      const val = (src && 'value' in src) ? String(src.value || '')
        : (tag === 'select' ? collapse((el.options && el.options[el.selectedIndex] || {}).text || '')
        : collapse(el.textContent || ''));
      myIdx = nodes.length;
      nodes.push({ kind: 'input', box: rel(clip), parent: parentIdx,
                   text: tag === 'select' ? val : String((src && src.value) || val || ''),
                   placeholder: (src && src.getAttribute && src.getAttribute('placeholder')) || '',
                   fill: bgA > 0 ? cs.backgroundColor : null, radius });
      return;
    }
    if (clip && isButton) {
      myIdx = nodes.length;
      nodes.push({ kind: 'button', box: rel(clip), parent: parentIdx,
                   text: collapse(el.innerText || el.textContent || ''),
                   fill: bgA > 0 ? cs.backgroundColor : null, color: cs.color, radius });
      childSuppress = true;
    } else if (clip && isMedia) {
      myIdx = nodes.length;
      const small = Math.max(rect.width, rect.height) < 40;
      nodes.push({ kind: small ? 'icon' : 'image', box: rel(clip), parent: parentIdx, radius });
      return;
    } else if (isPanel) {
      myIdx = nodes.length;
      nodes.push({ kind: 'panel', box: rel(clip), parent: parentIdx,
                   fill: bgA > 0 ? cs.backgroundColor : null,
                   border: border ? border.color : null, radius, shadow });
    }
    if (tag === 'svg' || tag === 'canvas' || tag === 'video' || tag === 'img') return;
    for (const child of el.childNodes) {
      if (child.nodeType === 3) {
        if (!childSuppress && collapse(child.textContent)) addText(child, el, myIdx, cs, clip);
      } else if (child.nodeType === 1) {
        walk(child, myIdx, childSuppress);
      }
      if (nodes.length >= 2500) return;
    }
  };
  try { walk(root, -1, false); } catch (e) { /* fail soft: partial spec */ }
  const rcs = getComputedStyle(root);
  return { w: rootRect.width, h: rootRect.height,
           font: (rcs.fontFamily || '').split(',')[0].replace(/^["']|["']$/g, '').trim() || null,
           rootBg: rcs.backgroundColor, nodes };
}"""

JS_HIDE_FIXED = r"""() => {
  const els = [...document.querySelectorAll('body *')].filter(el => {
    const p = getComputedStyle(el).position; return p === 'fixed' || p === 'sticky'; });
  for (const el of els) { el.setAttribute('data-kf-was-vis', el.style.visibility || '');
    el.style.setProperty('visibility', 'hidden', 'important'); }
  return els.length;
}"""

JS_SHOW_FIXED = r"""() => {
  for (const el of document.querySelectorAll('[data-kf-was-vis]')) {
    el.style.visibility = el.getAttribute('data-kf-was-vis'); el.removeAttribute('data-kf-was-vis'); }
}"""


# --- product skeleton / helpers ------------------------------------------------

def _blank(url: str | None) -> dict:
    return {"name": None, "url": url, "headline": None, "subheadline": None, "description": None,
            "cta": None, "features": [], "colors": {"primary": None, "accent": None,
                                                    "background": None, "text": None},
            "palette": [], "fonts": {"heading": None, "body": None}, "logo": None,
            "screenshots": [], "source": {f: None for f in SOURCE_FIELDS}, "messages": []}


def _from_prompt(prompt: str) -> dict:
    lines = [ln.strip() for ln in (prompt or "").strip().splitlines() if ln.strip()]
    if not lines:
        return {}
    first = lines[0]
    name = first if len(first) <= 60 else " ".join(first.split()[:8])[:60].rstrip(" ,;:-")
    return {"name": name, "headline": lines[1] if len(lines) > 1 else first,
            "description": " ".join(lines[1:]) if len(lines) > 1 else first}


def _tidy_title(title: str | None) -> str | None:
    t = re.sub(r"\s+", " ", title or "").strip()
    return (re.split(r"\s+[|–—·]\s+|\s+-\s+", t)[0].strip() or t) if t else None


def _dedupe_text(text: str | None) -> str | None:
    """Some heroes repeat the h1 twice (animation/screen-reader copies). Keep one copy."""
    t = re.sub(r"\s+", " ", text or "").strip()
    words = t.split(" ")
    h = len(words) // 2
    if h >= 4 and len(words) % 2 == 0 and words[:h] == words[h:]:
        t = " ".join(words[:h])
    return t or None


def _save_png(png: bytes, path: Path) -> tuple[int, int] | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    try:
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


def _page_png(page, **kwargs) -> bytes:
    """Viewport PNG; if Playwright's own wait (e.g. fonts) hangs, capture through CDP."""
    try:
        return page.screenshot(type="png", **kwargs)
    except Exception:
        cdp = page.context.new_cdp_session(page)
        try:
            return base64.b64decode(cdp.send("Page.captureScreenshot", {"format": "png"})["data"])
        finally:
            cdp.detach()


def _overlap(a: dict, b: dict) -> float:
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    if w <= 0 or h <= 0:
        return 0.0
    return (w * h) / max(1, min(a["w"] * a["h"], b["w"] * b["h"]))


def _pick_candidates(cands: list[dict]) -> list[dict]:
    picked: list[dict] = []
    # Best JS score first, then page order, so candidates below the fold are not
    # crowded out by oversized hero/backdrop media.
    for c in sorted(cands, key=lambda c: (-c["score"], c["y"])):
        if any(_overlap(c, p) >= 0.6 for p in picked):
            continue
        picked.append(c)
    picked.sort(key=lambda c: c["y"])
    return picked[:MAX_CAPTURES]


# --- UI-likeness (a product shot has many straight edges and rectangles, few colours) ---

def _ahash(bgr: np.ndarray) -> int:
    """8x8 average hash: 64-bit fingerprint; Hamming <= 6 means near-duplicate."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (8, 8), interpolation=cv2.INTER_AREA).astype(np.float32)
    bits = (small > small.mean()).flatten()
    return int(sum(1 << i for i, b in enumerate(bits) if b))


def _hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def _ui_metrics(png: bytes) -> dict:
    """Score a screenshot as product UI: Canny edge density, axis-aligned straight
    edges (Sobel share + long Hough runs + axis-aligned approxPolyDP rectangles),
    flat-colour share and text-sized components.

    Returns {"score", "drop" (reason or None), "ahash"}; drops photos of people /
    landscapes (few straight edges, many colours), logo walls (many small separated
    blobs on a flat background) and low-edge illustrations. Fail soft: undecodable
    images score 0 with a reason.
    """
    bgr = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if bgr is None or bgr.size == 0:
        return {"score": 0.0, "drop": "decode_failed", "ahash": 0}
    h, w = bgr.shape[:2]
    scale = 720 / max(h, w)
    small = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))),
                       interpolation=cv2.INTER_AREA) if scale < 1 else bgr
    area = small.shape[0] * small.shape[1]
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 60, 160)
    edge_density = float((edges > 0).mean())

    # Share of edge pixels whose gradient is axis-aligned (horizontal/vertical edge).
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    ax, ay = np.abs(gx), np.abs(gy)
    emask = edges > 0
    axis_share = (float(((np.maximum(ax, ay) / (ax + ay + 1e-6))[emask] > 0.82).mean())
                  if emask.any() else 0.0)

    hough_axis = hough_diag = 0
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=60, minLineLength=40, maxLineGap=5)
    if lines is not None:
        for x1, y1, x2, y2 in lines.reshape(-1, 4):
            dx, dy = abs(int(x2) - int(x1)), abs(int(y2) - int(y1))
            if dx >= 3 * max(1, dy) or dy >= 3 * max(1, dx):
                hough_axis += 1
            else:
                hough_diag += 1

    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    rects = rects_axis = 0
    for c in contours:
        a = cv2.contourArea(c)
        if a < area * 0.0004 or a > area * 0.9:
            continue
        approx = cv2.approxPolyDP(c, 0.03 * cv2.arcLength(c, True), True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            rects += 1
            pts = approx.reshape(-1, 2).astype(np.float32)
            xs, ys = np.sort(pts[:, 0]), np.sort(pts[:, 1])
            if xs[1] - xs[0] < 3 and xs[3] - xs[2] < 3 and ys[1] - ys[0] < 3 and ys[3] - ys[2] < 3:
                rects_axis += 1

    q = (small // 8).astype(np.int32)
    hist = np.bincount((q[..., 0] * 1024 + q[..., 1] * 32 + q[..., 2]).ravel(),
                       minlength=32768).astype(np.float64)
    frac16 = float(np.sort(hist)[-16:].sum() / max(1.0, hist.sum()))

    bg = np.median(small.reshape(-1, 3), axis=0)
    mask = (np.abs(small.astype(np.float32) - bg).sum(axis=2) > 60).astype(np.uint8)
    content_frac = float(mask.mean())
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    comps = [int(s[4]) for s in stats[1:] if s[4] >= 12]
    medium = sum(1 for s in stats[1:] if s[4] >= area * 0.002)
    textish = sum(1 for s in stats[1:] if s[4] >= 12 and s[3] <= 30 and s[2] <= 120)

    faces = 0
    try:
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        if not cascade.empty():
            faces = len(cascade.detectMultiScale(gray, 1.1, 4, minSize=(36, 36)))
    except Exception:
        pass
    ycrcb = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)
    skin = float(((ycrcb[..., 1] >= 133) & (ycrcb[..., 1] <= 173) &
                  (ycrcb[..., 2] >= 77) & (ycrcb[..., 2] <= 127)).mean())

    # UI-likeness: straight axis-aligned edges and rectangles, flat colours, text rows.
    edge_score = min(edge_density / 0.035, 1.0)
    if edge_density > 0.15:
        edge_score *= 0.35            # noise-like texture, not UI lines
    elif edge_density > 0.08:
        edge_score *= 0.7
    axis_score = min(axis_share / 0.50, 1.0)
    struct_score = 0.5 * min(rects_axis / 4.0, 1.0) + 0.5 * min(hough_axis / 40.0, 1.0)
    flat_score = min(frac16 / 0.70, 1.0)
    text_score = min(textish / 60.0, 1.0)
    content_score = min(content_frac / 0.14, 1.0) * (0.25 if content_frac > 0.65 else 1.0)
    score = round(max(0.0, 0.20 * edge_score + 0.25 * axis_score + 0.25 * struct_score
                      + 0.15 * flat_score + 0.075 * text_score + 0.075 * content_score), 3)

    ratio = w / max(1, h)
    drop = None
    if ratio > 8 or ratio < 0.25:
        drop = "aspect"
    elif edge_density < 0.008:
        drop = "few_edges"
    elif axis_share < 0.30:
        drop = "photo_or_diagonal"
    elif frac16 < 0.35:
        drop = "photo_colours"
    elif faces >= 1:
        drop = "person"
    elif skin > 0.11 and axis_share < 0.50 and rects_axis < 2:
        drop = "person"               # cascade is absent in OpenCV 5; skin is the fallback signal
    elif content_frac < 0.08:
        drop = "sparse"
    elif (content_frac < 0.18 and medium >= 6 and edge_density < 0.02
          and rects_axis < 4 and hough_axis < 20):
        drop = "logo_wall"
    elif score < 0.10:
        drop = "low_ui_score"
    return {"score": score, "drop": drop, "ahash": _ahash(bgr),
            "metrics": {"edge_density": round(edge_density, 4), "rects": rects,
                        "rects_axis": rects_axis, "axis_share": round(axis_share, 3),
                        "hough_axis": hough_axis, "hough_diag": hough_diag,
                        "frac16": round(frac16, 3), "content": round(content_frac, 3),
                        "comps": len(comps), "medium": medium, "textish": textish,
                        "faces": faces, "skin": round(skin, 3), "w": w, "h": h}}


# --- DOM -> ui.json (schema keepframe.ui/1) ------------------------------------

MAX_UI_NODES = 600


def _union_box(boxes: list[list[int]]) -> list[int]:
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return [x0, y0, x1 - x0, y1 - y0]


def _dom_groups(nodes: list[dict]) -> tuple[list[dict], str | None]:
    """Rows: aligned siblings under one parent (similar height, centre-aligned,
    non-overlapping in x). Lists: rows stacked with aligned x/width/height."""
    by_id = {n["id"]: n for n in nodes}
    kids: dict[str | None, list[dict]] = {}
    for n in nodes:
        kids.setdefault(n.get("parent"), []).append(n)

    def cy(n) -> float:
        return n["box"][1] + n["box"][3] / 2

    rows: list[dict] = []
    for parent, members in kids.items():
        bands: list[list[dict]] = []
        for n in sorted(members, key=lambda m: (cy(m), m["box"][0])):
            placed = False
            for band in bands:
                bcy = sum(cy(m) for m in band) / len(band)
                bh = sum(m["box"][3] for m in band) / len(band)
                overlap = any(min(n["box"][0] + n["box"][2], m["box"][0] + m["box"][2])
                              - max(n["box"][0], m["box"][0]) > 2 for m in band)
                if not overlap and abs(cy(n) - bcy) <= max(4.0, 0.5 * min(n["box"][3], bh)):
                    band.append(n)
                    placed = True
                    break
            if not placed:
                bands.append([n])
        for band in bands:
            if len(band) < 2:
                continue
            hs = [m["box"][3] for m in band]
            if max(hs) > 3.5 * max(1, min(hs)):
                continue
            band.sort(key=lambda m: m["box"][0])
            rows.append({"members": [m["id"] for m in band],
                         "box": _union_box([m["box"] for m in band]), "origin": parent})
    rows.sort(key=lambda r: (r["box"][1], r["box"][0]))
    for i, r in enumerate(rows, 1):
        r["id"] = f"r{i}"

    def same_origin(a: dict, b: dict) -> bool:
        if a["origin"] == b["origin"]:
            return True
        pa, pb = by_id.get(a["origin"]), by_id.get(b["origin"])
        if pa is None or pb is None:
            return a["origin"] is None and b["origin"] is None
        if pa.get("parent") == pb.get("parent"):
            return True
        return (abs(pa["box"][0] - pb["box"][0]) <= 8
                and abs(pa["box"][2] - pb["box"][2]) <= max(16, 0.3 * max(pa["box"][2], pb["box"][2])))

    lists: list[list[dict]] = []
    for r in rows:
        placed = False
        for lst in lists:
            last = lst[-1]
            gap = r["box"][1] - (last["box"][1] + last["box"][3])
            if (same_origin(last, r) and r["box"][1] >= last["box"][1] + last["box"][3] - 2
                    and abs(r["box"][0] - last["box"][0]) <= 8
                    and abs(r["box"][2] - last["box"][2]) <= max(16, 0.3 * max(r["box"][2], last["box"][2]))
                    and abs(r["box"][3] - last["box"][3]) <= max(10, 0.7 * max(r["box"][3], last["box"][3]))
                    and -2 <= gap <= max(28, 2.0 * last["box"][3])):
                lst.append(r)
                placed = True
                break
        if not placed:
            lists.append([r])

    groups = [{"id": r["id"], "type": "row", "members": r["members"], "box": r["box"]} for r in rows]
    big: list[dict] | None = None
    for i, lst in enumerate([l for l in lists if len(l) >= 2], 1):
        gid = f"l{i}"
        groups.append({"id": gid, "type": "list", "members": [r["id"] for r in lst],
                       "box": _union_box([r["box"] for r in lst])})
        if big is None or len(lst) > len(big):
            big = lst
    focus = None
    if big:
        focus = big[len(big) // 2]["id"]
    elif rows:
        focus = rows[len(rows) // 2]["id"]
    return groups, focus


def _dom_spec(raw: dict | None, png: bytes, assets: Path, k: int, size: tuple[int, int]) -> dict | None:
    """Build a `keepframe.ui/1` spec from the JS_UI_SPEC walk; image/icon crops
    are cut from the element screenshot. None when there is nothing usable."""
    if not raw or not raw.get("nodes"):
        return None
    prelim: list[dict] = []
    for i, rn in enumerate(raw["nodes"]):
        kind = rn.get("kind")
        if kind not in ("panel", "text", "input", "button", "image", "icon"):
            continue
        try:
            bx = [int(round(float(v))) for v in rn.get("box") or []]
        except Exception:
            continue
        if len(bx) != 4 or bx[2] < 1 or bx[3] < 1:
            continue
        bx[0], bx[1] = max(0, bx[0]), max(0, bx[1])
        node: dict = {"_raw": i, "type": kind, "box": bx,
                      "parent_raw": rn.get("parent") if isinstance(rn.get("parent"), int) else -1}
        if kind == "panel":
            fill = _css_hex(rn.get("fill"))
            if fill:
                node["fill"] = fill
            border = _css_hex(rn.get("border"))
            if border:
                node["border"] = border
            if rn.get("radius"):
                node["radius"] = min(999, int(round(float(rn["radius"]))))
            if rn.get("shadow"):
                node["shadow"] = True
        elif kind == "text":
            text = re.sub(r"\s+", " ", str(rn.get("text") or "")).strip()
            if not text:
                continue
            node["text"] = text
            node["size"] = max(1, int(round(float(rn.get("size") or 12))))
            try:
                node["weight"] = int(float(rn.get("weight") or 400))
            except Exception:
                node["weight"] = 400
            node["color"] = _css_hex(rn.get("color")) or "#000000"
            align = str(rn.get("align") or "left").lower()
            node["align"] = {"start": "left", "end": "right"}.get(align, align if align in
                                  ("left", "right", "center", "justify") else "left")
        elif kind == "input":
            node["text"] = str(rn.get("text") or "")
            node["placeholder"] = str(rn.get("placeholder") or "")
            fill = _css_hex(rn.get("fill"))
            if fill:
                node["fill"] = fill
            if rn.get("radius"):
                node["radius"] = min(999, int(round(float(rn["radius"]))))
        elif kind == "button":
            node["text"] = re.sub(r"\s+", " ", str(rn.get("text") or "")).strip()
            fill = _css_hex(rn.get("fill"))
            if fill:
                node["fill"] = fill
            color = _css_hex(rn.get("color"))
            if color:
                node["color"] = color
            if rn.get("radius"):
                node["radius"] = min(999, int(round(float(rn["radius"]))))
        else:  # image / icon
            if rn.get("radius"):
                node["radius"] = min(999, int(round(float(rn["radius"]))))
        prelim.append(node)
    if not prelim:
        return None

    # Cap: keep every structural node first, then text in document order.
    if len(prelim) > MAX_UI_NODES:
        prio = [n for n in prelim if n["type"] != "text"] + [n for n in prelim if n["type"] == "text"]
        keep = {n["_raw"] for n in prio[:MAX_UI_NODES]}
        prelim = [n for n in prelim if n["_raw"] in keep]

    # Image/icon crops from the element screenshot (the element-clip PNG).
    shot = None
    try:
        with Image.open(io.BytesIO(png)) as im:
            shot = im.convert("RGBA").copy()
    except Exception:
        shot = None
    kept: list[dict] = []
    for n in prelim:
        if n["type"] in ("image", "icon"):
            if shot is None:
                continue
            x, y, w, h = n["box"]
            crop_box = (x, y, min(shot.width, x + w), min(shot.height, y + h))
            if crop_box[2] <= crop_box[0] or crop_box[3] <= crop_box[1]:
                continue
            n["_crop_img"] = shot.crop(crop_box)
        kept.append(n)
    if not kept:
        return None

    prefixes = {"panel": "p", "text": "t", "input": "i", "button": "b", "image": "m", "icon": "c"}
    counters: dict[str, int] = {}
    raw_to_id: dict[int, str] = {}
    for n in kept:
        counters[n["type"]] = counters.get(n["type"], 0) + 1
        nid = f"{prefixes[n['type']]}{counters[n['type']]}"
        n["id"] = nid
        raw_to_id[n["_raw"]] = nid
    by_raw = {n["_raw"]: n for n in prelim}

    def resolve_parent(n: dict) -> str | None:
        p = n["parent_raw"]
        seen = 0
        while p is not None and p >= 0 and p not in raw_to_id and seen <= len(by_raw):
            parent = by_raw.get(p)
            if parent is None:
                return None
            p = parent["parent_raw"]
            seen += 1
        return raw_to_id.get(p) if p is not None and p >= 0 else None

    nodes: list[dict] = []
    for n in kept:
        out: dict = {"id": n["id"], "type": n["type"], "box": n["box"]}
        for key in ("fill", "border", "radius", "shadow", "text", "placeholder", "size",
                    "weight", "color", "align"):
            if key in n:
                out[key] = n[key]
        if n["type"] in ("image", "icon"):
            path = assets / f"ui_{k}_{n['id']}.png"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                n["_crop_img"].save(path, "PNG")
                out["crop"] = f"{ASSET_DIR}/ui_{k}_{n['id']}.png"
            except Exception:
                continue
        out["parent"] = resolve_parent(n)
        nodes.append(out)
    if not nodes:
        return None

    bg = _css_hex(raw.get("rootBg"))
    if not bg:
        for n in nodes:
            if n["type"] == "panel" and n["box"][2] >= 0.85 * size[0] and n["box"][3] >= 0.85 * size[1]:
                bg = n.get("fill")
                break
    if not bg and shot is not None:
        try:  # dominant colour of the capture (the window interior), not a corner pixel
            small = shot.convert("RGB")
            small.thumbnail((128, 128))
            colors = small.getcolors(maxcolors=100000) or []
            if colors:
                _, rgb = max(colors)
                bg = _hex(rgb)
        except Exception:
            bg = None
    if not bg and shot is not None:
        try:
            px = shot.crop((0, 0, min(4, shot.width), min(4, shot.height)))
            vals = list(px.getdata())
            avg = tuple(sum(c[i] for c in vals) // max(1, len(vals)) for i in range(3))
            bg = _hex(avg)
        except Exception:
            bg = None
    bg = bg or "#ffffff"

    if nodes[0]["type"] == "panel" and nodes[0]["box"][2] >= 0.85 * size[0] \
            and nodes[0]["box"][3] >= 0.85 * size[1]:
        nodes[0]["role"] = "window"

    groups, focus = _dom_groups(nodes)
    font = str(raw.get("font") or "").strip() or "Inter"
    return {"schema": "keepframe.ui/1",
            "src": {"path": f"{ASSET_DIR}/ui_{k}.png", "w": size[0], "h": size[1], "source": "dom"},
            "bg": bg, "font": {"family": font, "scale": 1.0},
            "nodes": nodes, "groups": groups, "focus": focus}


# --- crawl steps ---------------------------------------------------------------

def _settle(page, note, timeout_s: int) -> None:
    for state, cap in (("load", 20), ("networkidle", 12)):
        try:
            page.wait_for_load_state(state, timeout=min(timeout_s * 1000, cap * 1000))
        except Exception:
            note(f"{state}_timeout", f"page did not reach {state} within {cap}s")


def _dismiss_cookies(page, note) -> None:
    try:
        n = int(page.evaluate(JS_COOKIES) or 0)
        if n:
            note("cookie_dismissed", f"clicked {n} consent button(s)")
            page.wait_for_timeout(250)
        # banners that ignore the click (or come back after scrolling) must not end up in product shots
        page.add_style_tag(content="[id*=cookie i],[class*=cookie i],[id*=consent i],[class*=consent i],"
                                   "[id*=onetrust i],[class*=onetrust i],[aria-label*=cookie i]{display:none!important}")
    except Exception as exc:
        note("cookie_dismiss_failed", str(exc)[:200])


def _scroll(page, note, height: int) -> None:
    try:
        total = int(page.evaluate("Math.min(Math.max(document.documentElement.scrollHeight || 0, "
                                  "document.body ? document.body.scrollHeight : 0), 24000)") or 0)
        y = 0
        for _ in range(24):
            y += max(400, int(height * 0.8))
            if y > total:
                break
            page.evaluate(f"window.scrollTo(0, {y})")
            page.wait_for_timeout(120)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(350)
    except Exception as exc:
        note("scroll_failed", str(exc)[:200])


def _shot_hero(page, product, assets, note, vw, vh) -> None:
    try:
        png = _page_png(page, animations="disabled")
        size = _save_png(png, assets / "hero.png") or (vw, vh)
        product["screenshots"].append({"path": f"{ASSET_DIR}/hero.png", "kind": "hero",
                                       "w": size[0], "h": size[1]})
        product["source"]["screenshots"] = "screenshot"
    except Exception as exc:
        note("hero_failed", str(exc)[:200])


def _shot_full(page, product, assets, note, vw) -> None:
    try:
        height = int(page.evaluate("Math.max(document.documentElement.scrollHeight || 0, "
                                   "document.body ? document.body.scrollHeight : 0)") or 0)
        height = max(1, min(height, FULL_CAP))
        try:
            png = page.screenshot(type="png", full_page=True, animations="disabled",
                                  clip={"x": 0, "y": 0, "width": vw, "height": height})
        except Exception:
            png = page.screenshot(type="png", full_page=True, animations="disabled")
        path = assets / "full.png"
        path.write_bytes(png)
        with Image.open(path) as im:
            if im.height > FULL_CAP:
                im.crop((0, 0, im.width, FULL_CAP)).save(path, "PNG")
            w, h = im.size
        product["screenshots"].append({"path": f"{ASSET_DIR}/full.png", "kind": "full", "w": w, "h": h})
    except Exception as exc:
        note("full_failed", str(exc)[:200])


def _seek_video(page, i: int) -> None:
    """Park a <video> at currentTime=1 and wait for its `seeked` event (capped)."""
    try:
        page.evaluate("""async (i) => {
            const el = document.querySelector('[data-kf-sec="' + i + '"]');
            if (!el || el.tagName !== 'VIDEO') return;
            try { el.pause(); } catch (e) {}
            if (!isFinite(el.duration) || el.duration <= 0) return;
            await new Promise(res => {
                const done = () => res();
                el.addEventListener('seeked', done, { once: true });
                setTimeout(done, 1200);
                try { el.currentTime = Math.min(1, el.duration); } catch (e) { done(); }
            });
        }""", i)
        page.wait_for_timeout(150)
    except Exception:
        pass


def _hero_ahash(assets: Path) -> int | None:
    try:
        bgr = cv2.imread(str(assets / "hero.png"), cv2.IMREAD_COLOR)
        return _ahash(bgr) if bgr is not None else None
    except Exception:
        return None


def _shot_ui(page, product, assets, note) -> None:
    try:
        cands = page.evaluate(JS_UI) or []
    except Exception as exc:
        note("ui_failed", str(exc)[:200])
        return
    picked = _pick_candidates(cands)
    if not picked:
        note("no_ui_candidates", "no product-UI boxes or large media found")
        return
    try:
        page.evaluate(JS_HIDE_FIXED)
    except Exception:
        pass
    shots, hidden = [], 0
    for c in picked:
        try:
            loc = page.locator(f'[data-kf-sec="{c["i"]}"]').first
            if not loc.is_visible(timeout=1000):
                hidden += 1
                continue
            if c["tag"] == "video":
                _seek_video(page, c["i"])
            png = loc.screenshot(type="png", animations="disabled", timeout=15000)
            info = _ui_metrics(png)
            if info["drop"]:
                note("ui_dropped", f'candidate {c["i"]} ({c["why"]}, {c["w"]}x{c["h"]}): {info["drop"]}')
                continue
            dom_raw = None
            if (c.get("source") or "media") == "dom":
                # ponytail: read the live DOM while the element is still on the page;
                # crops are cut from this screenshot, not re-shot per sub-element.
                try:
                    dom_raw = page.evaluate(JS_UI_SPEC, c["i"])
                except Exception as exc:
                    note("ui_spec_failed", f'candidate {c["i"]}: {str(exc)[:150]}')
            shots.append({"png": png, "y": c["y"], "source": c.get("source") or "media",
                          "dom_raw": dom_raw, **info})
        except Exception as exc:
            note("ui_capture_failed", f'candidate {c["i"]}: {str(exc)[:150]}')
    try:
        page.evaluate(JS_SHOW_FIXED)
    except Exception:
        pass
    if hidden:
        note("ui_skipped", f"{hidden} candidate(s) inside fixed/sticky overlays")

    kept, hero_h = [], _hero_ahash(assets)
    for s in sorted(shots, key=lambda s: -s["score"]):
        if any(_hamming(s["ahash"], k["ahash"]) <= 6 for k in kept):
            continue
        if hero_h is not None and _hamming(s["ahash"], hero_h) <= 6:
            continue   # the landing hero is not a product shot
        kept.append(s)
        if len(kept) >= MAX_UI:
            break
    kept.sort(key=lambda s: s["y"])
    for k, s in enumerate(kept, 1):
        size = _save_png(s["png"], assets / f"ui_{k}.png")
        if size:
            entry = {"path": f"{ASSET_DIR}/ui_{k}.png", "kind": "ui",
                     "w": size[0], "h": size[1], "ui_score": s["score"],
                     "source": s["source"]}
            if s["source"] == "dom" and s.get("dom_raw"):
                try:
                    spec = _dom_spec(s["dom_raw"], s["png"], assets, k, size)
                    if spec:
                        (assets / f"ui_{k}.json").write_text(
                            json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
                        entry["spec"] = f"{ASSET_DIR}/ui_{k}.json"
                    else:
                        note("ui_spec_failed", f"ui_{k}: DOM walk produced no nodes")
                except Exception as exc:
                    note("ui_spec_failed", f"ui_{k}: {str(exc)[:150]}")
            product["screenshots"].append(entry)
    if not kept:
        note("no_ui_kept", "every product-UI candidate was dropped by the UI-likeness check")


def _read_text(page, product, note, state) -> None:
    try:
        data = page.evaluate(JS_TEXT) or {}
    except Exception as exc:
        note("text_failed", str(exc)[:200])
        return
    if data.get("og_site"):
        product["name"] = data["og_site"]
        product["source"]["name"] = "meta"
    elif data.get("title"):
        product["name"] = _tidy_title(data["title"])
        product["source"]["name"] = "meta"
    for field, key, src in (("headline", "headline", "dom"), ("subheadline", "sub", "dom"),
                            ("description", "description", "meta")):
        value = _dedupe_text(data.get(key))
        if value:
            product[field] = value
            product["source"][field] = src
    cta = data.get("cta") or {}
    if cta.get("text"):
        product["cta"] = cta["text"]
        product["source"]["cta"] = "dom"
    state["cta_bg"] = _hex(_rgb(cta["bg"])) if _rgb(cta.get("bg")) else None
    features = [f for f in (data.get("features") or []) if f.get("title") and f.get("body")]
    if features:
        product["features"] = features
        product["source"]["features"] = "dom"


def _apply_styles(page, product, state, note) -> None:
    try:
        data = page.evaluate(JS_STYLES) or {}
    except Exception as exc:
        note("styles_failed", str(exc)[:200])
        return
    body = data.get("body") or {}
    bg = _rgb(body.get("bg"))
    fg = _rgb(body.get("fg"))
    if bg:
        product["colors"]["background"] = _hex(bg)
    if fg:
        product["colors"]["text"] = _hex(fg)
    link = _rgb((data.get("link") or {}).get("fg"))
    state["link"] = _hex(link) if link else None
    header = _rgb((data.get("header") or {}).get("bg"))
    state["header_bg"] = _hex(header) if header else None

    ranked = sorted(data.get("vars") or {}, key=lambda n: (0 if "primary" in n.lower() else
                                                          1 if "brand" in n.lower() else
                                                          2 if "accent" in n.lower() else 3))
    for name in ranked:
        if not re.search(r"primary|brand|accent", name, re.I):
            continue
        rgb = _rgb(data["vars"][name])
        if rgb and _hex(rgb) not in state["brand"]:
            state["brand"].append(_hex(rgb))

    fonts = data.get("fonts") or {}
    if fonts.get("heading"):
        product["fonts"]["heading"] = fonts["heading"]
    if fonts.get("body"):
        product["fonts"]["body"] = fonts["body"]
    if fonts.get("heading") or fonts.get("body"):
        product["source"]["fonts"] = "css"


def _logo(page, product, assets, note) -> None:
    try:
        info = page.evaluate(JS_LOGO, product["name"] or "") or {}
        path = assets / "logo.png"
        if info.get("kind") == "element":
            png = page.locator("[data-kf-logo]").first.screenshot(
                type="png", omit_background=True, animations="disabled", timeout=10000)
            path.write_bytes(png)
            product["logo"] = f"{ASSET_DIR}/logo.png"
            product["source"]["logo"] = "dom"
            return
        url = info.get("url")
        if not url:
            note("logo_missing", "no logo in header, icon link or og:image")
            return
        resp = page.context.request.get(url, timeout=15000)
        if not resp.ok:
            note("logo_fetch_failed", f"{resp.status} {url[:160]}")
            return
        body = resp.body()
        if body[:8] == b"\x89PNG\r\n\x1a\n":
            path.write_bytes(body)
        else:
            with Image.open(__import__("io").BytesIO(body)) as im:
                im.convert("RGBA").save(path, "PNG")
        try:
            with Image.open(path) as im:
                if min(im.size) < 32:
                    note("logo_small", f"header icon is only {im.size[0]}x{im.size[1]}")
        except Exception:
            pass
        product["logo"] = f"{ASSET_DIR}/logo.png"
        product["source"]["logo"] = "meta"
    except Exception as exc:
        note("logo_failed", str(exc)[:200])


def _mobile(browser, url, product, assets, note, timeout_s: int) -> None:
    ctx = None
    try:
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True)
        page = ctx.new_page()
        page.set_default_timeout(min(timeout_s * 1000, 15000))
        try:
            page.goto(url, wait_until="commit", timeout=min(timeout_s * 1000, 20000))
            page.wait_for_load_state("load", timeout=6000)
        except Exception:
            pass
        try:
            page.wait_for_load_state("networkidle", timeout=6000)
        except Exception:
            pass
        _dismiss_cookies(page, lambda code, text: None)
        png = _page_png(page, animations="disabled")
        size = _save_png(png, assets / "mobile.png")
        if size:
            product["screenshots"].append({"path": f"{ASSET_DIR}/mobile.png", "kind": "mobile",
                                           "w": size[0], "h": size[1]})
    except Exception as exc:
        note("mobile_failed", str(exc)[:200])
    finally:
        if ctx is not None:
            try:
                ctx.close()
            except Exception:
                pass


def _crawl(url: str, product: dict, assets: Path, note, state: dict, viewport, timeout_s: int) -> None:
    vw, vh = int(viewport[0]), int(viewport[1])
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--enable-gpu-rasterization", "--ignore-gpu-blocklist"])
        try:
            ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=1)
            page = ctx.new_page()
            page.set_default_timeout(min(timeout_s * 1000, 15000))
            try:
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=timeout_s * 1000)
                except Exception as exc:
                    note("goto_retry", f"{type(exc).__name__}: {str(exc)[:180]}")
                    page.close()
                    page = ctx.new_page()
                    page.set_default_timeout(min(timeout_s * 1000, 15000))
                    page.goto(url, wait_until="domcontentloaded", timeout=timeout_s * 1000)
            except Exception as exc:
                note("goto_failed", f"{type(exc).__name__}: {str(exc)[:180]}")
                raise
            _settle(page, note, timeout_s)
            _dismiss_cookies(page, note)
            _scroll(page, note, vh)
            _dismiss_cookies(page, note)
            _shot_hero(page, product, assets, note, vw, vh)
            _shot_full(page, product, assets, note, vw)
            _shot_ui(page, product, assets, note)
            _read_text(page, product, note, state)
            _apply_styles(page, product, state, note)
            _logo(page, product, assets, note)
            if product["screenshots"]:
                try:
                    product["palette"] = _palette(assets / "hero.png")
                    product["source"]["palette"] = "screenshot"
                except Exception as exc:
                    note("palette_failed", str(exc)[:200])
            _mobile(browser, url, product, assets, note, timeout_s)
        finally:
            try:
                browser.close()
            except Exception:
                pass


# --- final colour logic --------------------------------------------------------

def _finish_colors(product: dict, state: dict) -> None:
    colors = product["colors"]
    palette = [c for c in product["palette"] if _rgb(c)]
    brand = [c for c in state["brand"] if _rgb(c)]

    def sat(h: str) -> float:
        rgb = _rgb(h)
        return _sat(rgb) if rgb else 0.0

    def luma(h: str) -> float:
        rgb = _rgb(h)
        return (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255 if rgb else 0.5

    if not colors["background"]:
        colors["background"] = palette[0] if palette else None
    primary, origin = None, None
    cta = state["cta_bg"]
    bg_hex = product["colors"]["background"]
    # A CTA that is saturated, or that clearly contrasts with the page, is the brand colour:
    # black-on-white and white-on-black brands have no saturation but their CTA is still the accent.
    if cta and (sat(cta) >= 0.25 or (bg_hex and abs(luma(cta) - luma(bg_hex)) >= 0.35)):
        primary, origin = cta, "css"
    elif brand:
        primary, origin = brand[0], "css"
    elif palette:
        primary, origin = max(palette, key=sat), "screenshot"
    if primary and primary == bg_hex:
        primary = product["colors"]["text"] or next((h for h in palette if h != primary), None)
        origin = "css" if product["colors"]["text"] else origin
    if primary:
        colors["primary"] = primary
        if product["source"]["colors"] is None:
            product["source"]["colors"] = origin

    accent = next((b for b in brand if b not in (primary, colors["background"], colors["text"])), None)
    if not accent:
        accent = next((h for h in sorted(palette, key=sat, reverse=True)
                       if h not in (primary, colors["background"], colors["text"])), None)
    if accent:
        colors["accent"] = accent

    bg = _rgb(colors["background"] or "")
    if not colors["text"] and bg:
        colors["text"] = "#111111" if (0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]) > 140 else "#ffffff"


# --- public API ----------------------------------------------------------------

def ingest(url: str | None, prompt: str = "", out_dir: Path = Path("."),
           viewport: tuple[int, int] = (1920, 1080), timeout_s: int = 45) -> dict:
    """Extract product info from `url` (and/or `prompt`) into `out_dir`.

    Writes `out_dir/product.json` and `out_dir/assets/*`; returns the same dict.
    Never raises: failures land in `messages`, missing text falls back to `prompt`.
    """
    out_dir = Path(out_dir)
    assets = out_dir / ASSET_DIR
    assets.mkdir(parents=True, exist_ok=True)

    if url and "://" not in url:
        url = "https://" + url.lstrip("/")
    product = _blank(url)
    messages = product["messages"]

    def note(code: str, text: str = "") -> None:
        messages.append({"code": code, "text": str(text)[:400]})

    state = {"cta_bg": None, "brand": [], "colors_source": None, "link": None, "header_bg": None}

    if url:
        try:
            _crawl(url, product, assets, note, state, viewport, timeout_s)
        except Exception as exc:
            if not any(m["code"] == "goto_failed" for m in messages):
                note("crawl_failed", f"{type(exc).__name__}: {str(exc)[:180]}")

    fallback = _from_prompt(prompt)
    for field in ("name", "headline", "description"):
        if not product[field] and fallback.get(field):
            product[field] = fallback[field]
            product["source"][field] = "prompt"
    if not url:
        note("prompt_only", "no url: product text taken from the prompt")

    if not product["features"]:
        product["features"] = []
    _finish_colors(product, state)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "product.json").write_text(json.dumps(product, indent=2, ensure_ascii=False),
                                          encoding="utf-8")
    return product
