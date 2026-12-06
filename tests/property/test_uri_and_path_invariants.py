# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Property tests for path and URI invariants.

The examples here generalize bugs that were fixed one input at a time:

* #5328 normalized storage URIs and made CJK path segments safe.
* #4517 defused Win32 device names in URI segments.
* The path-safety helpers reject traversal independent of the host OS.

Each test states the invariant, not a particular string.
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from openviking.utils.path_safety import (
    normalize_storage_target_uri,
    safe_join_viking_uri,
    sanitize_relative_viking_path,
)
from openviking_cli.utils.uri import VikingURI

_SEGMENT_ALPHABET = st.text(
    alphabet=st.characters(
        whitelist_categories=("Ll", "Lu", "Nd", "Lo", "Zs"),
        blacklist_characters="\x00/\\?#",
    ),
    min_size=1,
    max_size=24,
).filter(lambda value: value.strip() and value not in {".", ".."})

_SAFE_REL_PATH = st.lists(_SEGMENT_ALPHABET, min_size=1, max_size=5).map("/".join)


@settings(max_examples=300, deadline=None)
@given(_SAFE_REL_PATH)
def test_sanitize_relative_path_is_idempotent_and_forward_slashed(path: str) -> None:
    once = sanitize_relative_viking_path(path)
    twice = sanitize_relative_viking_path(once)

    assert once == twice
    assert "\\" not in once
    assert not once.startswith("/")
    assert ".." not in once.split("/")


@pytest.mark.parametrize(
    "path",
    [
        "/etc/passwd",
        "\\windows\\system32",
        "C:/Users/example",
        "docs/../../etc/passwd",
        "..",
        "docs/..",
        "docs/%2e%2e/secret",
        "docs/%2Fetc",
        "docs/%5cetc",
        "",
    ],
)
def test_relative_path_rejects_traversal(path: str) -> None:
    with pytest.raises(ValueError):
        sanitize_relative_viking_path(path)


@settings(max_examples=200, deadline=None)
@given(st.lists(_SEGMENT_ALPHABET, min_size=1, max_size=4))
def test_storage_uri_normalization_is_idempotent(segments: list[str]) -> None:
    uri = "viking://resources/" + "/".join(segments)

    once = normalize_storage_target_uri(uri)
    twice = normalize_storage_target_uri(once)

    assert once == twice
    assert once.startswith("viking://resources/")
    # Normalization must not invent or drop path levels.
    assert once.count("/") == uri.count("/")


@settings(max_examples=200, deadline=None)
@given(_SAFE_REL_PATH)
def test_safe_join_stays_under_the_base(rel_path: str) -> None:
    base = "viking://user/u1/resources/project"

    joined = safe_join_viking_uri(base, rel_path)

    assert joined == f"{base}/{sanitize_relative_viking_path(rel_path)}"
    assert joined.startswith(f"{base}/")
    assert ".." not in joined[len(base) :].split("/")


@settings(max_examples=500, deadline=None)
@given(st.text(min_size=1, max_size=80))
def test_sanitize_segment_never_returns_empty_or_reserved(value: str) -> None:
    segment = VikingURI.sanitize_segment(value)

    assert segment
    assert "/" not in segment
    assert "\\" not in segment
    assert segment == VikingURI.sanitize_segment(segment)
    assert segment.split(".", 1)[0].rstrip(" .").upper() not in {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
