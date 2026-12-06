# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0

"""Shared conservative token estimation helpers."""

from __future__ import annotations

from typing import Any


_NATIVE_ESTIMATOR: Any = None
_NATIVE_ESTIMATOR_LOADED = False
# Below this length the PyO3 call overhead can exceed the Python loop itself;
# real context fragments are much longer, so the native path pays off there.
_NATIVE_MIN_CHARS = 64


def _load_native_estimator() -> Any:
    """Load the Rust estimator once, or return None when the extension is absent."""
    global _NATIVE_ESTIMATOR, _NATIVE_ESTIMATOR_LOADED
    if _NATIVE_ESTIMATOR_LOADED:
        return _NATIVE_ESTIMATOR
    _NATIVE_ESTIMATOR_LOADED = True
    try:
        import ragfs_python

        _NATIVE_ESTIMATOR = getattr(ragfs_python, "estimate_text_tokens", None)
    except Exception:
        try:
            from openviking.pyagfs import _load_rust_module

            _NATIVE_ESTIMATOR = getattr(_load_rust_module(), "estimate_text_tokens", None)
        except Exception:
            _NATIVE_ESTIMATOR = None
    return _NATIVE_ESTIMATOR


def estimate_text_tokens(text: str | None) -> int:
    """Estimate tokens with a CJK-aware fallback."""
    if not text:
        return 0
    if text.isascii():
        return (len(text) + 3) // 4
    if len(text) >= _NATIVE_MIN_CHARS:
        native = _load_native_estimator()
        if native is not None:
            try:
                return int(native(text))
            except Exception:
                # Lone surrogates and other non-UTF-8 Python strings fall back to
                # the pure-Python path so the estimate stays defined.
                pass
    return _estimate_text_tokens_py(text)


def _estimate_text_tokens_py(text: str) -> int:
    """Pure-Python implementation; also the oracle for the native fast path."""
    # Count quarter-token units to avoid a float sum and helper calls for every
    # character. The weights remain exactly the same: ordinary BMP characters
    # are 1 unit, CJK characters are 6, and other astral characters are 8.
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


def estimate_serialized_tokens(value: Any) -> int:
    """Estimate tokens for already-structured prompt-like values."""
    if value is None:
        return 0
    if isinstance(value, str):
        return estimate_text_tokens(value)
    return estimate_text_tokens(str(value))


def truncate_text_to_token_budget(
    text: str,
    max_tokens: int,
    *,
    marker: str = "\n…\n",
    head_ratio: float = 0.75,
) -> str:
    """Fit text to a conservative token budget while retaining its head and tail."""
    if not text or estimate_text_tokens(text) <= max_tokens:
        return text
    if max_tokens <= 0:
        return ""

    marker_tokens = estimate_text_tokens(marker)
    if marker_tokens >= max_tokens:
        marker = ""
        marker_tokens = 0

    content_tokens = max_tokens - marker_tokens
    bounded_head_ratio = min(max(head_ratio, 0.0), 1.0)
    head_tokens = int(content_tokens * bounded_head_ratio)
    tail_tokens = content_tokens - head_tokens

    def _prefix_length(value: str, budget: int) -> int:
        low = 0
        high = len(value)
        while low < high:
            mid = (low + high + 1) // 2
            if estimate_text_tokens(value[:mid]) <= budget:
                low = mid
            else:
                high = mid - 1
        return low

    head_end = _prefix_length(text, head_tokens)
    remaining = text[head_end:]
    tail_length = _prefix_length(remaining[::-1], tail_tokens)
    tail = remaining[len(remaining) - tail_length :] if tail_length else ""
    return text[:head_end].rstrip() + marker + tail.lstrip()
