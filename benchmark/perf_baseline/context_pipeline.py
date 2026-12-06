#!/usr/bin/env python3
# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Before/after benchmark for one Chinese-heavy context-assembly request.

The old path reads bodies with a fixed 8-way limit and estimates tokens in pure
Python. The new path overlaps the whole read batch (up to 32) and uses the Rust
estimator when the native extension is present. This script runs both modes in
one process so the comparison is not affected by machine drift.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import time
from dataclasses import dataclass

from openviking.retrieve.context_assembler import render, tiers
from openviking.retrieve.context_assembler.budget import plan_entries
from openviking.retrieve.context_assembler.gather import Candidate
from openviking.retrieve.context_assembler.tiers import prefetch_contents
from openviking.server.identity import RequestContext, Role
from openviking.utils import token_estimation
from openviking_cli.session.user_id import UserIdentifier

_NEW_SUMMARY = tiers.extract_summary_section


def _old_extract_summary(content: str) -> str:
    """Pre-optimization Summary extraction: one DOTALL regex over the body."""
    if not content:
        return ""
    match = tiers._SUMMARY_SECTION.match(content) or tiers._SUMMARY_SECTION.search(content)
    if match:
        return match.group(1).strip()
    inline = tiers._SUMMARY_INLINE.search(content)
    if inline:
        return re.sub(r"\s+", " ", inline.group(1)).strip()
    return ""


@dataclass
class FakeFS:
    delay: float

    async def read(self, uri: str, ctx: RequestContext | None = None) -> bytes:
        await asyncio.sleep(self.delay)
        # A realistic memory body: a summary plus paragraphs, in Chinese.
        return ("# Summary\n摘要内容，描述这条记忆的关键事实。\n\n" + "正文段落。" * 300).encode()


@dataclass
class FakeService:
    fs: FakeFS


def _candidates(count: int) -> list[Candidate]:
    ctx = RequestContext(
        user=UserIdentifier("default", "u1"),
        role=Role.USER,
        actor_peer_id=None,
    )
    return [
        Candidate(
            uri=f"viking://user/u1/memories/events/item-{i:03d}.md",
            base_uri=f"viking://user/u1/memories/events/item-{i:03d}.md",
            category="events",
            score=1.0 - i / 10_000.0,
            ranked_score=1.0 - i / 10_000.0,
            level=2,
            abstract=f"第 {i} 条记忆的摘要，包含一些中文内容。",
            origin="self",
            is_directory=False,
            read_ctx=ctx,
        )
        for i in range(count)
    ]


async def run_once(count: int, delay_ms: float, old: bool) -> float:
    tiers.MAX_READ_CONCURRENCY = 8 if old else 32
    render.estimate_text_tokens = (
        token_estimation._estimate_text_tokens_py if old else token_estimation.estimate_text_tokens
    )
    tiers.extract_summary_section = _old_extract_summary if old else _NEW_SUMMARY
    service = FakeService(FakeFS(delay_ms / 1000.0))
    candidates = _candidates(count)
    started = time.perf_counter()
    contents = await prefetch_contents(service=service, candidates=candidates)
    plan_entries(candidates, contents, max_tokens=1600)
    return (time.perf_counter() - started) * 1000


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--delay-ms", type=float, default=2.0)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()

    modes = (("old (8 reads, python tokens)", True), ("new (batch reads, rust tokens)", False))
    print(f"{args.count} Chinese bodies, {args.delay_ms} ms read latency, best of {args.repeats}")
    best: dict[str, float] = {}
    for label, old in modes:
        times = [asyncio.run(run_once(args.count, args.delay_ms, old)) for _ in range(args.repeats)]
        best[label] = min(times)
        print(f"{label:36s} {best[label]:8.1f} ms")
    old_ms, new_ms = best["old (8 reads, python tokens)"], best["new (batch reads, rust tokens)"]
    print(f"speedup: {old_ms / new_ms:.2f}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
