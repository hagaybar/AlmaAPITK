"""The README's "What can I do with it?" table names only methods and docs pages
that exist (issue #347), so it cannot advertise something the library lacks."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import almaapitk
from almaapitk import aio

ROOT = Path(__file__).resolve().parents[2]
DOCS_URL = "https://hagaybar.github.io/AlmaAPITK/"


def _table() -> str:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    start = text.index("## What can I do with it?")
    return text[start:text.index("\n## ", start + 1)]


def _methods() -> list[str]:
    return sorted(set(re.findall(r"`([A-Za-z]+\.[a-z_]+)`", _table())))


def _pages() -> list[str]:
    return sorted(set(re.findall(re.escape(DOCS_URL) + r"([a-z/-]+?)/?\)", _table())))


def test_table_is_not_empty():
    assert len(_methods()) >= 10 and _pages()


@pytest.mark.parametrize("name", _methods())
def test_method_exists(name):
    owner, method = name.split(".")
    cls = getattr(almaapitk, owner, None)
    assert cls is not None, f"{owner} is not exported by almaapitk"
    assert callable(getattr(cls, method, None)), f"{name} does not exist"


def test_bulk_call_exists():
    assert "`bulk_call`" in _table() and callable(aio.bulk_call)


@pytest.mark.parametrize("page", _pages())
def test_docs_link_points_to_a_page(page):
    assert (ROOT / "docs" / "site" / f"{page}.md").exists(), f"no docs page for {page}"
