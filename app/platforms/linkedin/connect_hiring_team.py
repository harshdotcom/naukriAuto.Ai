import re
from urllib.parse import urljoin, urlparse, urlunparse

from app.core.human import human_delay, human_typing

HIRING_TEAM_MARKER = (
    "h2:has-text('hiring team'), "
    "h3:has-text('hiring team'), "
    "h2:has-text('People you can reach out to'), "
    "p:has-text('Meet the hiring team'), "
    ".hirer-card__hirer-information"
)
PROFILE_TOP_CARD = "main section:has(h1)"


def _clean_linkedin_url(url: str) -> str:
    parsed = urlparse(url)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", "", ""))


def _clean_profile_name(raw_name: str) -> str:
    if not raw_name:
        return ""
    name = raw_name.strip()
    name = re.sub(r"^View\s+", "", name, flags=re.IGNORECASE)
    name = re.sub(r"['\u2019]s verified profile graphic$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"['\u2019]s profile graphic$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"['\u2019]s profile$", "", name, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", name).strip()


async def _safe_inner_text(locator, fallback: str = "") -> str:
    try:
        if await locator.count() > 0:
            return " ".join((await locator.first.inner_text(timeout=2000)).split())
    except Exception:
        pass
    return fallback


async def get_current_job_context(page) -> dict:
    # Works on BOTH classic LinkedIn UI and new 2026 AI search UI (/jobs/search-results/)
    title = await _safe_inner_text(
        page.locator(
            "a[href*='/jobs/view/']:visible, "
            ".job-details-jobs-unified-top-card__job-title, "
            ".jobs-unified-top-card__job-title, "
            "h1:visible"
        ),
        "Unknown",
    )
    company = await _safe_inner_text(
        page.locator(
            "a[aria-label^='Company, ']:visible, "
            ".job-details-jobs-unified-top-card__company-name a, "
            ".job-details-jobs-unified-top-card__company-name, "
            ".jobs-unified-top-card__company-name a, "
            ".jobs-unified-top-card__company-name"
        ),
        "Unknown",
    )
    location = await _safe_inner_text(
        page.locator(
            ".job-details-jobs-unified-top-card__tertiary-description-container span.tvm__text, "
            ".job-details-jobs-unified-top-card__bullet, "
            ".jobs-unified-top-card__bullet"
        ),
        "",
    )
    if not location:
        try:
            top_meta = await page.evaluate(
                """() => {
                    const comp = document.querySelector('a[aria-label^="Company, "]');
                    const card = comp ? comp.closest('div')?.parentElement?.parentElement : null;
                    if (!card) return '';
                    const txt = (card.innerText || '').replace(/\\s+/g, ' ').trim();
                    return txt;
                }"""
            )
            if top_meta and "·" in top_meta:
                before_dot = top_meta.split("·", 1)[0].strip()
                if title != "Unknown" and title in before_dot:
                    location = before_dot.split(title, 1)[1].strip()
        except Exception:
            pass

    jd = ""
    try:
        jd_loc = page.locator("#job-details, .jobs-description__content, .jobs-description-content__text").first
        if await jd_loc.count() > 0:
            jd = (await jd_loc.inner_text(timeout=2500)).strip()
        else:
            jd = await page.evaluate(
                """() => {
                    const h2 = Array.from(document.querySelectorAll('h2')).find(el => (el.innerText || '').trim().toLowerCase() === 'about the job');
                    const container = h2 ? h2.closest('div')?.parentElement : null;
                    return container ? (container.innerText || '').trim() : '';
                }"""
            )
    except Exception:
        pass

    job_url = page.url
    job_id = ""
    m = re.search(r"currentJobId=(\d+)", job_url) or re.search(r"/jobs/view/(\d+)", job_url)
    if m:
        job_id = m.group(1)
        job_url = f"https://www.linkedin.com/jobs/view/{job_id}"
    else:
        try:
            view_href = await page.locator("a[href*='/jobs/view/']").first.get_attribute("href")
            if view_href:
                m2 = re.search(r"/jobs/view/(\d+)", view_href)
                if m2:
                    job_id = m2.group(1)
                    job_url = f"https://www.linkedin.com/jobs/view/{job_id}"
        except Exception:
            pass

    return {
        "job_id": job_id,
        "title": title,
        "company": company,
        "location": location,
        "url": job_url,
        "job_description": (jd or "")[:8000],
    }


async def extract_hiring_team_members(page) -> list[dict]:
    """Scroll the job details pane and extract all hiring team / referral contacts with /in/ profile URLs."""
    marker = page.locator(HIRING_TEAM_MARKER).first
    try:
        await marker.wait_for(state="attached", timeout=2000)
    except Exception:
        pass

    found = False
    if await marker.count() > 0:
        try:
            await marker.scroll_into_view_if_needed(timeout=1500)
            found = True
        except Exception:
            pass

    if not found:
        details_panes = page.locator(
            ".jobs-search__job-details--container:visible, "
            ".jobs-details__main-content:visible, "
            ".scaffold-layout__detail:visible"
        )
        for _ in range(5):
            for idx in range(await details_panes.count()):
                try:
                    await details_panes.nth(idx).evaluate("(el) => el.scrollBy(0, 650)")
                except Exception:
                    pass
            await human_delay(0.3, 0.6)
            if await marker.count() > 0:
                try:
                    await marker.scroll_into_view_if_needed(timeout=1500)
                    found = True
                    break
                except Exception:
                    pass

    if not found:
        return []

    # Works for both classic "Meet the hiring team" and 2026 "People you can reach out to"
    section = marker.locator(
        "xpath=ancestor-or-self::*[(self::section or self::div) and .//a[contains(@href, '/in/')]][1]"
    ).first
    if await section.count() == 0:
        section = page.locator(
            "div:has(> p:has-text('Meet the hiring team')):has(a[href*='/in/']), "
            "section:has-text('hiring team'):has(a[href*='/in/']), "
            "section:has-text('People you can reach out to'):has(a[href*='/in/'])"
        ).first
    if await section.count() == 0:
        return []

    raw_members = await section.evaluate(
        """(root) => {
            const links = Array.from(root.querySelectorAll('a[href*="/in/"]'));
            const byPath = new Map();
            const cleanName = (s) => (s || '')
                .replace(/^View\\s+/i, '')
                .replace(/Verified Profile/gi, '')
                .replace(/['’]s (verified )?profile( graphic)?$/i, '')
                .replace(/[•·]\\s*(1st|2nd|3rd\\+?)/gi, '')
                .replace(/\\b(1st|2nd|3rd\\+?)\\b/g, '')
                .replace(/\\s+/g, ' ')
                .trim();

            for (const a of links) {
                const href = a.getAttribute('href') || '';
                if (!href.includes('/in/')) continue;
                let abs = href;
                try { abs = new URL(href, location.origin).href; } catch {}
                const u = new URL(abs);
                const cleanUrl = `${u.origin}${u.pathname.replace(/\\/+$/, '')}`;
                const card = a.closest('li, [role="listitem"], div') || a.parentElement;
                const cardLines = (card ? (card.innerText || '') : (a.innerText || ''))
                    .split('\\n')
                    .map(l => l.trim())
                    .filter(l => l && !/^(message|connect|follow|show all|see all)$/i.test(l));

                const rawAria = a.getAttribute('aria-label') || '';
                const nameFromAria = cleanName(rawAria);
                const nameFromLine = cardLines.length ? cleanName(cardLines[0]) : '';
                const name = nameFromLine || nameFromAria || '';

                // Extract role/connection info from remaining lines
                let role = '';
                if (cardLines.length > 1) {
                    role = cardLines.slice(1, 3)
                        .map(l => l.replace(/\\s+/g, ' ').trim())
                        .filter(Boolean)
                        .join(' · ');
                }
                if (!role && /2nd|3rd|1st/.test(rawAria)) {
                    const dm = rawAria.match(/(1st|2nd|3rd\\+?)/);
                    if (dm) role = `${dm[1]} connection`;
                }

                const existing = byPath.get(cleanUrl);
                if (!existing) {
                    byPath.set(cleanUrl, { name: name || 'Hiring Contact', role, profile_url: cleanUrl });
                } else {
                    const betterName = (name && (existing.name === 'Hiring Contact' || (name.length > 2 && name.length < existing.name.length)))
                        ? name : existing.name;
                    const betterRole = existing.role || role;
                    byPath.set(cleanUrl, { name: betterName, role: betterRole, profile_url: cleanUrl });
                }
            }
            return Array.from(byPath.values()).slice(0, 8);
        }"""
    )

    return raw_members or []


async def _click_first(locator, timeout: int = 4000) -> bool:
    try:
        await locator.first.wait_for(state="visible", timeout=timeout)
        await human_delay(0.8, 1.5)
        await locator.first.click()
        return True
    except Exception:
        return False


async def send_connection_requests(
    page,
    members: list[dict],
    job_title: str,
    company: str,
    note_template: str,
) -> list[dict]:
    """Optionally send connection requests to extracted hiring team members.

    Reuses a single tab across all members in the batch instead of opening/closing
    a new foreground tab for each person (prevents macOS Space/display switching).
    """
    results = []
    if not members:
        return results

    profile_page = await page.context.new_page()
    try:
        for member in members:
            name = member["name"]
            first_name = name.split()[0] if name else "there"
            profile_url = member["profile_url"]
            note = note_template.format(name=first_name, job_title=job_title, company=company)[:300]

            status = "Not sent"
            try:
                await profile_page.goto(profile_url, wait_until="domcontentloaded", timeout=60000)
                await human_delay(2.5, 4.0)

                if await profile_page.locator(f"{PROFILE_TOP_CARD} button:has-text('Pending'):visible").count() > 0:
                    status = "Pending"
                elif await profile_page.locator(f"{PROFILE_TOP_CARD} span:has-text('1st'):visible").count() > 0:
                    status = "Already connected"
                else:
                    direct_connect = profile_page.locator(
                        f"{PROFILE_TOP_CARD} button[aria-label*='Invite' i][aria-label*='connect' i]:visible, "
                        f"{PROFILE_TOP_CARD} button:has-text('Connect'):visible"
                    )
                    clicked = await _click_first(direct_connect, timeout=4000)
                    if not clicked:
                        more_btn = profile_page.locator(
                            f"{PROFILE_TOP_CARD} button[aria-label*='More actions' i]:visible, "
                            f"{PROFILE_TOP_CARD} button:has-text('More'):visible"
                        )
                        if await _click_first(more_btn, timeout=3500):
                            await human_delay(0.8, 1.5)
                            menu_connect = profile_page.locator(
                                "[role='menuitem']:has-text('Connect'):visible, "
                                "[role='menu'] a[href*='custom-invite']:visible"
                            )
                            clicked = await _click_first(menu_connect, timeout=3500)

                    if clicked:
                        if note:
                            try:
                                add_note = profile_page.locator("button:has-text('Add a note'):visible").first
                                await add_note.wait_for(state="visible", timeout=3500)
                                await add_note.click()
                                box = profile_page.locator("textarea#custom-message:visible, div.artdeco-modal textarea:visible").first
                                await box.wait_for(state="visible", timeout=4000)
                                await box.click()
                                await human_typing(box, note)
                            except Exception:
                                pass
                        send_btn = profile_page.locator(
                            "button:text-is('Send invitation'):visible, "
                            "button:text-is('Send now'):visible, "
                            "button:text-is('Send without a note'):visible, "
                            "button[aria-label='Send now']:visible"
                        )
                        status = "Sent" if await _click_first(send_btn, timeout=5000) else "Could not send"
                    else:
                        status = "Connect button not found"
                print(f"🤝 LinkedIn AutoAI: Hiring team '{name}' -> {status}")
            except Exception as e:
                status = f"Error: {e}"
                print(f"⚠️ LinkedIn AutoAI: Could not connect with {name}: {e}")
            finally:
                results.append({**member, "status": status})
                await human_delay(1, 2)
    finally:
        try:
            await profile_page.close()
        except Exception:
            pass
    return results
