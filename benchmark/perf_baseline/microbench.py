#!/usr/bin/env python3
# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Deterministic microbenchmarks for dependency-free OpenViking hot paths.

The vector backend and model calls need external services, so this harness
measures the pure-Python work that surrounds them: token estimation, URI and
path normalization, and context-assembly budgeting.  It is intentionally small
and has no third-party benchmark dependency, so a before/after number is
reproducible on any checkout.

Usage:
    python -m benchmark.perf_baseline.microbench --json out.json
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from openviking.core.identifiers import normalize_identifier_part
from openviking.retrieve.context_assembler.budget import plan_entries
from openviking.retrieve.context_assembler.gather import (
    Candidate,
    dedupe_keep_best,
    origin_for_uri,
    strip_level_suffix,
)
from openviking.retrieve.context_assembler.models import AssembledEntry
from openviking.retrieve.context_assembler.render import render_context, render_entry
from openviking.server.identity import RequestContext, Role
from openviking.utils.path_safety import (
    normalize_storage_target_uri,
    sanitize_relative_viking_path,
)
from openviking.utils.token_estimation import (
    estimate_text_tokens,
    truncate_text_to_token_budget,
)
from openviking_cli.session.user_id import UserIdentifier
from openviking_cli.utils.uri import VikingURI

ASCII_TEXT = ("OpenViking stores context as viking:// URIs. " * 2500)[:100_000]
CJK_TEXT = ("开放维京把上下文存成 viking:// URI，检索时按目录和租户隔离。" * 2000)[:100_000]
SEGMENT_TEXT = " quarterly-report-版本-2026 最终版 "


@dataclass
class Result:
    name: str
    iterations: int
    total_seconds: float
    ns_per_op: float
    ops_per_second: float


def _time(fn: Callable[[], object], iterations: int, repeats: int = 5) -> Result:
    # Warm up imports, caches and branch predictors before measuring.
    for _ in range(min(3, iterations)):
        fn()
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        for _ in range(iterations):
            fn()
        samples.append(time.perf_counter() - start)
    best = min(samples)
    return Result(
        name=fn.__name__,
        iterations=iterations,
        total_seconds=best,
        ns_per_op=best / iterations * 1e9,
        ops_per_second=iterations / best,
    )


def _candidate(index: int, category: str = "events") -> Candidate:
    uri = f"viking://user/u1/memories/{category}/item-{index:04d}.md"
    ctx = RequestContext(
        user=UserIdentifier("default", "u1"),
        role=Role.USER,
        actor_peer_id=None,
    )
    return Candidate(
        uri=uri,
        base_uri=uri,
        category=category,
        score=1.0 - index / 10_000.0,
        ranked_score=1.0 - index / 10_000.0,
        level=2,
        abstract=(f"summary {index} " + "body text " * 60).strip(),
        origin="self",
        is_directory=False,
        read_ctx=ctx,
    )


def bench_token_estimation_ascii() -> None:
    estimate_text_tokens(ASCII_TEXT)


def bench_token_estimation_cjk() -> None:
    estimate_text_tokens(CJK_TEXT)


def bench_truncate_ascii() -> None:
    truncate_text_to_token_budget(ASCII_TEXT, 800)


def bench_truncate_cjk() -> None:
    truncate_text_to_token_budget(CJK_TEXT, 800)


def bench_sanitize_segment() -> None:
    VikingURI.sanitize_segment(SEGMENT_TEXT)


def bench_uri_parse_join() -> None:
    VikingURI("viking://user/u1/memories/events").join("2026/12/item.md")


def bench_sanitize_relative_path() -> None:
    sanitize_relative_viking_path("docs/2026/12/report final.md")


def bench_normalize_storage_uri() -> None:
    normalize_storage_target_uri("viking://resources/项目 A/docs/report final.md")


def bench_strip_level_suffix() -> None:
    strip_level_suffix("viking://user/u1/memories/events/item.md/.abstract.md")


def bench_origin_for_uri() -> None:
    origin_for_uri(
        "viking://user/u1/peers/peer-7/memories/events/item.md", "peer-7", "viking://user/u1"
    )


def bench_normalize_identifier() -> None:
    normalize_identifier_part("  Mixed-Case_ID@example.com  ", "user")


def bench_dedupe_1000() -> None:
    items = [{"uri": f"viking://user/u1/memories/events/{i % 700}.md", "score": i} for i in range(1000)]
    dedupe_keep_best(items)


def bench_render_100() -> None:
    entries = [
        AssembledEntry(
            uri=f"viking://user/u1/memories/events/{i}.md",
            category="events",
            score=1.0,
            detail="abstract",
            text="summary " + "body " * 50,
        )
        for i in range(100)
    ]
    render_context(entries)


def bench_plan_entries_200() -> None:
    candidates = [_candidate(i, "events" if i % 2 else "entities") for i in range(200)]
    contents = {c.base_uri: "# Summary\n" + "line of body\n" * 40 for c in candidates}
    plan_entries(candidates, contents, max_tokens=1600)


BENCHMARKS: list[tuple[Callable[[], None], int]] = [
    (bench_token_estimation_ascii, 200),
    (bench_token_estimation_cjk, 100),
    (bench_truncate_ascii, 100),
    (bench_truncate_cjk, 50),
    (bench_sanitize_segment, 20_000),
    (bench_uri_parse_join, 20_000),
    (bench_sanitize_relative_path, 20_000),
    (bench_normalize_storage_uri, 5_000),
    (bench_strip_level_suffix, 100_000),
    (bench_origin_for_uri, 50_000),
    (bench_normalize_identifier, 50_000),
    (bench_dedupe_1000, 100),
    (bench_render_100, 5_000),
    (bench_plan_entries_200, 500),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", type=Path, help="write raw results here")
    parser.add_argument("--filter", default="", help="only run names containing this")
    args = parser.parse_args()

    results: list[Result] = []
    for fn, iterations in BENCHMARKS:
        if args.filter and args.filter not in fn.__name__:
            continue
        result = _time(fn, iterations)
        results.append(result)
        print(f"{result.name:36s} {result.ns_per_op:12.1f} ns/op  {result.ops_per_second:12.0f} op/s")

    payload = {
        "python": sys.version,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "results": [asdict(r) for r in results],
    }
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
