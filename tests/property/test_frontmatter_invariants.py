# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Property tests for markdown frontmatter parsing.

#6819 fixed CRLF frontmatter being missed; #5734 fixed a nested `title` key
renaming the document. The generalized invariant is that frontmatter is parsed
into metadata exactly when it is a YAML mapping at the start of the file, that
the body after it is preserved byte for byte, and that line endings do not
change the result.
"""

from __future__ import annotations

import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from openviking.parse.parsers.markdown import MarkdownParser

_KEY = st.from_regex(r"[a-z][a-z0-9_]{0,12}", fullmatch=True)
_SCALAR = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd", "Zs")),
    min_size=1,
    max_size=40,
).filter(lambda value: value.strip() == value and "\n" not in value)
_FRONTMATTER = st.dictionaries(_KEY, _SCALAR, min_size=1, max_size=6)
_BODY = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Nd", "Lo", "Zs", "Po")),
    min_size=0,
    max_size=200,
).filter(lambda value: not value.startswith("---"))


@settings(max_examples=300, deadline=None)
@given(frontmatter=_FRONTMATTER, body=_BODY, crlf=st.booleans())
def test_frontmatter_is_parsed_and_body_preserved(
    frontmatter: dict[str, str], body: str, crlf: bool
) -> None:
    document = "---\n" + yaml.safe_dump(frontmatter, sort_keys=True) + "---\n" + body
    if crlf:
        document = document.replace("\n", "\r\n")

    stripped, parsed = MarkdownParser()._extract_frontmatter(document)

    assert parsed == frontmatter
    assert stripped == body


@settings(max_examples=100, deadline=None)
@given(
    nested=st.dictionaries(
        _KEY,
        st.dictionaries(_KEY, _SCALAR, min_size=1, max_size=3),
        min_size=1,
        max_size=3,
    )
)
def test_nested_frontmatter_does_not_change_the_body(
    nested: dict[str, dict[str, str]],
) -> None:
    body = "# Topic\n\ncontent\n"
    document = "---\n" + yaml.safe_dump(nested, sort_keys=True) + "---\n" + body

    stripped, parsed = MarkdownParser()._extract_frontmatter(document)

    assert parsed == nested
    assert stripped == body


@settings(max_examples=100, deadline=None)
@given(body=_BODY)
def test_text_without_frontmatter_is_untouched(body: str) -> None:
    stripped, parsed = MarkdownParser()._extract_frontmatter(body)

    assert stripped == body
    assert parsed is None
