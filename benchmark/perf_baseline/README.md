# perf_baseline

Dependency-free microbenchmarks for the pure-Python paths around OpenViking's
retrieval pipeline: token estimation, URI/path normalization, candidate
deduplication, context rendering, and context-budget planning.

The vector backend and model calls need external services, so they are out of
scope here. The point is a reproducible before/after number for changes that can
be tested on any checkout.

```bash
PYTHONPATH=$PWD:$PWD/sdk/python .venv/bin/python \
  -m benchmark.perf_baseline.microbench \
  --json baseline/microbench.json
```

Use `--filter plan` to run only benchmarks whose name contains `plan`.
Results and the analysis live in `docs/perf/BASELINE.md`.
