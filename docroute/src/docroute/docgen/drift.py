"""Docs drift checks. Returns a list of problems; empty means the site is sound."""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from .. import spec
from .generate import build_pages

SIX = ["## HTTP method", "## Description", "## Headers", "## Parameters", "## Request examples", "## Responses"]
_MD_LINK = re.compile(r"\]\(([^)#\s]+)\)")


def lint_pages(pages: dict[str, str]) -> list[str]:
    problems: list[str] = []
    for e in spec.ENDPOINTS:
        text = pages.get(f"reference/endpoints/{e.id}.md", "")
        for h in SIX:
            if h not in text:
                problems.append(f"endpoint page {e.id}: missing section {h!r}")
        if "### Success" not in text or "### Failure" not in text:
            problems.append(f"endpoint page {e.id}: responses need Success and Failure examples")
        for r in e.responses:
            if r.error_code and f"`{r.error_code}`" not in text:
                problems.append(f"endpoint page {e.id}: error {r.error_code} documented in spec but not on the page")
    errors_page = pages.get("reference/errors.md", "")
    for er in spec.ERRORS:
        if f"`{er.code}`" not in errors_page:
            problems.append(f"errors page: code {er.code} missing")
    for path, text in pages.items():
        if path.endswith(".md"):
            if not text.startswith("# "):
                problems.append(f"{path}: must start with an H1")
            for link in _MD_LINK.findall(text):
                if link.startswith(("http://", "https://", "mailto:")):
                    continue
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), link))
                if target not in pages:
                    problems.append(f"{path}: dead link {link}")
    for link in _MD_LINK.findall(pages.get("llms.txt", "")):
        if link not in pages:
            problems.append(f"llms.txt: dead link {link}")
    return problems


def check_site(docs_dir: str | Path) -> list[str]:
    root = Path(docs_dir)
    fresh = build_pages()
    problems = lint_pages(fresh)
    if not root.is_dir():
        return problems + [f"{root} does not exist; run `python -m docroute docs build`"]
    for rel, text in fresh.items():
        p = root / rel
        if not p.is_file():
            problems.append(f"{rel}: missing on disk")
        elif p.read_text(encoding="utf-8") != text:
            problems.append(f"{rel}: differs from a fresh build (docs drifted from the code)")
    on_disk = {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
    for rel in sorted(on_disk - set(fresh)):
        problems.append(f"{rel}: stale file not produced by the generator")
    return problems
