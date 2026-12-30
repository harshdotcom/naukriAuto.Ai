"""Find hiring posts in LinkedIn's post (content) search and read them.

LinkedIn changes its markup often, so the page script tries the known post containers first and
falls back to generic list items. Email addresses are taken from the whole card's text, so they
are found even when the finer selectors (author, headline) miss.
"""

from __future__ import annotations

import hashlib
import random
import re
from urllib.parse import urlencode, urlsplit, urlunsplit

from playwright.async_api import Page

from app.core.human import human_delay

SEARCH_BASE = "https://www.linkedin.com/search/results/content/"

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# "jobs [at] acme [dot] com", "jobs(at)acme.com", "jobs at acme dot com" is too ambiguous to undo safely.
_AT_RE = re.compile(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", re.IGNORECASE)
_DOT_RE = re.compile(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", re.IGNORECASE)
_NOT_EMAIL_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")


def build_search_url(keywords: str, date_posted: str) -> str:
    query = {
        "keywords": keywords,
        "datePosted": f'"{date_posted}"',
        "sortBy": '"date_posted"',
        "origin": "FACETED_SEARCH",
    }
    return f"{SEARCH_BASE}?{urlencode(query)}"


def extract_emails(text: str) -> list[str]:
    """Email addresses in a post, de-obfuscating "[at]" / "(dot)", lower-cased, in order of appearance."""
    cleaned = _DOT_RE.sub(".", _AT_RE.sub("@", text or ""))
    found: list[str] = []
    for match in _EMAIL_RE.findall(cleaned):
        email = match.strip(".").lower()
        if email.endswith(_NOT_EMAIL_SUFFIXES) or email in found:
            continue
        found.append(email)
    return found


def post_key(urn: str, text: str) -> str:
    if urn:
        return urn
    normalized = " ".join((text or "").lower().split())[:600]
    return "text:" + hashlib.md5(normalized.encode("utf-8")).hexdigest()


def post_url(urn: str) -> str:
    return f"https://www.linkedin.com/feed/update/{urn}/" if urn.startswith("urn:li:") else ""


def _clean_profile_url(url: str) -> str:
    if not url:
        return ""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme or "https", parts.netloc or "www.linkedin.com", parts.path.rstrip("/"), "", ""))


# Clicks every collapsed "…more" toggle so the full post text (and its email) is on the page.
_EXPAND_JS = r"""
() => {
  const isMore = (el) => {
    const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
    const label = (el.getAttribute('aria-label') || '').toLowerCase();
    // "…more" / "see more" only: a bare "More" is usually a menu, not a text toggle.
    return /^(…|\.\.\.)\s*more$|^see more$/.test(t) || label.includes('see more');
  };
  let clicked = 0;
  const candidates = document.querySelectorAll(
    'button.feed-shared-inline-show-more-text__see-more-less-toggle, main button, main [role="button"]'
  );
  for (const el of candidates) {
    if (el.getAttribute('aria-expanded') === 'true' || el.dataset.autoaiExpanded) continue;
    if (!isMore(el)) continue;
    el.dataset.autoaiExpanded = '1';
    try { el.click(); clicked++; } catch (e) {}
  }
  return clicked;
}
"""

_EXTRACT_JS = r"""
() => {
  const text = (el) => (el ? (el.innerText || el.textContent || '') : '').replace(/[ \t]+/g, ' ').trim();
  const firstText = (root, selectors) => {
    for (const sel of selectors) {
      const el = root.querySelector(sel);
      const t = text(el);
      if (t) return t.split('\n')[0].trim();
    }
    return '';
  };
  const URN_ATTRS = ['data-urn', 'data-id', 'data-chameleon-result-urn'];
  let cards = Array.from(document.querySelectorAll(
    URN_ATTRS.map((a) => `[${a}^="urn:li:activity:"]`).join(', ')
  ));
  if (!cards.length) cards = Array.from(document.querySelectorAll('div.feed-shared-update-v2, li.reusable-search__result-container'));
  if (!cards.length) {
    cards = Array.from(document.querySelectorAll('main [role="listitem"], main li'))
      .filter((el) => text(el).length > 120);
  }
  // Keep only the outermost match, so a post nested inside another card isn't read twice.
  cards = cards.filter((el) => !cards.some((other) => other !== el && other.contains(el)));

  return cards.map((card) => {
    let urn = '';
    for (const a of URN_ATTRS) {
      const v = card.getAttribute(a) || '';
      if (v.startsWith('urn:li:activity:')) { urn = v; break; }
    }
    if (!urn) {
      const m = (card.innerHTML || '').match(/urn:li:(?:activity|share|ugcPost):\d+/);
      if (m) urn = m[0];
    }
    const authorLink = card.querySelector(
      'a.update-components-actor__meta-link, a.update-components-actor__image, a[href*="/in/"], a[href*="/company/"]'
    );
    return {
      urn,
      author_name: firstText(card, [
        '.update-components-actor__title span[aria-hidden="true"]',
        '.update-components-actor__name span[aria-hidden="true"]',
        '.update-components-actor__title',
        '.update-components-actor__name',
      ]),
      author_headline: firstText(card, [
        '.update-components-actor__description span[aria-hidden="true"]',
        '.update-components-actor__description',
      ]),
      author_url: authorLink ? authorLink.href : '',
      body: text(card.querySelector(
        '.update-components-text, .feed-shared-inline-show-more-text, .feed-shared-update-v2__description'
      )),
      full_text: text(card),
    };
  });
}
"""


async def expand_posts(page: Page) -> int:
    try:
        clicked = await page.evaluate(_EXPAND_JS)
    except Exception:
        return 0
    if clicked:
        await human_delay(0.6, 1.2)
    return int(clicked or 0)


async def read_visible_posts(page: Page) -> list[dict]:
    """Every post card currently on the page, normalised. Cards without any text are dropped."""
    try:
        raw = await page.evaluate(_EXTRACT_JS)
    except Exception as e:
        print(f"⚠️ LinkedIn Posts: Could not read posts on this page ({e}).")
        return []
    posts = []
    for item in raw or []:
        full_text = (item.get("full_text") or "").strip()
        body = (item.get("body") or "").strip() or full_text
        if not full_text:
            continue
        urn = (item.get("urn") or "").strip()
        posts.append({
            "post_key": post_key(urn, body),
            "post_url": post_url(urn),
            "author_name": (item.get("author_name") or "").strip()[:200],
            "author_headline": (item.get("author_headline") or "").strip()[:300],
            "author_url": _clean_profile_url(item.get("author_url") or ""),
            "post_text": body[:8000],
            "full_text": full_text[:10000],
            "emails": extract_emails(full_text),
        })
    return posts


async def scroll_for_more(page: Page) -> None:
    """Scroll like a reader, and press LinkedIn's "Show more results" button when it appears."""
    try:
        await page.mouse.move(random.randint(500, 800), random.randint(300, 600), steps=8)
        for _ in range(random.randint(2, 4)):
            await page.mouse.wheel(0, random.randint(500, 900))
            await human_delay(0.4, 0.9)
    except Exception:
        await page.evaluate("() => window.scrollBy(0, window.innerHeight * 0.9)")
    try:
        more = page.locator("button:has-text('Show more results'):visible")
        if await more.count() > 0:
            await more.first.click(timeout=3000)
    except Exception:
        pass
    await human_delay(1.8, 3.4)
