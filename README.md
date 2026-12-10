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
| Publications (full list + selected ones on the homepage) | `_data/publications.yml` |
| Experience / education | `_data/cv.yml` |
| Styles | `assets/css/main.scss` |

### Adding a paper

Add an entry at the top of `_data/publications.yml`:

```yaml
- title: "Paper Title"
  authors: Chun Xie, Coauthor A, Itaru Kitahara
  venue: IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR)
  short: CVPR 2027        # badge text
  highlight: true         # colored badge
  year: 2027
  type: conference        # conference | journal | preprint | workshop | domestic | other
  selected: true          # also show on the homepage
  links:
    paper: https://...
    arxiv: https://arxiv.org/abs/...
    code: https://github.com/...
  bibtex: |
    @inproceedings{xie2027paper, ...}
```

The Publications page groups papers by year automatically and adds a filter button for each `type`.
Your own name is bolded automatically.

### Adding a profile photo

Save a square photo as `assets/img/profile.jpg` and set `author.avatar: /assets/img/profile.jpg` in `_config.yml`.

## Local preview (optional)

```bash
bundle install
bundle exec jekyll serve   # http://localhost:4000
```
