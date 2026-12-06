# Keeping docs accurate

The documentation is generated, so it changes when the code changes, and CI fails if the two disagree.

## Prerequisites

- The repository checked out with Python 3.11 or newer.

## Steps

1. Change the API in `src/docroute/spec.py` (endpoints, parameters, errors, rate limits) or a value in `src/docroute/defaults.py`.
2. Run `python -m docroute docs build`. It rewrites `docs-site/`, including `openapi.json`, `llms.txt` and `llms-full.txt`.
3. Run `python -m docroute docs check`. It fails if the committed site differs from a fresh build, if any endpoint page lacks one of the six sections, if an error code is undocumented, or if an `llms.txt` link is dead.
4. Run the tests. Contract tests execute every documented request example against the real gateway and compare the response shape to the documented example.
5. Open a pull request. A person reviews the generated diff before merge.

## What stays hand-written

The guides in this section are written by people in `docgen/generate.py`. Numbers inside them (weights, eviction window, rate limits) come from `defaults.py` and `spec.py`, so they cannot go stale.

## Feed production back into the docs

`python -m docroute docs build --observed-metrics http://localhost:8080/metrics` adds an "Observed in your deployment" table to [Errors](../reference/errors.md), counting which errors your gateway really returned. Use it to find the edge cases worth documenting better.

## Limitations

- Drift checking proves docs match the registry and the registry matches the gateway's behaviour for the documented examples. It cannot tell you the prose is clear; that still takes a reader.

## Next steps

Start from the [Introduction](../index.md) or the [API reference](../reference/introduction.md).
