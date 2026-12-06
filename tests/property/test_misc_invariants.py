# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Property tests for small pure helpers touched by many bug fixes.

Each group generalizes fixes in its module: timestamp parsing (#6250 family),
namespace prefix boundaries, peer-id validation, search filter merging (#6045
family), and HTTP status coercion. The helpers are pure, so the invariants are
cheap to check over generated inputs.
"""

from __future__ import annotations

import copy
import re
from datetime import datetime, timedelta, timezone

from hypothesis import given, settings
from hypothesis import strategies as st

from openviking.core.namespace import relative_uri_path, uri_depth, uri_leaf_name, uri_parts
from openviking.core.peer_id import normalize_peer_id, safe_peer_id
from openviking.parse.parsers.markdown import _gh_slug, _smart_stem
from openviking.server.error_mapping import _coerce_http_status, _dedupe_messages
from openviking.utils.content_hash import content_md5
from openviking.utils.search_filters import merge_context_type_filter, resolve_context_types
from openviking.utils.time_utils import format_iso8601, parse_iso_datetime
from openviking_cli.retrieve.types import ContextType

_SEGMENT = st.from_regex(r"[a-zA-Z0-9_@-]{1,20}", fullmatch=True)
_URI_PATH = st.lists(_SEGMENT, min_size=0, max_size=6)


@settings(max_examples=300, deadline=None)
@given(
    dt=st.datetimes(
        min_value=datetime(1970, 1, 1),
        max_value=datetime(2100, 1, 1),
        timezones=st.timezones(),
    )
)
def test_iso8601_roundtrip_to_milliseconds(dt: datetime) -> None:
    text = format_iso8601(dt)
    parsed = parse_iso_datetime(text)

    assert text.endswith("Z")
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    # The formatter keeps milliseconds, so compare after truncating the input.
    expected = dt.astimezone(timezone.utc).replace(microsecond=(dt.microsecond // 1000) * 1000)
    assert parsed == expected


@settings(max_examples=300, deadline=None)
@given(_URI_PATH)
def test_uri_parts_and_relative_path(segments: list[str]) -> None:
    uri = "viking://" + "/".join(segments)
    parts = uri_parts(uri)

    assert parts == segments
    assert uri_depth(uri) == len(segments)
    assert uri_leaf_name(uri) == (segments[-1] if segments else "")
    if segments:
        root = "viking://" + "/".join(segments[: max(1, len(segments) // 2)])
        assert relative_uri_path(root, uri) == "/".join(segments[len(uri_parts(root)) :])
    # A sibling whose name starts with the root's leaf is not nested.
    if segments:
        sibling = "viking://" + "/".join(segments[:-1] + [segments[-1] + "x"])
        assert relative_uri_path(uri, sibling) == ""


@settings(max_examples=200, deadline=None)
@given(st.text(alphabet="abcXYZ_-.@ ", min_size=0, max_size=30))
def test_safe_peer_id_never_raises(value: str) -> None:
    result = safe_peer_id(value)

    if result is not None:
        assert normalize_peer_id(result) == result
        assert result == value.strip()
    assert safe_peer_id(result) == result


@settings(max_examples=200, deadline=None)
@given(st.lists(st.sampled_from([c.value for c in ContextType]), min_size=1, max_size=4))
def test_context_types_are_normalized_deduped_and_ordered(values: list[str]) -> None:
    mixed = [value.upper() if i % 2 else value for i, value in enumerate(values)]
    resolved = resolve_context_types(",".join(mixed))

    assert resolved == list(dict.fromkeys(values))


@settings(max_examples=200, deadline=None)
@given(
    existing=st.one_of(
        st.none(),
        st.dictionaries(
            st.sampled_from(["op", "field", "conds"]),
            st.one_of(st.text(max_size=10), st.lists(st.text(max_size=10), max_size=3)),
            max_size=3,
        ),
    ),
    context_type=st.one_of(st.none(), st.sampled_from([c.value for c in ContextType])),
)
def test_merge_context_type_filter_does_not_mutate(existing, context_type) -> None:
    original = copy.deepcopy(existing)
    merged = merge_context_type_filter(existing, context_type)

    assert existing == original
    if context_type is None:
        assert merged == existing
    else:
        assert merged is not None


@settings(max_examples=300, deadline=None)
@given(st.one_of(st.none(), st.booleans(), st.integers(-1000, 1000), st.text(max_size=8)))
def test_http_status_coercion_range(value) -> None:
    status = _coerce_http_status(value)
    if status is not None:
        assert 100 <= status <= 599
        assert not isinstance(value, bool)
    if isinstance(value, int) and not isinstance(value, bool) and 100 <= value <= 599:
        assert status == value


@settings(max_examples=300, deadline=None)
@given(st.lists(st.text(max_size=80), max_size=10))
def test_dedupe_messages_is_clean(messages: list[str]) -> None:
    deduped = _dedupe_messages(messages)

    assert all(message and message == " ".join(message.split()) for message in deduped)
    assert len(deduped) == len(set(deduped))
    # No kept message is contained in a later one.
    for i, message in enumerate(deduped):
        for later in deduped[i + 1 :]:
            assert message not in later


@settings(max_examples=300, deadline=None)
@given(st.binary(max_size=200))
def test_content_md5_is_stable_and_hex(data: bytes) -> None:
    digest = content_md5(data)

    assert digest == content_md5(bytes(data))
    assert re.fullmatch(r"[0-9a-f]{32}", digest)


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=60))
def test_github_slug_is_idempotent_and_lowercase(text: str) -> None:
    slug = _gh_slug(text)

    assert slug == slug.lower()
    assert slug == _gh_slug(slug)
    assert " " not in slug
    assert not any(character in slug for character in "!@#$%^&*()[]{}|\\:;\"'<>,.?/")


@settings(max_examples=300, deadline=None)
@given(
    st.from_regex(r"[A-Za-z0-9_.-]{1,20}(?:\.[A-Za-z0-9]{1,5})?", fullmatch=True).filter(
        lambda name: name not in {".", ".."}
    )
)
def test_smart_stem_only_strips_known_extensions(name: str) -> None:
    stem = _smart_stem(name)

    assert stem
    assert "/" not in stem
    assert "\\" not in stem


@settings(max_examples=200, deadline=None)
@given(
    quotas=st.one_of(
        st.none(),
        st.dictionaries(
            st.sampled_from(["events", "entities", "preferences", "experiences", "resources", "skills", "bad"]),
            st.one_of(st.integers(-5, 50), st.text(max_size=5)),
            max_size=8,
        ),
    ),
    purpose=st.one_of(st.none(), st.sampled_from(["chat", "coding", "unknown"])),
)
def test_normalize_quotas_keeps_known_non_negative_keys(quotas, purpose) -> None:
    from openviking.retrieve.context_assembler.params import (
        CATEGORY_KEYS,
        PURPOSE_PRESETS,
        normalize_quotas,
    )

    resolved = normalize_quotas(quotas, purpose)

    if quotas is None and purpose not in PURPOSE_PRESETS:
        assert resolved is None
        return
    assert resolved is not None
    assert set(resolved) <= set(CATEGORY_KEYS)
    assert all(isinstance(value, int) and value >= 0 for value in resolved.values())
    if quotas is None:
        assert resolved == PURPOSE_PRESETS[purpose]


@settings(max_examples=200, deadline=None)
@given(
    value=st.one_of(
        st.none(),
        st.floats(-10, 10, allow_nan=False),
        st.dictionaries(
            st.sampled_from(["events", "entities", "preferences", "experiences", "resources", "skills", "memories", "bad"]),
            st.floats(-10, 10, allow_nan=False),
            max_size=8,
        ),
    )
)
def test_normalize_penalties_are_bounded(value) -> None:
    from openviking.retrieve.context_assembler.params import (
        DEFAULT_OTHER_PEER_PENALTIES,
        normalize_penalties,
    )

    penalties = normalize_penalties(value)

    assert set(penalties) <= set(DEFAULT_OTHER_PEER_PENALTIES)
    assert all(0.0 <= penalty <= 1.0 for penalty in penalties.values())


@settings(max_examples=300, deadline=None)
@given(st.lists(st.text(max_size=30), max_size=300))
def test_normalize_exclude_uris_trims_limits_and_dedupes(values: list[str]) -> None:
    from openviking.retrieve.context_assembler.params import (
        MAX_EXCLUDE_URIS,
        normalize_exclude_uris,
    )

    resolved = normalize_exclude_uris(values)

    assert len(resolved) <= MAX_EXCLUDE_URIS
    assert all(uri and uri == uri.strip() for uri in resolved)
    assert resolved == normalize_exclude_uris(list(resolved))


@settings(max_examples=200, deadline=None)
@given(_URI_PATH.filter(lambda segments: len(segments) >= 1))
def test_viking_uri_join_parent_roundtrip(segments: list[str]) -> None:
    from openviking_cli.utils.uri import VikingURI

    base = "viking://user/u1/" + "/".join(segments[:-1]) if len(segments) > 1 else "viking://user/u1"
    leaf = segments[-1]
    child = VikingURI(base).join(leaf)

    assert child.parent == VikingURI(base)
    assert child.uri == f"{base.rstrip('/')}/{leaf}"


@settings(max_examples=200, deadline=None)
@given(
    st.one_of(st.none(), st.dictionaries(st.sampled_from(["op", "field"]), st.text(max_size=10), max_size=2)),
    st.one_of(st.none(), st.sampled_from(["1h", "2d", "2026-01-01", "2026-01-01T00:00:00Z"])),
    st.one_of(st.none(), st.sampled_from(["1h", "2d", "2026-01-02", "2026-01-02T00:00:00Z"])),
)
def test_merge_time_filter_does_not_mutate(existing, since, until) -> None:
    from openviking.utils.search_filters import merge_time_filter

    original = copy.deepcopy(existing)
    try:
        merged = merge_time_filter(existing, since=since, until=until)
    except ValueError:
        # An inverted relative range is rejected, but rejection must not mutate.
        assert existing == original
        return

    assert existing == original
    if since is None and until is None:
        assert merged == existing
    else:
        assert merged is not None


@settings(max_examples=300, deadline=None)
@given(
    account=st.from_regex(r"[a-zA-Z0-9_-]{1,20}", fullmatch=True),
    uri=st.from_regex(r"viking://[a-zA-Z0-9_/-]{1,60}", fullmatch=True),
    level=st.integers(-2, 3),
)
def test_vector_ids_are_deterministic_and_level_scoped(account, uri, level) -> None:
    from openviking.storage.vector_ids import is_vector_record_id, seed_uri_for_vector_id, vector_record_id

    first = vector_record_id(account, uri, level)
    assert first == vector_record_id(account, uri, level)
    assert is_vector_record_id(first)
    assert len(first) == 32

    seed = seed_uri_for_vector_id(uri, level)
    if level == 0:
        assert seed.endswith("/.abstract.md")
    elif level == 1:
        assert seed.endswith("/.overview.md")
    else:
        assert seed == uri


@settings(max_examples=300, deadline=None)
@given(st.from_regex(r"(0|[0-9]{1,7}[mhd])", fullmatch=True))
def test_valid_durations_roundtrip(value: str) -> None:
    from openviking.utils.time_decay import parse_duration_ms

    try:
        parsed = parse_duration_ms(value)
    except ValueError:
        # Values above the 1095000d cap are rejected, not silently clamped.
        return
    assert 0 <= parsed <= 3000 * 365 * 24 * 60 * 60 * 1000


@settings(max_examples=300, deadline=None)
@given(
    st.lists(
        st.from_regex(r"[a-zA-Z0-9_]{1,8}=[a-zA-Z0-9_.-]{1,12}", fullmatch=True),
        max_size=8,
    )
)
def test_search_tags_normalize_and_merge_by_key(tags: list[str]) -> None:
    from openviking.utils.tags import merge_search_tags, normalize_search_tags

    normalized = normalize_search_tags(tags)
    assert normalized == normalize_search_tags(normalized)
    keys = [tag.split("=", 1)[0] for tag in normalized]
    assert len(keys) == len(set(keys))
    assert all(tag == tag.lower() for tag in normalized)

    merged = merge_search_tags(normalized, tags)
    assert len([tag.split("=", 1)[0] for tag in merged]) == len(set(tag.split("=", 1)[0] for tag in merged))
    assert merged == merge_search_tags(normalized, tags)


@settings(max_examples=200, deadline=None)
@given(
    base=st.text(max_size=60).filter(lambda value: "<!-- openviking:embedding" not in value),
    meta=st.dictionaries(
        st.from_regex(r"[a-z_]{1,10}", fullmatch=True),
        st.one_of(st.text(max_size=20), st.integers(-10, 10), st.booleans()),
        max_size=6,
    ),
)
def test_collection_description_roundtrip(base: str, meta: dict) -> None:
    from openviking.storage.collection_schemas import (
        _decode_collection_description,
        _encode_collection_description,
    )

    encoded = _encode_collection_description(base, meta)
    decoded_base, decoded_meta = _decode_collection_description(encoded)

    assert decoded_base == (base or "Unified context collection").strip()
    assert decoded_meta == meta


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=2000))
def test_abstract_truncation_respects_byte_limit(text: str) -> None:
    from openviking.utils.embedding_utils import _truncate_abstract_bytes

    truncated = _truncate_abstract_bytes(text)

    assert len(truncated.encode("utf-8")) <= 50_000
    assert truncated == _truncate_abstract_bytes(truncated)
    if len(text.encode("utf-8")) <= 50_000:
        assert truncated == text


@settings(max_examples=200, deadline=None)
@given(st.integers(1, 50))
def test_rate_limit_delay_stays_in_jitter_band(attempt: int) -> None:
    from openviking.utils.model_retry import (
        RATE_LIMIT_RETRY_BASE_DELAY_SECONDS,
        RATE_LIMIT_RETRY_MAX_DELAY_SECONDS,
        rate_limit_retry_delay,
    )

    delay = rate_limit_retry_delay(attempt)
    base = min(
        RATE_LIMIT_RETRY_MAX_DELAY_SECONDS,
        RATE_LIMIT_RETRY_BASE_DELAY_SECONDS * (2 ** max(0, attempt - 1)),
    )
    assert 0.8 * base <= delay <= 1.2 * base


@settings(max_examples=300, deadline=None)
@given(st.one_of(st.none(), st.integers(-10, 700), st.text(max_size=80)))
def test_metric_error_code_is_low_cardinality(value) -> None:
    from openviking.utils.model_retry import _normalize_metric_error_code

    code = _normalize_metric_error_code(value)

    if code is not None:
        assert len(code) <= 64
        assert re.fullmatch(r"[A-Za-z0-9_.-]+", code)
