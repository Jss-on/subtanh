# subtanh — open-access paper publishing

Static publishing platform for LaTeX papers. Each paper compiles to **PDF + HTML**, and the whole site deploys to **GitHub Pages** for free.

## How it works

```
papers/
  <slug>/
    main.tex      ← your LaTeX source (required)
    meta.yml      ← title, authors, abstract, tags (required)
    refs.bib      ← optional bibliography
    figures/      ← optional figures
```

A GitHub Actions workflow:

1. Installs TeX Live + LaTeXML on Ubuntu.
2. Runs `python scripts/build.py`.
3. For each paper:
   - `latexmk -pdf main.tex` → `dist/papers/<slug>/paper.pdf`
   - `latexml main.tex` + `latexmlpost --format=html5` → `dist/papers/<slug>/index.html`
   - Renders a Jinja `paper.html` landing page.
4. Renders the site index `dist/index.html` listing all non-draft papers.
5. Uploads `dist/` as a Pages artifact and deploys.

## Add a paper

```bash
mkdir -p papers/my_paper
cp ~/path/to/source.tex papers/my_paper/main.tex
$EDITOR papers/my_paper/meta.yml
git add papers/my_paper && git commit -m "feat: add my_paper" && git push
```

`meta.yml` schema:

```yaml
slug: my_paper                # must match directory name
title: "My Paper Title"
authors:
  - name: Jane Doe
  - name: John Smith
date: 2026-05-09
abstract: >
  One-paragraph abstract.
tags: [tag1, tag2]
draft: false                  # true = compile but hide from index
```

## Local build

Requires TeX Live + LaTeXML + Python 3.10+.

```bash
pip install -r scripts/requirements.txt
python scripts/build.py                 # full build
python scripts/build.py --skip-pdf      # HTML only (fast iteration)
python scripts/build.py --only my_paper # build a single paper
```

Output lands in `dist/`. Open `dist/index.html` in a browser.

## Enable GitHub Pages

In repo Settings → Pages → **Source: GitHub Actions**. The first push to `main` will deploy to `https://<user>.github.io/<repo>/`.

## License

Source code: MIT. Papers retain their authors' copyright.
