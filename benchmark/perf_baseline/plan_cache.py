#!/usr/bin/env python3
# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Measure the content-keyed context-plan cache.

Cold is the first assembly of a candidate set; warm is the same set again on a
later agent turn. The cache key contains the body text itself, so a hit is
exact and a content change is a miss.
"""

from __future__ import annotations

import argparse
import time

from benchmark.perf_baseline.context_pipeline import _candidates
from openviking.retrieve.context_assembler import budget


def _contents(candidates):
    return {
        candidate.base_uri: "# Summary\n摘要内容。\n\n" + "正文段落。" * 300
        for candidate in candidates
    }


def _time_calls(candidates, contents, calls: int) -> float:
    started = time.perf_counter()
    for _ in range(calls):
        budget.plan_entries(candidates, contents, max_tokens=1600)
    return (time.perf_counter() - started) / calls * 1000


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--repeats", type=int, default=20)
    args = parser.parse_args()

    candidates = _candidates(args.count)
    contents = _contents(candidates)

    budget._PLAN_CACHE.clear()
    budget._PLAN_CACHE_MAX = 0
    cold_uncached = _time_calls(candidates, contents, args.repeats)

    budget._PLAN_CACHE_MAX = 32
    budget._PLAN_CACHE.clear()
    budget.plan_entries(candidates, contents, max_tokens=1600)  # fill the cache
    warm = _time_calls(candidates, contents, args.repeats)

    print(f"{args.count} Chinese candidates")
    print(f"cache disabled: {cold_uncached:8.2f} ms/plan")
    print(f"cache warm:     {warm:8.2f} ms/plan")
    print(f"speedup:        {cold_uncached / warm:.1f}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
