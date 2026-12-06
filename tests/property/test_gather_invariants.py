# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Property tests for candidate gathering and ranking.

#5255 requires one entry per skill package; #5627 requires exclusion to match a
subtree, not a raw string prefix.  These tests state the underlying invariants
for the pure helpers rather than replaying those two inputs.
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from openviking.retrieve.context_assembler.gather import (
    _dedupe_candidates,
    dedupe_keep_best,
    origin_for_uri,
    strip_level_suffix,
)
from openviking.server.identity import RequestContext, Role
from openviking_cli.session.user_id import UserIdentifier


def _ctx(peer: str | None = None) -> RequestContext:
    return RequestContext(
        user=UserIdentifier("default", "u1"),
        role=Role.USER,
        actor_peer_id=peer,
    )


def _candidate(base_uri: str, score: float) -> object:
    from openviking.retrieve.context_assembler.gather import Candidate

    return Candidate(
        uri=base_uri,
        base_uri=base_uri,
        category="skills",
        score=score,
        ranked_score=score,
        level=2,
        abstract="",
        origin="self",
        is_directory=False,
        read_ctx=_ctx(),
    )


_SEGMENT = st.from_regex(r"[a-z][a-z0-9_-]{0,10}", fullmatch=True)


@settings(max_examples=300, deadline=None)
@given(st.lists(_SEGMENT, min_size=1, max_size=6))
def test_level_suffix_strips_only_sidecars(segments: list[str]) -> None:
    base = "viking://user/u1/memories/events/" + "/".join(segments)

    assert strip_level_suffix(base) == (base, False)
    assert strip_level_suffix(f"{base}/.abstract.md") == (base, True)
    assert strip_level_suffix(f"{base}/.overview.md") == (base, True)
    assert strip_level_suffix(f"{base}/") == (base, False)


@settings(max_examples=300, deadline=None)
@given(
    peer=st.one_of(st.none(), _SEGMENT),
    target=st.one_of(st.none(), _SEGMENT),
    suffix=st.lists(_SEGMENT, min_size=1, max_size=4),
)
def test_origin_respects_peer_path_boundaries(
    peer: str | None, target: str | None, suffix: list[str]
) -> None:
    user_root = "viking://user/u1"
    if target is None:
        uri = f"{user_root}/memories/events/" + "/".join(suffix)
        assert origin_for_uri(uri, peer, user_root) == "self"
        return

    uri = f"{user_root}/peers/{target}/memories/events/" + "/".join(suffix)
    expected = "actor_peer" if peer == target else "other_peer"
    assert origin_for_uri(uri, peer, user_root) == expected


@settings(max_examples=300, deadline=None)
@given(
    base_uris=st.lists(_SEGMENT, min_size=1, max_size=12),
    scores=st.lists(st.floats(0, 1, allow_nan=False), min_size=1, max_size=12),
)
def test_skill_dedupe_keeps_best_and_order(
    base_uris: list[str], scores: list[float]
) -> None:
    candidates = [
        _candidate(f"viking://user/u1/skills/{uri}", scores[i % len(scores)])
        for i, uri in enumerate(base_uris)
    ]

    deduped = _dedupe_candidates(candidates)

    assert len({candidate.base_uri for candidate in deduped}) == len(deduped)
    order = list(dict.fromkeys(candidate.base_uri for candidate in candidates))
    assert [candidate.base_uri for candidate in deduped] == order
    for uri in order:
        best = max(c.score for c in candidates if c.base_uri == uri)
        assert next(c.score for c in deduped if c.base_uri == uri) == best


@settings(max_examples=300, deadline=None)
@given(
    uris=st.lists(_SEGMENT, min_size=1, max_size=12),
    scores=st.lists(st.floats(0, 1, allow_nan=False), min_size=1, max_size=12),
)
def test_flat_dedupe_keeps_best_score(uris: list[str], scores: list[float]) -> None:
    items = [
        {"uri": f"viking://user/u1/memories/events/{uri}", "score": scores[i % len(scores)]}
        for i, uri in enumerate(uris)
    ]

    deduped = dedupe_keep_best(items)

    assert len({item["uri"] for item in deduped}) == len(deduped)
    for item in deduped:
        best = max(other["score"] for other in items if other["uri"] == item["uri"])
        assert item["score"] == best
