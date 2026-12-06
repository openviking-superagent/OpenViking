# OpenViking (core engine)

OpenViking is a context database for AI agents: one `viking://` filesystem for
knowledge, memory, and skills. This branch is a **core-only** build prepared for
the 100x performance and code-reduction experiment. It keeps the server, CLI,
retrieval/memory pipeline, native filesystem/vector engine, and the test suite.
The following surfaces moved out of this branch and remain available at the
`pre-core-slim` tag:

- `bot/` (VikingBot), `web-studio/` (Studio SPA), `examples/`, `docs/`
- `superagent/`, `openviking_gateway/`, `sdk/`, benchmark suites other than
  `benchmark/perf_baseline/`

Recover any of them with:

```bash
git checkout pre-core-slim -- <path>
```

## Build

Requirements are unchanged: Python 3.10+, Rust 1.91+, CMake 3.15+, and a C++17
compiler. The normal build is still:

```bash
pip install -e .
```

`web-studio` and `vikingbot` packaging steps are skipped because those sources
are not in this branch; the server API and CLI build normally.

## Test

```bash
PYTHONPATH=$PWD:$PWD/sdk/python pytest tests/retrieve tests/property tests/parse -q
```

The subset above is the pure-Python gate used by this branch. Tests that need
the C++ engine or external model providers keep their original environment
requirements.

## Performance notes

- `benchmark/perf_baseline/` contains the reproducible microbenchmarks.
- `docs/perf/BASELINE.md` has the before/after numbers (native token estimator,
  batched body reads, content-keyed plan cache).
- `docs/perf/INVARIANTS.md` lists the invariants and counterexamples.
- `docs/perf/DELETION.md` records what was removed and why.

## License

AGPL-3.0. See `LICENSE`.
