#!/usr/bin/env python3
# Copyright (c) 2026 Beijing Volcano Engine Technology Co., Ltd.
# SPDX-License-Identifier: AGPL-3.0
"""Benchmark context-body prefetch concurrency with a synthetic IO latency.

Local reads finish in microseconds, so this uses an injected delay to model the
AGFS/HTTP backends where each body read costs milliseconds. It compares the old
fixed limit (8) with the adaptive batch limit used by `prefetch_contents` (64).

Usage:
    python -m benchmark.perf_baseline.batch_read
"""

from __future__ import annotations

import argparse
import asyncio
import time
from dataclasses import dataclass

from openviking.retrieve.context_assembler import tiers
from openviking.retrieve.context_assembler.gather import Candidate
from openviking.retrieve.context_assembler.tiers import prefetch_contents
from openviking.server.identity import RequestContext, Role
from openviking_cli.session.user_id import UserIdentifier


@dataclass
class FakeFS:
    delay: float

    async def read(self, uri: str, ctx: RequestContext | None = None) -> bytes:
        await asyncio.sleep(self.delay)
        return f"body of {uri}".encode()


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
            uri=f"viking://user/u1/resources/docs/item-{i:03d}.md",
            base_uri=f"viking://user/u1/resources/docs/item-{i:03d}.md",
            category="resources",
            score=1.0,
            ranked_score=1.0,
            level=2,
            abstract="summary",
            origin="self",
            is_directory=False,
            read_ctx=ctx,
        )
        for i in range(count)
    ]


async def run(count: int, delay_ms: float, concurrency: int) -> float:
    tiers.MAX_READ_CONCURRENCY = concurrency
    service = FakeService(FakeFS(delay_ms / 1000.0))
    candidates = _candidates(count)
    started = time.perf_counter()
    await prefetch_contents(service=service, candidates=candidates)
    return (time.perf_counter() - started) * 1000


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=64)
    parser.add_argument("--delay-ms", type=float, default=5.0)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()

    print(f"{args.count} bodies, {args.delay_ms} ms each, best of {args.repeats}")
    for concurrency in (8, 64):
        times = [
            asyncio.run(run(args.count, args.delay_ms, concurrency)) for _ in range(args.repeats)
        ]
        best = min(times)
        print(
            f"concurrency={concurrency:>2}: {best:8.1f} ms  "
            f"({args.count / (best / 1000):.1f} reads/s)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
