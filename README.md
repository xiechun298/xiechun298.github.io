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
| Publications (auto-synced from Semantic Scholar) | `_data/publication_extras.yml` (never edit `_data/publications.yml`) |
| Experience / education | `_data/cv.yml` |
| Styles | `assets/css/main.scss` |

### Publications are updated automatically

`_data/publications.yml` is generated from Semantic Scholar by `scripts/update_publications.py`.
The GitHub Action `.github/workflows/update-publications.yml` runs it every Monday,
whenever `publication_extras.yml` changes, and on demand (Actions tab → *Update publications* → *Run workflow*).
New papers (arXiv, conferences, journals) appear without any manual work.

Set it up once: put your Semantic Scholar author ID in `_config.yml` → `publications.semantic_scholar_id`.

Everything you want to add by hand goes in `_data/publication_extras.yml`:

- `overrides`: add project/code links, `selected: true` (show on the homepage), a custom badge (`short`), `note: Oral`, `bibtex`.
  Match the paper by arXiv id, DOI, or title.
- `exclude`: hide papers wrongly attributed to you (another person with the same name).
- `extra`: papers Semantic Scholar does not index, e.g. domestic conferences.

Badges for venues listed in `publications.highlight_venues` (CVPR, MICCAI, ...) are highlighted automatically.
To refresh locally: `pip install pyyaml && python3 scripts/update_publications.py`.

### Adding a profile photo

Save a square photo as `assets/img/profile.jpg` and set `author.avatar: /assets/img/profile.jpg` in `_config.yml`.

## Local preview (optional)

```bash
bundle install
bundle exec jekyll serve   # http://localhost:4000
```
