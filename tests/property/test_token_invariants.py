# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Property tests for token estimation and truncation.

``estimate_text_tokens`` is a contract the context assembler budgets against:
its weights are ASCII 1/4 token per character, CJK 1.5 tokens per character
(6 quarter-units), and other astral characters 2 tokens (8 quarter-units).  A
cache or a fast path must not change that contract, because a cheaper estimate
would silently overflow a caller's budget.
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from openviking.utils.token_estimation import (
    estimate_text_tokens,
    truncate_text_to_token_budget,
)


def _reference_units(text: str) -> int:
    """Straightforward version of the documented weights, used as an oracle."""
    units = 0
    for char in text:
        code_point = ord(char)
        if 0x4E00 <= code_point <= 0x9FFF:
            units += 6
        elif code_point < 0x1100:
            units += 1
        elif (
            code_point <= 0x11FF
            or 0x3000 <= code_point <= 0x30FF
            or 0x3130 <= code_point <= 0x318F
            or 0x31F0 <= code_point <= 0x31FF
            or 0x3400 <= code_point <= 0x4DBF
            or 0xAC00 <= code_point <= 0xD7AF
            or 0xF900 <= code_point <= 0xFAFF
            or 0xFF00 <= code_point <= 0xFFEF
            or 0x20000 <= code_point <= 0x2EBEF
        ):
            units += 6
        elif code_point > 0xFFFF:
            units += 8
        else:
            units += 1
    return (units + 3) // 4


_UNICODE_TEXT = st.text(
    alphabet=st.characters(min_codepoint=0, max_codepoint=0x10FFFF),
    max_size=500,
)


@settings(max_examples=500, deadline=None)
@given(text=_UNICODE_TEXT)
def test_estimate_matches_documented_weights(text: str) -> None:
    assert estimate_text_tokens(text) == _reference_units(text)


@settings(max_examples=300, deadline=None)
@given(text=_UNICODE_TEXT, budget=st.integers(min_value=0, max_value=200))
def test_truncation_never_exceeds_the_budget(text: str, budget: int) -> None:
    truncated = truncate_text_to_token_budget(text, budget)

    assert estimate_text_tokens(truncated) <= budget


@settings(max_examples=300, deadline=None)
@given(text=_UNICODE_TEXT, budget=st.integers(min_value=0, max_value=200))
def test_truncation_is_idempotent(text: str, budget: int) -> None:
    once = truncate_text_to_token_budget(text, budget)
    twice = truncate_text_to_token_budget(once, budget)

    assert twice == once


@settings(max_examples=300, deadline=None)
@given(text=_UNICODE_TEXT, budget=st.integers(min_value=1, max_value=200))
def test_truncation_keeps_text_that_already_fits(text: str, budget: int) -> None:
    if estimate_text_tokens(text) <= budget:
        assert truncate_text_to_token_budget(text, budget) == text
