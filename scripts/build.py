#!/usr/bin/env python3
"""Build static site from papers/<slug>/main.tex.

For each paper directory under papers/:
  - Compile main.tex -> PDF via latexmk
  - Convert main.tex -> HTML via LaTeXML + latexmlpost
  - Copy outputs to dist/papers/<slug>/{paper.pdf, index.html, ...}

Then generate dist/index.html listing all papers.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image, ImageDraw, ImageFont

INCLUDE_GFX_RE = re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}")
GFX_EXT_FALLBACKS = (".png", ".pdf", ".jpg", ".jpeg")

ROOT = Path(__file__).resolve().parent.parent
PAPERS_DIR = ROOT / "papers"
DIST_DIR = ROOT / "dist"
SCRIPTS_DIR = ROOT / "scripts"
TEMPLATES_DIR = SCRIPTS_DIR / "templates"
STATIC_DIR = SCRIPTS_DIR / "static"


@dataclass
class Paper:
    slug: str
    src_dir: Path
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return self.meta.get("title", self.slug)

    @property
    def authors(self) -> list[str]:
        raw = self.meta.get("authors", [])
        out = []
        for a in raw:
            if isinstance(a, dict):
                out.append(a.get("name", ""))
            else:
                out.append(str(a))
        return [x for x in out if x]

    @property
    def date(self) -> str:
        d = self.meta.get("date", "")
        return str(d)

    @property
    def abstract(self) -> str:
        return (self.meta.get("abstract") or "").strip()

    @property
    def tags(self) -> list[str]:
        return list(self.meta.get("tags", []))

    @property
    def is_draft(self) -> bool:
        return bool(self.meta.get("draft", False))


def discover_papers() -> list[Paper]:
    papers: list[Paper] = []
    if not PAPERS_DIR.exists():
        return papers
    for child in sorted(PAPERS_DIR.iterdir()):
        if not child.is_dir():
            continue
        main_tex = child / "main.tex"
        if not main_tex.exists():
            print(f"[skip] {child.name}: no main.tex", file=sys.stderr)
            continue
        meta_path = child / "meta.yml"
        meta: dict[str, Any] = {}
        if meta_path.exists():
            with meta_path.open("r", encoding="utf-8") as fh:
                meta = yaml.safe_load(fh) or {}
        meta.setdefault("slug", child.name)
        papers.append(Paper(slug=child.name, src_dir=child, meta=meta))
    return papers


def run(cmd: list[str], cwd: Path) -> None:
    print(f"  $ {' '.join(cmd)}  (cwd={cwd})")
    proc = subprocess.run(cmd, cwd=str(cwd))
    if proc.returncode != 0:
        raise SystemExit(f"command failed: {' '.join(cmd)} (exit {proc.returncode})")


def _make_placeholder_png(path: Path, label: str, w: int = 1200, h: int = 600) -> None:
    img = Image.new("RGB", (w, h), color=(245, 245, 245))
    draw = ImageDraw.Draw(img)
    for i in range(6):
        draw.rectangle([i, i, w - 1 - i, h - 1 - i], outline=(200, 50, 50))
    font = None
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "DejaVuSans-Bold.ttf",
    ):
        try:
            font = ImageFont.truetype(candidate, 36)
            break
        except (OSError, IOError):
            continue
    if font is None:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), label, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((w - tw) / 2, (h - th) / 2), label, fill=(180, 30, 30), font=font)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "PNG")


def ensure_figures(work_dir: Path) -> list[str]:
    """Scan main.tex for \\includegraphics references; create labeled placeholders for missing files."""
    tex_path = work_dir / "main.tex"
    if not tex_path.exists():
        return []
    tex = tex_path.read_text(encoding="utf-8", errors="ignore")
    created: list[str] = []
    for raw in INCLUDE_GFX_RE.findall(tex):
        ref = raw.strip()
        candidates: list[str] = [ref]
        if "." not in Path(ref).name:
            candidates.extend(f"{ref}{ext}" for ext in GFX_EXT_FALLBACKS)
        if any((work_dir / c).exists() for c in candidates):
            continue
        target = work_dir / (ref if "." in Path(ref).name else f"{ref}.png")
        _make_placeholder_png(target, label=f"MISSING: {ref}")
        created.append(ref)
    if created:
        print(f"  [warn] generated placeholders for missing figures: {', '.join(created)}")
    return created


def build_pdf(paper: Paper, out_dir: Path) -> Path | None:
    """Compile main.tex -> PDF via latexmk. Returns dist path or None on skip."""
    work = out_dir / "_pdf_build"
    work.mkdir(parents=True, exist_ok=True)
    for src in paper.src_dir.iterdir():
        if src.is_file():
            shutil.copy2(src, work / src.name)
    ensure_figures(work)
    run(
        [
            "latexmk",
            "-pdf",
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-file-line-error",
            "main.tex",
        ],
        cwd=work,
    )
    pdf_src = work / "main.pdf"
    if not pdf_src.exists():
        return None
    pdf_dst = out_dir / "paper.pdf"
    shutil.move(str(pdf_src), str(pdf_dst))
    shutil.rmtree(work, ignore_errors=True)
    return pdf_dst


def build_html(paper: Paper, out_dir: Path) -> Path | None:
    """Convert main.tex -> HTML via LaTeXML + latexmlpost."""
    work = out_dir / "_html_build"
    work.mkdir(parents=True, exist_ok=True)
    for src in paper.src_dir.iterdir():
        if src.is_file():
            shutil.copy2(src, work / src.name)
    ensure_figures(work)
    xml_path = work / "main.xml"
    run(
        [
            "latexml",
            "--dest",
            str(xml_path),
            "--includestyles",
            "main.tex",
        ],
        cwd=work,
    )
    html_path = out_dir / "index.html"
    run(
        [
            "latexmlpost",
            "--dest",
            str(html_path),
            "--format=html5",
            "--mathtex",
            "--javascript=https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-mml-chtml.js",
            "--css=paper.css",
            str(xml_path),
        ],
        cwd=work,
    )
    css_src = STATIC_DIR / "paper.css"
    if css_src.exists():
        shutil.copy2(css_src, out_dir / "paper.css")
    shutil.rmtree(work, ignore_errors=True)
    return html_path if html_path.exists() else None


def render_index(env: Environment, papers: list[Paper]) -> None:
    template = env.get_template("index.html")
    visible = [p for p in papers if not p.is_draft]
    html = template.render(papers=visible, site_title="subtanh — papers")
    (DIST_DIR / "index.html").write_text(html, encoding="utf-8")
    css_src = STATIC_DIR / "site.css"
    if css_src.exists():
        shutil.copy2(css_src, DIST_DIR / "site.css")


def render_paper_landing(env: Environment, paper: Paper, out_dir: Path) -> None:
    """Render paper landing page (paper.html) with abstract + links to HTML/PDF."""
    template = env.get_template("paper.html")
    html = template.render(paper=paper)
    (out_dir / "paper.html").write_text(html, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-pdf", action="store_true", help="skip PDF compilation")
    parser.add_argument("--skip-html", action="store_true", help="skip HTML compilation")
    parser.add_argument("--only", help="build only this slug")
    args = parser.parse_args()

    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "papers").mkdir(parents=True, exist_ok=True)
    (DIST_DIR / ".nojekyll").write_text("", encoding="utf-8")

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )

    papers = discover_papers()
    if args.only:
        papers = [p for p in papers if p.slug == args.only]
    if not papers:
        print("no papers found", file=sys.stderr)
        return 1

    for paper in papers:
        print(f"[build] {paper.slug}: {paper.title}")
        if paper.is_draft:
            print(f"  draft — skipping artifacts")
            continue
        out_dir = DIST_DIR / "papers" / paper.slug
        out_dir.mkdir(parents=True, exist_ok=True)
        if not args.skip_pdf:
            build_pdf(paper, out_dir)
        if not args.skip_html:
            build_html(paper, out_dir)
        render_paper_landing(env, paper, out_dir)

    render_index(env, papers)
    print(f"[done] dist -> {DIST_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
