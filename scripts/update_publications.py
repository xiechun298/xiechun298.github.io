#!/usr/bin/env python3
"""Append NEW papers from Semantic Scholar + researchmap to _data/publications.yml.

_data/publications.yml is the hand-maintained database. This script appends papers it has
never seen before, and turns arXiv entries into the conference/journal version once they are
accepted or published. It never changes the content of any other entry. The file is kept
sorted by date, newest first.

  * scripts/seen_ids.json remembers every paper ever fetched (Semantic Scholar paperId,
    researchmap id, DOI, arXiv id, title). A paper whose ids are already there is
    skipped, so papers you delete from the database are not added back.
  * A fetched paper that matches an entry already in the database (by DOI, arXiv id
    or title) is also skipped.
  * Every change to an arXiv entry is reported (NOTICES_FILE, turned into a GitHub issue by
    the workflow). Uncertain matches are reported without changing the entry.

Usage:  python3 scripts/update_publications.py          # append new papers
        python3 scripts/update_publications.py --init   # mark everything fetched now as seen
Needs:  pip install pyyaml
"""
import datetime
import difflib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "_config.yml")
DB = os.path.join(ROOT, "_data", "publications.yml")
SEEN = os.path.join(ROOT, "scripts", "seen_ids.json")

S2_API = "https://api.semanticscholar.org/graph/v1/author/{id}/papers"
S2_FIELDS = "title,authors,venue,year,externalIds,publicationVenue,publicationTypes,journal,publicationDate"
RM_API = "https://api.researchmap.jp/{permalink}/{section}"

CONF_RE = re.compile(r"proceedings|conference|congress|symposium|workshop", re.I)
CJK_RE = re.compile(r"[぀-ヿ㐀-鿿]")
RM_TYPES = {
    "scientific_journal": "journal",
    "international_conference_proceedings": "conference",
    "research_society": "domestic",
    "symposium": "domestic",
    "doctoral_thesis": "thesis",
    "master_thesis": "thesis",
}


# ---------------------------------------------------------------- helpers
def norm(t):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", t or "").lower())


def get_json(url, headers=None, parse=json.load):
    req = urllib.request.Request(url, headers={"User-Agent": "homepage-publication-sync", **(headers or {})})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return parse(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 5:
                time.sleep(5 * 2 ** attempt)  # rate limited / temporary error
                continue
            raise


def pick(d):
    d = d or {}
    return d.get("en") or d.get("ja")


def rm_name(name):
    """researchmap writes "Family, Given" ("KITAHARA, Itaru", "謝, 淳")."""
    name = name.strip()
    if "," in name:
        fam, giv = [x.strip() for x in name.split(",", 1)]
        name = f"{fam} {giv}" if CJK_RE.search(fam) else f"{giv} {fam}"
    return " ".join(w.capitalize() if w.isupper() and w.isalpha() and len(w) > 1 else w for w in name.split())


def paren_acronym(venue):
    m = re.search(r"\(([A-Z][A-Za-z]*[A-Z][A-Za-z-]{0,12}?)(?:'?\s?\d{2,4})?\)", venue or "")
    return m.group(1) if m else None


def first_or_none(x):
    return (x or [None])[0]


# ---------------------------------------------------------------- sources
def fetch_s2(author_id):
    papers, offset = [], 0
    key = os.environ.get("S2_API_KEY")
    while True:
        d = get_json(S2_API.format(id=author_id) + f"?fields={S2_FIELDS}&limit=500&offset={offset}",
                     {"x-api-key": key} if key else None)
        papers += d.get("data", [])
        if "next" not in d:
            return papers
        offset = d["next"]


def fetch_rm(permalink, section):
    items, start = [], 1
    while True:
        d = get_json(RM_API.format(permalink=permalink, section=section) + f"?limit=1000&start={start}")
        page = d.get("items") or []
        items += page
        if not page or len(items) >= d.get("total_items", len(items)):
            return items
        start += len(page)


def from_s2(p):
    ext = p.get("externalIds") or {}
    pv = p.get("publicationVenue") or {}
    jn = p.get("journal") or {}
    venue = jn.get("name") or pv.get("name") or p.get("venue") or ""
    if venue in ("Other Conferences", "Other Journals", "Unknown"):
        venue = ""
    date = p.get("publicationDate") or ""
    arxiv = ext.get("ArXiv")
    doi = ext.get("DOI") if not (ext.get("DOI") or "").lower().startswith("10.48550/") else None
    if arxiv and (not venue or "arxiv" in venue.lower()):
        typ, venue = "preprint", f"arXiv preprint arXiv:{arxiv}"
    elif CONF_RE.search(venue) or pv.get("type") == "conference" or "Conference" in (p.get("publicationTypes") or []):
        typ = "conference"
    elif pv.get("type") == "journal" or "JournalArticle" in (p.get("publicationTypes") or []):
        typ = "journal"
    else:
        typ = "other"
    alt = [n for n in [pv.get("name", "")] + (pv.get("alternate_names") or [])
           if re.fullmatch(r"[A-Za-z]{2,10}", n) and sum(c.isupper() for c in n) >= 2]
    return {
        "title": (p.get("title") or "").strip(),
        "authors": [a.get("name", "") for a in p.get("authors") or []],
        "type": typ, "venue": venue,
        "year": p.get("year"), "month": int(date[5:7]) if len(date) >= 7 else None,
        "pages": (jn.get("pages") or "").replace(" ", "") or None, "volume": jn.get("volume") if typ == "journal" else None,
        "acronym": alt[0] if alt else paren_acronym(venue),
        "doi": doi, "arxiv": arxiv,
        "keys": {k for k in ("s2:" + p["paperId"], (doi or "").lower(), arxiv, norm(p.get("title"))) if k},
    }


def from_rm(it):
    title = (pick(it.get("paper_title")) or "").strip()
    venue = re.sub(r"^[\s)\]}.,;:-]+|[\s(\[{,;:-]+$", "", pick(it.get("publication_name")) or "")
    date = it.get("publication_date") or ""
    ids = it.get("identifiers") or {}
    doi = (first_or_none(ids.get("doi")) or "").strip()
    arxiv = (first_or_none(ids.get("arxiv_id")) or "").strip()
    if doi.lower().startswith("10.48550/arxiv."):
        arxiv, doi = arxiv or doi.split(".", 2)[-1], ""
    typ = RM_TYPES.get(it.get("published_paper_type"), "other")
    if typ in ("journal", "other") and CONF_RE.search(venue):
        typ = "conference"
    if typ == "conference" and (it.get("languages") or []) == ["jpn"]:
        typ = "domestic"
    if arxiv and not doi:
        typ, venue = "preprint", f"arXiv preprint arXiv:{arxiv}"
    sp, ep = it.get("starting_page"), it.get("ending_page")
    return {
        "title": title,
        "authors": [rm_name(a.get("name", "")) for a in pick(it.get("authors")) or []],
        "type": typ, "venue": venue,
        "year": int(date[:4]) if date[:4].isdigit() else None,
        "month": int(date[5:7]) if len(date) >= 7 and date[5:7].isdigit() else None,
        "pages": (f"{sp}–{ep}" if ep and ep != sp else sp) or None,
        "volume": it.get("volume") if typ == "journal" else None,
        "number": it.get("number") if typ == "journal" else None,
        "acronym": paren_acronym(venue),
        "doi": doi or None, "arxiv": arxiv or None,
        "keys": {k for k in ["rm:" + str(it.get("rm:id")), doi.lower(), arxiv, norm(title)]
                 + [norm(t) for t in (it.get("paper_title") or {}).values()] if k},
    }


def same_paper(a, b):
    if a["keys"] & b["keys"]:
        return True
    if a.get("year") and b.get("year") and abs(a["year"] - b["year"]) > 1:
        return False
    return difflib.SequenceMatcher(None, norm(a["title"]), norm(b["title"])).ratio() >= 0.95


def merge(s2, rm):
    """One record per paper. researchmap supplies full author names and page numbers."""
    out = list(s2)
    for r in rm:
        hit = next((x for x in out if same_paper(x, r)), None)
        if not hit:
            out.append(r)
            continue
        hit["keys"] |= r["keys"]
        if len(r["authors"]) == len(hit["authors"]) and not any(CJK_RE.search(a) for a in r["authors"]):
            hit["authors"] = r["authors"]
        for k in ("pages", "month", "doi", "arxiv", "number", "volume", "acronym"):
            hit[k] = hit.get(k) or r.get(k)
        if not hit["venue"]:
            hit["venue"] = r["venue"]
    return out


def arxiv_meta(ids):
    """{arXiv id: {authors, comment, journal_ref, doi}}"""
    A, X = "{http://www.w3.org/2005/Atom}", "{http://arxiv.org/schemas/atom}"
    out = {}
    root = get_json(f"https://export.arxiv.org/api/query?max_results={len(ids)}&id_list={','.join(ids)}", parse=ET.parse)
    for e in root.iter(A + "entry"):
        aid = re.sub(r"v\d+$", "", (e.findtext(A + "id") or "").rsplit("/abs/", 1)[-1])
        out[aid] = {k: " ".join((e.findtext(X + k) or "").split()) for k in ("comment", "journal_ref", "doi")}
        out[aid]["authors"] = [n.text.strip() for n in e.iter(A + "name")]
    return out


# ---------------------------------------------------------------- author names
def official_authors(c):
    """Author names as registered by the publisher (Crossref) or on arXiv; None if unavailable.

    Semantic Scholar abbreviates or alters names, so its spelling is only a fallback.
    """
    try:
        if c.get("doi"):
            d = get_json("https://api.crossref.org/works/" + urllib.parse.quote(c["doi"]))
            people = d["message"].get("author") or []
            if people and all(a.get("given") and a.get("family") for a in people):
                return [rm_name(f"{a['given']} {a['family']}") for a in people]
        if c.get("arxiv"):
            return arxiv_meta([c["arxiv"]]).get(c["arxiv"], {}).get("authors") or None
    except (urllib.error.URLError, ET.ParseError, TimeoutError) as e:
        print(f"::warning::No official author names for {c['title']!r} ({e})")
    return None


def canonical_name(name, known):
    """Use the spelling already in the database: same letters, or initials of exactly one known person."""
    same = [k for k in known if norm(k) == norm(name)]
    if same:
        return same[0]
    *given, fam = name.split()
    if given and all(re.fullmatch(r"([A-Z]\.?-?)+", g) for g in given):
        hits = [k for k in known if k.split()[-1].lower() == fam.lower() and k[0] == given[0][0]
                and not re.match(r"[A-Z]\.", k)]
        if len(hits) == 1:
            return hits[0]
    return name


# ---------------------------------------------------------------- database
def db_keys(e):
    links = e.get("links") or {}
    keys = {norm(e.get("title"))}
    if e.get("doi"):
        keys.add(str(e["doi"]).lower())
    for url in links.values():
        m = re.search(r"doi\.org/(.+)$", str(url))
        if m:
            keys.add(m.group(1).lower())
        m = re.search(r"arxiv\.org/abs/([\d.]+)", str(url))
        if m:
            keys.add(m.group(1))
    return keys


def to_entry(c, cfg):
    pub = cfg.get("publications") or {}
    e = {"title": c["title"], "authors": c["authors"], "type": c["type"], "venue": c["venue"]}
    for k in ("volume", "number", "pages"):
        if c.get(k):
            e[k] = str(c[k])
    e["year"] = c["year"]
    if c.get("month"):
        e["month"] = c["month"]
    short = "arXiv" if c["type"] == "preprint" else None
    if not short:
        abbr = c.get("acronym")
        for needle, a in (pub.get("venue_abbreviations") or {}).items():
            if not abbr and needle.lower() in c["venue"].lower():
                abbr = a
        short = f"{abbr} {c['year']}" if abbr else None
    if short:
        e["short"] = short
        if short.split()[0].upper() in {v.upper() for v in pub.get("highlight_venues") or []}:
            e["highlight"] = True
    links = {}
    if c.get("doi"):
        links["paper"] = f"https://doi.org/{c['doi']}"
    if c.get("arxiv"):
        links["arxiv"] = f"https://arxiv.org/abs/{c['arxiv']}"
    if links:
        e["links"] = links
    return e


# ---------------------------------------------------------------- preprints that got published
CROSSREF = "https://api.crossref.org/works"
CROSSREF_TYPES = {"proceedings-article": "conference", "book-chapter": "conference", "journal-article": "journal"}
PENDING = "to appear"  # in `note`: accepted, but the official record is not out yet
VENUE_YEAR_RE = re.compile(r"\b([A-Z][A-Za-z]*[A-Z])[ ']*(20\d\d)\b")  # "VISAPP 2027", "MICCAI2025"
ACCEPTED_RE = re.compile(r"\b(accepted|to appear|will (be )?appear(ed)?|published|camera[- ]ready)\b[^.;|]*", re.I)


def from_crossref(m):
    """Crossref record -> candidate, or None if it is not a journal/conference paper."""
    typ = CROSSREF_TYPES.get(m.get("type"))
    if not typ or not m.get("title"):
        return None
    date = ((m.get("published") or {}).get("date-parts") or [[None]])[0]
    event = (((m.get("event") or {}).get("start") or {}).get("date-parts") or [[None]])[0]
    venue = (m.get("container-title") or [""])[-1]
    springer = re.search(r"– ([A-Z][A-Za-z]*[A-Z]) \d{4}", venue)  # "Computer Vision – ACCV 2024"
    return {
        "title": m["title"][0], "type": typ, "venue": venue,
        "authors": [rm_name(f"{a.get('given', '')} {a.get('family', '')}") for a in m.get("author") or []],
        "year": date[0], "month": date[1] if len(date) > 1 else event[1] if len(event) > 1 and event[0] == date[0] else None,
        "pages": (m.get("page") or "").replace("-", "–") or None,
        "volume": m.get("volume") if typ == "journal" else None,
        "number": m.get("issue") if typ == "journal" else None,
        "acronym": springer.group(1) if springer else paren_acronym(venue) or paren_acronym((m.get("event") or {}).get("name")), "doi": m["DOI"],
    }


def find_published(e, arxiv, s2):
    """(published version of entry `e` or None, is it certain enough to edit the entry?)"""
    families = {a.split()[-1].lower() for a in e["authors"]}

    def similar(c):
        return difflib.SequenceMatcher(None, norm(c["title"]), norm(e["title"])).ratio()

    def same_authors(c):
        return len(families & {a.split()[-1].lower() for a in c["authors"] if a}) * 2 >= len(families)

    doi = arxiv.get("doi") or (s2 or {}).get("doi")
    if doi:
        try:
            c = from_crossref(get_json(f"{CROSSREF}/{urllib.parse.quote(doi)}")["message"])
            return c, bool(c) and same_authors(c) and (bool(arxiv.get("doi")) or similar(c) >= 0.6)
        except urllib.error.HTTPError as err:
            if err.code != 404:  # 404: DOI registered elsewhere (e.g. JaLC)
                raise
    else:
        q = urllib.parse.urlencode({"query.bibliographic": e["title"], "rows": 5})
        for m in get_json(f"{CROSSREF}?{q}")["message"]["items"]:
            c = from_crossref(m)
            if c and c["year"] and abs(c["year"] - e["year"]) <= 2 and similar(c) >= 0.95 and same_authors(c):
                return c, True
    # Semantic Scholar alone often has the wrong venue, so this is never certain.
    return (s2, False) if s2 and s2["type"] in ("conference", "journal") else (None, False)


def known_venue(acronym, db):
    """Venue name already used in the database for this conference (ignoring ones tied to a year or edition)."""
    return next((e["venue"] for e in db if e.get("type") == "conference" and acronym
                 and str(e.get("venue")).endswith(f"({acronym})") and not re.search(r"\d", e["venue"].replace("3D", ""))), None)


def rewrite_entry(e, c, cfg, db, known, note=None):
    """Entry `e` with the bibliographic data of `c`; links, `selected` and other hand-made fields are kept."""
    if e["type"] != "preprint" and not c.get("acronym"):
        c = {**c, "acronym": str(e.get("short") or "").split(" ")[0] or None}
    if c["type"] == "conference":
        c = {**c, "venue": known_venue(c.get("acronym"), db) or re.sub(r"^(?=20\d\d )", "Proceedings of the ", c["venue"])}
    new = to_entry(c, cfg)
    if norm(new["title"]) == norm(e["title"]):
        new["title"] = e["title"]
    new["authors"] = [canonical_name(a, known) for a in c["authors"]] or e["authors"]
    links = {**(new.pop("links", None) or {}), **(e.get("links") or {})}
    replaced = {"title", "authors", "type", "venue", "volume", "number", "article", "pages", "year", "month",
                "short", "highlight", "doi", "note", "links", "bibtex"}
    new.update({k: v for k, v in e.items() if k not in replaced})
    if note:
        new["note"] = note
    new["links"] = links
    others = {bib_key(x) for x in db if x is not e}
    base, suffix = bib_key(new), "b"
    while bib_key(new) in others:
        new["bibkey"] = base + suffix
        suffix = chr(ord(suffix) + 1)
    return new


def replace_in_db(aid, new):
    """Replace the text of the entry with arXiv id `aid`; all other lines stay as they are."""
    text = open(DB, encoding="utf-8").read()
    before = yaml.safe_load(text)
    blocks = [m for m in re.finditer(r"^- .*\n(?:[ ].*\n?)*", text, re.M) if re.search(rf"arxiv\.org/abs/{re.escape(aid)}\b", m.group(0))]
    if len(blocks) != 1:
        return False
    text = text[:blocks[0].start()] + entry_yaml(new) + text[blocks[0].end():]
    after = yaml.safe_load(text)
    if len(after) != len(before) or sum(x != y for x, y in zip(before, after)) != 1:
        return False
    with open(DB, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def sort_db():
    """Sort the database file by year and month, newest first (no month: last in its year, as on the site).

    Whole text blocks are moved, so formatting and the comments directly above an entry are kept.
    """
    text = open(DB, encoding="utf-8").read()
    starts = [m.start() for m in re.finditer(r"^(?:#.*\n)*- ", text, re.M)]
    if not starts:
        return
    blocks = [text[a:b].strip("\n") for a, b in zip(starts, starts[1:] + [len(text)])]
    entries = yaml.safe_load(text)
    order = sorted(range(len(entries)), key=lambda i: (-int(entries[i]["year"]), -int(entries[i].get("month") or 0)))
    new = text[:starts[0]] + "\n\n".join(blocks[i] for i in order) + "\n" if len(blocks) == len(entries) else ""
    if yaml.safe_load(new) != [entries[i] for i in order]:
        print("::warning::Could not sort _data/publications.yml; order left unchanged")
    elif new != text:
        with open(DB, "w", encoding="utf-8") as f:
            f.write(new)


def update_preprints(db, s2, cfg, known, seen):
    """Turn arXiv entries into their accepted / published version. Returns Markdown notices.

    Each finding is handled once (its id is added to `seen`), so an entry you change back stays as you left it.
    """
    entries = {}
    for e in db:
        m = re.search(r"arxiv\.org/abs/([\d.]+\d)", str((e.get("links") or {}).get("arxiv")))
        if m and (e.get("type") == "preprint" or PENDING in str(e.get("note"))):
            entries[m.group(1)] = e
    if not entries:
        return []
    try:
        meta = arxiv_meta(list(entries))
    except (urllib.error.URLError, ET.ParseError, TimeoutError) as err:
        print(f"::warning::arXiv unavailable ({err}); checking preprints without it")
        meta = {}
    notices = []
    for aid, e in entries.items():
        ax = meta.get(aid) or {}
        match = next((c for c in s2 if c["keys"] & {aid, norm(e["title"])}), None)
        try:
            pub, certain = find_published(e, ax, match)
        except (urllib.error.URLError, TimeoutError) as err:
            print(f"::warning::Could not check {e['title']!r} on Crossref ({err})")
            continue
        text = ax.get("journal_ref") or ax.get("comment") or ""
        if pub:
            key = f"published:{aid}:{(pub.get('doi') or norm(pub['venue'])).lower()}"
            why = "Published: " + (f"https://doi.org/{pub['doi']}" if pub.get("doi") else pub["venue"])
            new = rewrite_entry(e, pub, cfg, db, known)
        elif e["type"] == "preprint" and (ax.get("journal_ref") or ACCEPTED_RE.search(text)):
            key = f"accepted:{aid}:{norm(text)}"
            why = f"Accepted, according to arXiv: `{text.replace('`', '')}`"
            conf = set(VENUE_YEAR_RE.findall(text))
            certain = len(conf) == 1 and not re.search(r"workshop|findings|journal|transactions", text, re.I)
            new = None
            if certain:
                acronym, year = conf.pop()
                short_paper = "short paper, " if re.search(r"short paper", text, re.I) else ""
                new = rewrite_entry(e, {"title": e["title"], "authors": e["authors"], "type": "conference", "venue": acronym,
                                        "acronym": acronym, "year": int(year)}, cfg, db, known, f"({short_paper}{PENDING})")
        else:
            continue
        if key in seen:
            continue
        seen.add(key)
        done = certain and replace_in_db(aid, new)
        if done:
            db[next(i for i, x in enumerate(db) if x is e)] = new
        print(f"{'Updated' if done else 'Please check'}: {e['title']} -> {key}")
        status = "**The entry was updated automatically:**" if done else "**The entry was NOT changed**, because this needs your check."
        code = f"\n\n```yaml\n{entry_yaml(new)}```" if new else ""
        notices.append(f"### {e['title']}\n\n{why}\n\n{status}{code}\n")
    return notices


BIB_STOP = {"a", "an", "the", "on", "of", "for", "in", "to", "by", "with", "toward", "towards"}


def slug(t):
    """Jekyll's `slugify` (default mode) followed by removing the hyphens."""
    return re.sub(r"[^\w]|_", "", unicodedata.normalize("NFC", str(t)).lower())


def bib_key(e):
    """Same key as _includes/bibtex-entry.html builds."""
    if e.get("bibkey"):
        return e["bibkey"]
    fam = slug((e.get("authors") or [""])[0].split(" ")[-1])
    word = next((w for w in map(slug, str(e.get("title", "")).split(" ")) if w and w not in BIB_STOP), "")
    return f"{fam}{e.get('year')}{word}"


class FlowListDumper(yaml.SafeDumper):
    pass


FlowListDumper.add_representer(
    list, lambda d, v: d.represent_sequence("tag:yaml.org,2002:seq", v, flow_style=True))


def entry_yaml(e):
    body = yaml.dump(e, Dumper=FlowListDumper, sort_keys=False, allow_unicode=True, width=1000)
    return "- " + body.replace("\n", "\n  ").rstrip() + "\n"


# ---------------------------------------------------------------- main
def main():
    init = "--init" in sys.argv
    cfg = yaml.safe_load(open(CONFIG, encoding="utf-8")) or {}
    pub = cfg.get("publications") or {}
    me = (cfg.get("author") or {}).get("name", "")

    candidates_s2, candidates_rm = [], []
    if pub.get("semantic_scholar_id"):
        sid = str(pub["semantic_scholar_id"])
        raw = fetch_s2(sid)
        print(f"Semantic Scholar: {len(raw)} papers")
        for p in raw:
            c = from_s2(p)
            c["authors"] = [me if a2.get("authorId") == sid else a for a, a2 in zip(c["authors"], p.get("authors") or [])]
            candidates_s2.append(c)
    if pub.get("researchmap_permalink"):
        for section in pub.get("researchmap_sections") or ["published_papers"]:
            try:
                raw = fetch_rm(pub["researchmap_permalink"], section)
            except urllib.error.URLError as e:
                # Since 2026-12-21 the researchmap API only accepts registered IP addresses.
                print(f"::warning::researchmap {section} unavailable ({e}); using Semantic Scholar only")
                continue
            print(f"researchmap {section}: {len(raw)} items")
            candidates_rm += [from_rm(it) for it in raw]
    candidates = [c for c in merge(candidates_s2, candidates_rm) if c["title"]]

    seen = set(json.load(open(SEEN))) if os.path.exists(SEEN) else set()
    db = yaml.safe_load(open(DB, encoding="utf-8")) or []
    db_entries = [{"title": e.get("title", ""), "year": e.get("year"), "keys": db_keys(e)} for e in db]

    bib_keys = {bib_key(e) for e in db}
    known = dict.fromkeys(a for e in db for a in e.get("authors") or [])  # ordered set of author names
    added = []
    for c in candidates:
        if c["keys"] & seen:
            seen |= c["keys"]
            continue
        seen |= c["keys"]
        if init or not c["year"] or any(same_paper(c, d) for d in db_entries):
            continue
        c["authors"] = [canonical_name(a, known) for a in official_authors(c) or c["authors"]]
        known.update(dict.fromkeys(c["authors"]))
        e = to_entry(c, cfg)
        key, suffix = bib_key(e), "b"
        while key in bib_keys:  # keep BibTeX keys unique
            key = bib_key(e) + suffix
            suffix = chr(ord(suffix) + 1)
        if key != bib_key(e):
            e["bibkey"] = key
        bib_keys.add(key)
        added.append(e)

    notices = [] if init else update_preprints(db, candidates, cfg, known, seen)

    if added:
        stamp = datetime.date.today().isoformat()
        with open(DB, "a", encoding="utf-8") as f:
            for e in added:
                f.write(f"\n# auto-added {stamp} from Semantic Scholar / researchmap — please check\n")
                f.write(entry_yaml(e))
    sort_db()
    with open(SEEN, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, ensure_ascii=False, indent=0)

    if init:
        print(f"Initialized: {len(seen)} ids marked as seen.")
    print(f"Added {len(added)} new paper(s).")
    for e in added:
        print(f"  + {e['year']} {e['title']}")
    if os.environ.get("ADDED_FILE"):
        with open(os.environ["ADDED_FILE"], "w", encoding="utf-8") as f:
            f.write("\n".join(f"- {e['year']} {e['title']}" for e in added))
    if os.environ.get("NOTICES_FILE"):
        with open(os.environ["NOTICES_FILE"], "w", encoding="utf-8") as f:
            f.write("\n".join(notices))
    return 0


if __name__ == "__main__":
    sys.exit(main())
