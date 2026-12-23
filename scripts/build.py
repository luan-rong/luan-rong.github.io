#!/usr/bin/env python3
"""Build a completely static, GitHub Pages-compatible academic homepage.

The only third-party dependency is Pillow (photo and portrait previews).
From the repository root:
    python scripts/build.py
    python scripts/build.py --base /my-repo/   # GitHub project Pages
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from bibliography import load_publications, safe_url
from photography import collect_photos, render_photo_variants

ROOT = Path(__file__).resolve().parent.parent
ALPHA_NOTE = "Papers marked (α-β) list authors in alphabetical order by surname."
# Why mathematicians list authors alphabetically: the AMS statement on joint research.
ALPHA_WHY_URL = "https://www.ams.org/learning-careers/leaders/CultureStatement04.pdf"
CATEGORIES = ("Journal", "Conference", "Preprint", "Other")
CATEGORY_LABELS = {"Journal": "Journals", "Conference": "Conferences", "Preprint": "Preprints", "Other": "Other"}
NAV = [("Home", "", "home"), ("Publications", "publications/", "publications"),
       ("Services", "services/", "services"), ("Photography", "photography/", "photography")]
WEB_IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
# "(SODA)", "(EC '26)" or "(SODA 2027)" inside a longer venue or service name.
ACRONYM_IN_PARENS = re.compile(r"\(\s*([A-Z][A-Za-z0-9&+-]{1,11})(?:[\s'’]+(?:\d{2}|\d{4}))?\s*\)")
BARE_ACRONYM = re.compile(r"[A-Z][A-Za-z0-9&+-]{1,11}")


def h(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def get_json(name: str):
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


def href(url: str) -> str:
    return h(safe_url(url))


def external_attrs(url: str) -> str:
    return ' target="_blank" rel="noopener noreferrer"' if url.startswith(("http://", "https://")) else ""


ICONS = {
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3.5 6.5 8.5 6.5 8.5-6.5"/>',
    "github": '<path d="M9 19c-5 1.5-5-2.5-7-3m14 6v-3.9a3.4 3.4 0 0 0-.9-2.6c3-.3 6.2-1.4 6.2-6.8a5.3 5.3 0 0 0-1.4-3.7 4.9 4.9 0 0 0-.1-3.7S17.7 1 16 3a13.6 13.6 0 0 0-8 0C6.3 1 4.2 1.3 4.2 1.3a4.9 4.9 0 0 0-.1 3.7 5.3 5.3 0 0 0-1.4 3.7c0 5.4 3.2 6.5 6.2 6.8A3.4 3.4 0 0 0 8 18.1V22"/>',
    "scholar": '<path d="m2 9 10-6 10 6-10 6z"/><path d="M6 11.5V17c2 3 10 3 12 0v-5.5M22 9v6"/>',
    "file": '<path d="M6 2h9l5 5v15H6z"/><path d="M14.5 2v5.5H20M9.5 13h7M9.5 17h7"/>',
    "arrow": '<path d="M4 12h16m-6-6 6 6-6 6"/>',
    "external": '<path d="M7 17 17 7M8.5 7H17v8.5"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
    "camera": '<path d="M3.5 8.5h3.3L8.6 6h6.8l1.8 2.5h3.3v10.5h-17z"/><circle cx="12" cy="13.5" r="3.3"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "prev": '<path d="m15 5-7 7 7 7"/>',
    "next": '<path d="m9 5 7 7-7 7"/>',
    "zoom": '<path d="M14 4h6v6M10 20H4v-6M20 4l-6.5 6.5M4 20l6.5-6.5"/>',
    "review": '<path d="M6 2h9l5 5v15H6z"/><path d="M14.5 2v5.5H20M9 14.5l2.3 2.3L16 12"/>',
    "volunteer": '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-5.6 6-5.6s6 2.3 6 5.6M15.5 5a3.2 3.2 0 0 1 0 6.2M17.6 14.6c2 .7 3.4 2.6 3.4 5.4"/>',
    "shuffle": '<path d="M3 7h3.2c1.6 0 2.6.6 3.5 2l4.6 6.9c.9 1.4 1.9 2.1 3.5 2.1H21M3 17h3.2c1.6 0 2.6-.6 3.5-2M14.3 9c.9-1.4 1.9-2 3.5-2H21M18 4l3 3-3 3M18 15l3 3-3 3"/>',
}


def inline_icon(name: str) -> str:
    if name == "zhihu":
        return '<span class="icon icon-zhihu" aria-hidden="true">知</span>'
    return ('<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" '
            'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
            + ICONS.get(name, ICONS["external"]) + '</svg>')


def brand_icon_path(profile: dict) -> str:
    """The small rounded-square picture beside the name in the header: a file under public/, or ''."""
    icon = str(profile.get("brand_icon") or "").strip().lstrip("/")
    return icon if icon and (ROOT / "public" / icon).is_file() else ""


def nav_header(profile: dict, base: str, active: str) -> str:
    items = []
    for label, path, key in NAV:
        state = ' class="nav-link is-active" aria-current="page"' if key == active else ' class="nav-link"'
        items.append(f'<a href="{h(base + path)}"{state}>{h(label)}</a>')
    icon = brand_icon_path(profile)
    brand_class = "brand brand--icon" if icon else "brand"
    icon_html = f'<img class="brand-icon" src="{h(base + icon)}" alt="" width="48" height="48" />' if icon else ""
    return f'''<header class="site-header">
      <div class="container header-inner">
        <a class="{brand_class}" href="{h(base)}" aria-label="{h(profile['name_short'])}, home">{icon_html}<span class="brand-name">{h(profile['name_short'])}</span></a>
        <nav class="nav" aria-label="Main navigation">{"".join(items)}</nav>
      </div>
    </header>'''


def cv_url(profile: dict, base: str) -> str:
    """A CV may be a file under public/ (e.g. assets/cv.pdf) or an https:// link."""
    cv = str(profile.get("cv") or "").strip()
    if not cv:
        return ""
    if safe_url(cv):
        return safe_url(cv)
    local = cv.lstrip("/")
    return base + local if (ROOT / "public" / local).is_file() else ""


def profile_links(profile: dict, base: str) -> list[dict]:
    links = []
    for link in profile.get("social_links", []):
        url = safe_url(link.get("url", ""))
        label = str(link.get("label", "")).strip()
        if url and label:
            links.append({"label": label, "url": url, "icon": link.get("icon", "external")})
    cv = cv_url(profile, base)
    if cv:
        links.append({"label": "CV", "url": cv, "icon": "file"})
    return links


def page_footer(profile: dict, base: str) -> str:
    links = "".join(f'<a href="{h(link["url"])}"{external_attrs(link["url"])}>{h(link["label"])}</a>'
                    for link in profile_links(profile, base))
    nav = f'<nav class="footer-links" aria-label="Contact and profiles">{links}</nav>' if links else ""
    return f'''<footer class="site-footer"><div class="container footer-inner">
      <p class="footer-copy">© {datetime.now().year} {h(profile['name'])}</p>
      {nav}
      <a class="footer-top" href="#top">Back to top <span aria-hidden="true">↑</span></a>
    </div></footer>'''


def bio_html(profile: dict) -> str:
    parts = []
    for segment in profile.get("bio", []):
        text = h(segment.get("text", ""))
        url = safe_url(segment.get("url", ""))
        parts.append(f'<a href="{href(url)}"{external_attrs(url)}>{text}</a>' if url else text)
    return "".join(parts)


def venue_abbr(pub: dict) -> str:
    """Short venue label for the badge: an explicit BibTeX abbr, arXiv, or an acronym found in the venue."""
    explicit = str(pub.get("abbr") or "").strip()
    if explicit:
        return explicit
    if pub.get("category") == "Preprint" and pub.get("arxiv_id"):
        return "arXiv"
    venue = str(pub.get("venue") or "")
    match = ACRONYM_IN_PARENS.search(venue)
    if match:
        return match.group(1)
    bare = re.sub(r"[\s'’]*(?:19|20)\d{2}$", "", venue).strip()
    if BARE_ACRONYM.fullmatch(bare) and sum(char.isupper() for char in bare) >= 2:
        return bare
    return pub.get("category") or "Paper"


def short_name(name: str) -> str:
    match = ACRONYM_IN_PARENS.search(name)
    return match.group(1) if match else name


def paper_entry(pub: dict, self_name: str, full: bool = False) -> str:
    category = pub["category"]
    links = [link for link in pub["links"] if safe_url(link.get("url", ""))]
    first_link = safe_url(links[0]["url"]) if links else ""
    title = (f'<a href="{h(first_link)}"{external_attrs(first_link)}>{h(pub["title"])}</a>'
             if first_link else h(pub["title"]))
    equal_contributors = pub.get("equal_contributors", [])
    author_labels = []
    for name in filter(None, pub["authors"].split(", ")):
        label = h(name)
        if name == self_name:
            label = f'<strong class="author-self">{label}</strong>'
        if name in equal_contributors:
            label += '<sup aria-hidden="true">*</sup><span class="sr-only"> (equal contribution)</span>'
        author_labels.append(label)
    authors = ", ".join(author_labels)
    if authors and pub.get("alphabetical_authors"):
        authors = '<span class="author-order" title="Authors listed alphabetically by surname">(α-β)</span> ' + authors
    venue = h(pub["venue"])
    year = str(pub.get("year") or "")
    if year and year not in pub["venue"]:
        venue += f' <span class="paper-date">· {h(pub["date_label"])}</span>'
    if pub.get("status"):
        venue += f' <span class="paper-status">· {h(pub["status"])}</span>'
    highlight = f'<p class="paper-highlight">{h(pub["highlight"])}</p>' if pub.get("highlight") else ""
    abstract = (f'<details class="paper-abstract"><summary>Abstract</summary><p>{h(pub["abstract"])}</p></details>'
                if full and pub.get("abstract") else "")
    buttons = "".join(f'<a class="paper-link" href="{href(link["url"])}"{external_attrs(link["url"])}>{h(link["label"])}</a>'
                      for link in links)
    abbr = venue_abbr(pub)
    searchable = " ".join(str(pub.get(key, "")) for key in ("title", "authors", "venue", "year", "category", "status"))
    return f'''<article class="paper" data-category="{h(category)}" data-search="{h((searchable + " " + abbr).lower())}">
      <span class="paper-badge paper-badge--{h(category.lower())}" aria-hidden="true">{h(abbr)}</span>
      <div class="paper-body">
        <h3 class="paper-title">{title}</h3>
        {f'<p class="paper-authors">{authors}</p>' if authors else ''}
        <p class="paper-venue">{venue}</p>
        {highlight}{abstract}{f'<div class="paper-links">{buttons}</div>' if buttons else ''}
      </div>
    </article>'''


def authorship_notes_html(pubs: list[dict]) -> str:
    notes = []
    if any(pub.get("alphabetical_authors") for pub in pubs):
        notes.append(
            f'{h(ALPHA_NOTE)} <a class="why-link" href="{h(ALPHA_WHY_URL)}"{external_attrs(ALPHA_WHY_URL)}>'
            f'Why?<span class="sr-only"> (AMS statement, PDF)</span>{inline_icon("external")}</a>'
        )
    if any(pub.get("equal_contributors") for pub in pubs):
        notes.append('<span aria-hidden="true">*</span> Authors marked with an asterisk contributed equally.')
    return "<br>".join(notes)


def home_papers(pubs: list[dict], limit: int = 3) -> list[dict]:
    """Newest featured papers first; top up with the newest other papers."""
    chosen = [p for p in pubs if p["featured"]][:limit]
    chosen += [p for p in pubs if p not in chosen][:limit - len(chosen)]
    return sorted(chosen, key=lambda p: p["sort_key"], reverse=True)


def service_summary(services: dict, base: str) -> str:
    rows = []
    for key, label in (("peer_review", "Peer Review"), ("student_volunteers", "Student Volunteer")):
        entries = []
        for item in services.get(key) or []:
            text = h(" ".join(part for part in (short_name(str(item.get("name", ""))), str(item.get("years", ""))) if part))
            url = safe_url(item.get("url", ""))
            entries.append(f'<a href="{h(url)}"{external_attrs(url)}>{text}</a>' if url else text)
        if entries:
            rows.append(f'<div class="service-row"><dt>{h(label)}</dt><dd>{", ".join(entries)}</dd></div>')
    if not rows:
        return ""
    return f'''<section class="section container" aria-labelledby="service-title">
      <div class="section-head">
        <h2 id="service-title">Academic service</h2>
        <a class="more-link" href="{h(base)}services/">Details {inline_icon('arrow')}</a>
      </div>
      <dl class="service-summary">{"".join(rows)}</dl>
    </section>'''


def home_page(profile: dict, pubs: list[dict], base: str, services: dict | None = None) -> str:
    papers = home_papers(pubs)
    entries = "".join(paper_entry(pub, profile["name"]) for pub in papers)
    heading = "Publications" if len(papers) == len(pubs) else "Selected publications"
    notes = authorship_notes_html(papers)
    avatar = base + str(profile.get("avatar") or "assets/avatar-placeholder.svg").lstrip("/")
    affiliation = "".join(f"<span>{h(part)}</span>" for part in (profile.get("department"), profile.get("affiliation")) if part)
    tags = "".join(f"<li>{h(tag)}</li>" for tag in profile.get("research_tags", []))
    interests = (f'<div class="intro-interests"><h2 class="intro-label">Research interests</h2>'
                 f'<ul class="interest-list" role="list">{tags}</ul></div>') if tags else ""
    buttons = "".join(f'<li><a class="button" href="{h(link["url"])}"{external_attrs(link["url"])}>'
                      f'{inline_icon(link["icon"])}<span>{h(link["label"])}</span></a></li>'
                      for link in profile_links(profile, base))
    return f'''<section class="intro" aria-labelledby="intro-title">
      <div class="intro-scene" aria-hidden="true"><img src="{h(base)}assets/window-watercolor.webp" alt="" fetchpriority="high" /></div>
      <div class="intro-copy">
        <div class="intro-id">
          <img class="portrait" src="{h(avatar)}" alt="Portrait of {h(profile['name'])}" width="128" height="128" />
          <div class="intro-name">
            <h1 id="intro-title">{h(profile['name'])}</h1>
            <p class="intro-role">{h(profile.get('role') or 'Researcher')}</p>
            {f'<p class="intro-affiliation">{affiliation}</p>' if affiliation else ''}
          </div>
        </div>
        <p class="intro-bio">{bio_html(profile)}</p>
        {interests}
        {f'<ul class="intro-links" role="list">{buttons}</ul>' if buttons else ''}
      </div>
    </section>
    <section class="section container" aria-labelledby="papers-title">
      <div class="section-head">
        <h2 id="papers-title">{heading}</h2>
        <a class="more-link" href="{h(base)}publications/">All publications {inline_icon('arrow')}</a>
      </div>
      {f'<p class="section-note">{notes}</p>' if notes else ''}
      {f'<div class="paper-list">{entries}</div>' if entries else '<p class="empty-state">Add a .bib or .ris file in data/publications/ to show papers here.</p>'}
    </section>
    {service_summary(services, base) if services else ''}
    <section class="container home-aside" aria-label="Outside research">
      <p>{inline_icon('camera')}<span>Outside research, I enjoy <a href="{h(base)}photography/">photography</a>.</span></p>
    </section>'''


def page_head(title: str, intro: str = "", kicker: str = "", action: str = "", title_id: str = "page-title",
              intro_html: str = "") -> str:
    """intro is plain text; intro_html is trusted markup built by this script."""
    kicker_html = f'<p class="page-kicker">{h(kicker)}</p>' if kicker else ""
    intro_html = intro_html or h(intro)
    intro_block = f'<p class="page-intro">{intro_html}</p>' if intro_html else ""
    return f'''<section class="page-head" aria-labelledby="{h(title_id)}"><div class="container page-head__inner">
      <div class="page-head__copy">{kicker_html}<h1 id="{h(title_id)}">{h(title)}</h1>{intro_block}</div>
      {action}
    </div></section>'''


def publications_page(pubs: list[dict], profile: dict | None = None) -> str:
    profile = profile or get_json("profile.json")
    intro = authorship_notes_html(pubs)
    scholar = next((safe_url(link.get("url", "")) for link in profile.get("social_links", [])
                    if link.get("icon") == "scholar" and safe_url(link.get("url", ""))), "")
    action = (f'<a class="more-link" href="{h(scholar)}"{external_attrs(scholar)}>Google Scholar {inline_icon("external")}</a>'
              if scholar else "")
    head = page_head("Publications", action=action, intro_html=intro)
    if not pubs:
        return head + '<section class="container content-section"><p class="empty-state">Add a .bib or .ris file in data/publications/ to show papers here.</p></section>'
    counts = {cat: sum(1 for p in pubs if p["category"] == cat) for cat in CATEGORIES}
    filters = [("All", "all", len(pubs))] + [(CATEGORY_LABELS[cat], cat, counts[cat]) for cat in CATEGORIES if counts[cat]]
    chips = "".join(
        f'<button class="filter-chip{" is-selected" if key == "all" else ""}" type="button" data-filter="{h(key)}" '
        f'aria-pressed="{str(key == "all").lower()}">{h(label)}<span>{count}</span></button>'
        for label, key, count in filters
    )
    # One category only? Then "All" is the only meaningful filter: skip the chips.
    chip_group = f'<div class="filter-chips" role="group" aria-label="Publication type">{chips}</div>' if len(filters) > 2 else ""
    papers = "".join(paper_entry(pub, profile["name"], full=True) for pub in pubs)
    return head + f'''
      <section class="container content-section" aria-labelledby="browse-title">
        <h2 id="browse-title" class="sr-only">Browse publications</h2>
        <div class="paper-toolbar" id="publication-toolbar">{chip_group}
          <label class="paper-search"><span class="sr-only">Search publications</span>{inline_icon('search')}
            <input id="paper-search" type="search" placeholder="Search title, author, venue…" autocomplete="off" /></label>
        </div>
        <p id="results-counter" class="results-counter" aria-live="polite">Showing {len(pubs)} of {len(pubs)} entries</p>
        <div class="paper-list" id="publication-list">{papers}</div>
        <p id="no-results" class="empty-state" hidden>No matching papers. Try another search or filter.</p>
      </section>'''


# data/services.json key, heading, id prefix, icon and badge color, role shown on each entry
SERVICE_GROUPS = (
    ("peer_review", "Peer Review", "R", "review", "Reviewer"),
    ("student_volunteers", "Student Volunteer", "V", "volunteer", "Student volunteer"),
)


def service_abbr(entry: dict) -> str:
    """Badge text: an explicit abbr, "(SODA)" in the name, or a leading acronym such as COCOON or APORS."""
    explicit = str(entry.get("abbr") or "").strip()
    if explicit:
        return explicit
    name = str(entry.get("name") or "")
    match = ACRONYM_IN_PARENS.search(name)
    if match:
        return match.group(1)
    first = name.split()[0] if name.split() else ""
    return first if BARE_ACRONYM.fullmatch(first) and sum(char.isupper() for char in first) >= 2 else ""


def service_entry(entry: dict, kind: str, default_role: str) -> str:
    """One row in the style of a publication: venue badge, title, role and year, website button."""
    name = h(entry.get("name", ""))
    years = str(entry.get("years") or "").strip()
    link = safe_url(entry.get("url", ""))
    title = f'<a href="{href(link)}"{external_attrs(link)}>{name}</a>' if link else name
    badge = "".join(f'<span class="service-badge__{part}">{h(text)}</span>'
                    for part, text in (("abbr", service_abbr(entry)), ("year", years)) if text)
    role = str(entry.get("role") or default_role).strip()
    meta = " ".join(part for part in (
        f'<span class="service-role">{h(role)}</span>' if role else "",
        f'<span class="service-date">· {h(years)}</span>' if years and role else h(years),
    ) if part)
    area = f'<p class="service-area">{h(entry["area"])}</p>' if entry.get("area") else ""
    button = (f'<div class="paper-links"><a class="paper-link" href="{href(link)}"{external_attrs(link)}>'
              f'Website {inline_icon("external")}</a></div>') if link else ""
    return f'''<li class="service-item">
          <span class="service-badge service-badge--{kind}" aria-hidden="true">{badge}</span>
          <div class="service-body"><h3 class="service-title">{title}</h3>
            {f'<p class="service-meta">{meta}</p>' if meta else ''}{area}{button}</div></li>'''


def service_group(label: str, items: list[dict], marker: str, kind: str = "review", role: str = "") -> str:
    rows = [service_entry(entry, kind, role) for entry in items]
    if not rows:
        rows.append('<li class="service-item service-empty">Add entries to data/services.json to begin.</li>')
    return f'''<section class="service-group" aria-labelledby="{marker}-title">
      <div class="service-group__head"><span class="service-group__icon service-group__icon--{kind}" aria-hidden="true">{inline_icon(kind)}</span>
        <h2 id="{marker}-title">{h(label)}</h2></div>
      <ul class="service-list" role="list">{''.join(rows)}</ul></section>'''


def services_page(services: dict) -> str:
    groups = [service_group(label, services[key], marker, kind, role)
              for key, label, marker, kind, role in SERVICE_GROUPS if services.get(key)]
    content = "".join(groups) if groups else '<p class="empty-state">No academic service entries to display yet.</p>'
    return (page_head("Academic service", services.get("intro", ""))
            + f'<div class="container content-section"><div class="service-layout service-layout--stacked">{content}</div></div>')


def photo_alt(photo: dict) -> str:
    if photo.get("alt"):
        return photo["alt"]
    return f"Photograph from {photo['date_label']}" if photo.get("date_label") else "Photograph"


def cover_photos(settings: dict, photos: list[dict]) -> list[dict]:
    """Up to three prints for the page header: those named in cover_photos, else the newest of each shape."""
    by_file = {photo["file"]: photo for photo in photos}
    chosen = []
    for name in settings.get("cover_photos") or []:
        photo = by_file.get(str(name))
        if photo and photo not in chosen:
            chosen.append(photo)
    chosen = chosen[:3]
    if not chosen:
        wide = [p for p in photos if p["orientation"] in ("landscape", "wide")]
        tall = [p for p in photos if p["orientation"] not in ("landscape", "wide")]
        chosen = wide[:1] + tall[:2]
        chosen += [p for p in photos if p not in chosen][:3 - len(chosen)]
    # The first print is the wide one at the back of the stack.
    return sorted(chosen, key=lambda p: p["orientation"] not in ("landscape", "wide"))


def photo_facts(photos: list[dict], show_exif: bool) -> str:
    years = sorted({p["date"][:4] for p in photos if p.get("date")})
    cameras = Counter(p["camera"] for p in photos if p.get("camera"))
    facts = [("Photographs" if len(photos) != 1 else "Photograph", str(len(photos)))]
    if years:
        facts.append(("Years" if len(years) > 1 else "Year", years[0] if len(years) == 1 else f"{years[0]}–{years[-1]}"))
    if cameras and show_exif:
        top = cameras.most_common(1)[0][0]
        facts.append(("Camera", top + (f" + {len(cameras) - 1} more" if len(cameras) > 1 else "")))
    return '<dl class="photo-facts">' + "".join(
        f'<div><dt>{h(label)}</dt><dd>{h(value)}</dd></div>' for label, value in facts) + '</dl>'


def photography_page(settings: dict, photos: list[dict], base: str) -> str:
    """Header prints, then an image-first gallery: no album filters, randomized in the visitor's browser."""
    show_exif = settings.get("show_exif", True) is not False
    cards = []
    for photo in photos:
        original = base + photo['url']
        preview = base + photo['display_url']
        thumbnail = base + photo['thumb_url']
        exposure = photo.get('settings', '') if show_exif else ''
        brief = photo.get('settings_brief', '') if show_exif else ''
        gear = " · ".join(part for part in (photo.get('camera'), photo.get('lens')) if part) if show_exif else ''
        heading = photo['title'] or photo['date_label']
        detail = " · ".join(part for part in (photo['location'], photo['date_label'] if photo['title'] else '', brief) if part)
        caption = "".join(part for part in (
            f'<span class="photo-caption__title">{h(heading)}</span>' if heading else '',
            f'<span class="photo-caption__meta">{h(detail)}</span>' if detail else '',
        ))
        cards.append(f'''<figure class="photo-card photo-card--{h(photo['orientation'])}">
          <a class="photo-card__link" href="{h(original)}" data-photo-preview="{h(preview)}"
             data-photo-title="{h(photo['title'])}" data-photo-alt="{h(photo_alt(photo))}"
             data-photo-date="{h(photo['date_label'])}" data-photo-location="{h(photo['location'])}"
             data-photo-settings="{h(exposure)}" data-photo-gear="{h(gear)}">
            <span class="photo-frame" style="aspect-ratio: {photo['width']} / {photo['height']}">
              <img src="{h(thumbnail)}" width="{photo['width']}" height="{photo['height']}"
                   alt="{h(photo_alt(photo))}" loading="lazy" decoding="async" />
              <span class="photo-zoom" aria-hidden="true">{inline_icon('zoom')}</span>
            </span>
          </a>
          {f'<figcaption class="photo-caption">{caption}</figcaption>' if caption else ''}
        </figure>''')
    prints = "".join(
        f'''<span class="print print--{index}"><img src="{h(base + photo['thumb_url'])}" alt="" decoding="async" />'''
        f'''{f'<span class="print__caption">{h(photo["date_label"])}</span>' if photo['date_label'] else ''}</span>'''
        for index, photo in enumerate(cover_photos(settings, photos), 1))
    gallery_or_empty = (
        '<div class="photo-gallery" id="photo-gallery">' + ''.join(cards) + '</div>'
        if photos else '<div class="photo-empty"><h3>The gallery is waiting for its first photograph.</h3>'
                       '<p>Add a JPG, PNG, WebP, or AVIF image to <code>public/photos/</code> and rebuild the site.</p></div>'
    )
    quote = settings.get('ending_quote', '')
    return f'''<section class="photo-hero{' photo-hero--text-only' if not prints else ''}" aria-labelledby="photo-page-title">
      <div class="photo-hero__copy">
        <p class="page-kicker">{h(settings.get('eyebrow', 'say cheese, kaccha!'))}</p>
        <h1 id="photo-page-title">{h(settings.get('title', 'Photography'))}</h1>
        <p class="photo-hero__intro">{h(settings.get('intro', 'just some random snapshots as I travel around.'))}</p>
        {photo_facts(photos, show_exif) if photos else ''}
      </div>
      {f'<div class="photo-hero__prints" aria-hidden="true">{prints}</div>' if prints else ''}
    </section>
    <section class="container photography-content" aria-labelledby="photo-gallery-heading">
      <div class="gallery-head">
        <div><h2 id="photo-gallery-heading">{h(settings.get('gallery_title', 'Through my lens'))}</h2>
        <p>{h(settings.get('gallery_note', 'capturing the moments.'))}</p></div>
        {f'<button class="shuffle-button" id="photo-shuffle" type="button" hidden>{inline_icon("shuffle")}<span>Shuffle</span></button>' if len(photos) > 1 else ''}
      </div>
      <p class="sr-only" id="photo-status" aria-live="polite"></p>
      {gallery_or_empty}
      {f'<figure class="photo-quote"><blockquote><p>{h(quote)}</p></blockquote></figure>' if quote else ''}
    </section>
    <dialog class="photo-lightbox" id="photo-lightbox" aria-label="Photograph viewer">
      <div class="lightbox-panel">
        <button class="lightbox-close" type="button" aria-label="Close photo">{inline_icon('close')}</button>
        <button class="lightbox-arrow lightbox-prev" type="button" aria-label="Previous photograph">{inline_icon('prev')}</button>
        <figure class="lightbox-figure"><img id="lightbox-image" alt="" />
          <figcaption><span class="lightbox-text"><strong id="lightbox-title"></strong><span id="lightbox-details"></span>
            <span id="lightbox-settings"></span><span id="lightbox-gear"></span></span>
          <span class="lightbox-meta"><span id="lightbox-position"></span><a id="lightbox-original" href="#" target="_blank" rel="noopener noreferrer">Original {inline_icon('external')}</a></span></figcaption>
        </figure>
        <button class="lightbox-arrow lightbox-next" type="button" aria-label="Next photograph">{inline_icon('next')}</button>
      </div>
    </dialog>'''


def render_avatar(profile: dict, output: Path) -> str:
    """Make a light WebP copy of a raster portrait; the original stays in public/."""
    avatar = str(profile.get("avatar") or "assets/avatar-placeholder.svg").lstrip("/")
    source = ROOT / "public" / avatar
    if source.suffix.lower() not in WEB_IMAGE_TYPES or not source.is_file():
        return avatar
    from PIL import Image, ImageOps
    relative = f"assets/avatar-{sha256(source.read_bytes()).hexdigest()[:16]}.webp"
    with Image.open(source) as raw:
        image = ImageOps.exif_transpose(raw)
        has_alpha = "A" in image.getbands() or "transparency" in image.info
        image = image.convert("RGBA" if has_alpha else "RGB")
        image.thumbnail((480, 480), Image.Resampling.LANCZOS)
        image.save(output / relative, "WEBP", quality=84, method=4)
    return relative


def asset_version() -> str:
    digest = sha256()
    for name in ("site.css", "site.js"):
        digest.update((ROOT / "public" / "assets" / name).read_bytes())
    return digest.hexdigest()[:10]


def build(base: str, output: Path) -> None:
    profile = get_json("profile.json")
    services = get_json("services.json")
    photography = get_json("photography.json")
    photos = collect_photos(ROOT / "public" / "photos", photography)
    publications = load_publications(ROOT / "data" / "publications")
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(ROOT / "public", output)
    photos = render_photo_variants(ROOT / "public" / "photos", output / "assets", photos)
    profile = {**profile, "avatar": render_avatar(profile, output)}
    if str(profile.get("cv") or "").strip() and not cv_url(profile, base):
        print(f"[warning] CV was set but file not found: public/{profile['cv']}", file=sys.stderr)
    if str(profile.get("brand_icon") or "").strip() and not brand_icon_path(profile):
        print(f"[warning] brand_icon was set but file not found: public/{profile['brand_icon']}", file=sys.stderr)
    template = (ROOT / "templates" / "layout.html").read_text(encoding="utf-8")
    site_url = str(profile.get("site_url", "")).strip().rstrip("/")
    version = asset_version()

    pages = [
        ("", "home", "", home_page(profile, publications, base, services)),
        ("publications/", "publications", "Publications", publications_page(publications, profile)),
        ("services/", "services", "Services", services_page(services)),
        ("photography/", "photography", "Photography", photography_page(photography, photos, base)),
    ]
    for path, active, title, content in pages:
        canonical = f'<link rel="canonical" href="{h(site_url + "/" + path)}" />' if site_url else ""
        replacements = {
            "{{PAGE_TITLE}}": h(f"{title} | {profile['name']}" if title else profile["name"]),
            "{{META_DESCRIPTION}}": h(profile.get("site_description", "")),
            "{{BASE}}": h(base),
            "{{ASSET_VERSION}}": version,
            "{{CANONICAL}}": canonical,
            "{{HEADER}}": nav_header(profile, base, active),
            "{{CONTENT}}": content,
            "{{FOOTER}}": page_footer(profile, base),
        }
        markup = template
        for needle, replacement in replacements.items():
            markup = markup.replace(needle, replacement)
        dest = output / path / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(markup, encoding="utf-8")

    # Preserve links to renamed pages.
    for old, new, title in [("interests", "photography", "Photography"), ("peer-review", "services", "Services")]:
        old_path = output / old / "index.html"
        old_path.parent.mkdir(parents=True, exist_ok=True)
        redirect_url = base + new + "/"
        canonical_url = site_url + "/" + new + "/" if site_url else redirect_url
        old_path.write_text(
            '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta http-equiv="refresh" content="0;url={h(redirect_url)}">'
            f'<link rel="canonical" href="{h(canonical_url)}">'
            f'<title>{h(title)}</title></head><body>'
            f'<p>This page has moved to <a href="{h(redirect_url)}">{h(title)}</a>.</p></body></html>',
            encoding="utf-8",
        )
    # Machine-readable output is handy for other tools and archive integrations.
    (output / "publications.json").write_text(json.dumps(publications, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / ".nojekyll").touch()
    if site_url:
        urls = "".join(f"<url><loc>{h(site_url + '/' + path)}</loc></url>" for path, _, _, _ in pages)
        (output / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + urls + '</urlset>', encoding="utf-8")
        (output / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {site_url}/sitemap.xml\n", encoding="utf-8")
    print(f"✓ Generated {len(pages)} pages, {len(publications)} publications and {len(photos)} photos in {output}")
    for pub in publications:
        print(f"  {pub['sort_key']} · {pub['category']:<10} · {pub['title']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="/", help="Base URL path, e.g. / or /repo-name/")
    parser.add_argument("--output", default="dist", help="Destination folder; default: dist")
    args = parser.parse_args()
    base = "/" + args.base.strip("/") + "/" if args.base.strip("/") else "/"
    if not re.fullmatch(r"/(?:[\w.-]+/)*", base) or ".." in base:
        parser.error("--base must be a URL path such as / or /repo-name/")
    output = (ROOT / args.output).resolve()
    if output == ROOT or ROOT not in output.parents:
        parser.error("--output must be a subdirectory of this repository")
    build(base, output)


if __name__ == "__main__":
    main()
