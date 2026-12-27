# xiechun298.github.io

Personal homepage of Chun Xie (University of Tsukuba): https://xiechun298.github.io/

Built with Jekyll and deployed by GitHub Pages: push to `main` and the site rebuilds in about a minute.
Almost everything is edited through YAML files. You rarely need to touch HTML.

## Where to edit

| What | File |
|---|---|
| Name, position, links (Email / Scholar / ORCID / CV), photo, research interests | `_config.yml` |
| Bio paragraph | `index.html` (section `#about`) |
| News | `_data/news.yml` |
| Recent projects (homepage cards) | `_data/projects.yml` + image in `assets/img/projects/` |
| Publications (database, IEEE style on the site) | `_data/publications.yml` |
| Experience / education | `_data/cv.yml` |
| BibTeX (per paper + /publications.bib) | generated from `_data/publications.yml` by `_includes/bibtex-entry.html`; set `bibkey` or `bibtex` in an entry to override |
| Styles | `assets/css/main.scss` |

### Publications

`_data/publications.yml` is the publication database and the single source of truth.
Edit it directly: fix anything, add links (`project`, `code`, ...), set `selected: true` to show a
paper on the homepage, or delete a paper. The site renders every entry in IEEE reference style,
newest first. The field list is at the top of the file.

New papers are detected automatically: the GitHub Action `.github/workflows/update-publications.yml`
runs `scripts/update_publications.py` every Monday (or via Actions → *Update publications* → *Run workflow*).
It fetches your papers from Semantic Scholar and researchmap (`_config.yml` → `publications`) and
**only adds papers it has never seen**, marked `# auto-added ... please check`. The only entries it
changes are arXiv ones (see below). Every paper ever fetched is remembered in `scripts/seen_ids.json`, so a paper you
delete from the database is not added back. After an auto-add, check the new entry
(names, venue, pages) and remove the comment line.

When papers are added, the Action also opens a GitHub issue assigned to the repository owner, so GitHub
sends a notification (email and/or app, per your GitHub notification settings). To be notified again about
entries still marked `please check`, use *Run workflow* with the *notify* box ticked.

Author names of new papers are taken from the publisher (Crossref) or arXiv, then matched to the spelling
already used in the database (`I. Kitahara` → `Itaru Kitahara`), so the database itself defines the standard.

The Action also turns arXiv entries (`type: preprint`) into the official version:

- **Accepted** (the arXiv comment names one conference and year, e.g. "accepted at VISAPP 2027"): the entry becomes
  a conference paper with the note `(to appear)`.
- **Published** (found on Crossref through the DOI or title): venue, date, pages and DOI link are filled in and
  `(to appear)` is removed. Links, `selected` and the arXiv link are kept.

Each change is reported in an issue. Unclear cases (workshops, venue known only from Semantic Scholar, no year)
are reported without changing the entry. Each finding is handled once, so your own corrections are kept.

The Action keeps the file sorted by year and month, newest first, so you can add an entry anywhere in it.

Since 2026-12-21 the researchmap API only accepts registered IP addresses, so the Action currently gets
new papers from Semantic Scholar only (it logs a warning and carries on). researchmap is used again
automatically whenever the API is reachable.

To run it locally: `pip install pyyaml && python3 scripts/update_publications.py`.

### Adding a profile photo

Save a square photo as `assets/img/profile.jpg` and set `author.avatar: /assets/img/profile.jpg` in `_config.yml`.

## Local preview (optional)

```bash
bundle install
bundle exec jekyll serve   # http://localhost:4000
```
