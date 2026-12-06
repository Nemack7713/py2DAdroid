from __future__ import annotations

import argparse
import asyncio
import json
import sys
import urllib.request

from .config import load_config


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="docroute")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the gateway")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8080)

    d = sub.add_parser("docs", help="build or check the documentation site")
    d.add_argument("action", choices=["build", "check"])
    d.add_argument("--dir", default="docs-site")
    d.add_argument("--observed-metrics", help="URL or file of /metrics text; adds observed errors to the errors page")

    b = sub.add_parser("bench", help="simulated routing-policy benchmark")
    b.add_argument("--json", action="store_true")
    b.add_argument("--cache-chunks", type=int, default=900, help="per-replica prefix cache size in 16-token chunks")
    b.add_argument("--pods", type=int, default=4)
    b.add_argument("--seed", type=int, default=7)
    b.add_argument("--isolate", action="store_true", help="split replicas into separate chat and docs pools")
    e = sub.add_parser("eval", help="ask the docs realistic questions and score the answers")
    e.add_argument("--min-pass", type=float, default=1.0)

    a = ap.parse_args(argv)

    if a.cmd == "serve":
        import uvicorn

        uvicorn.run("docroute.gateway:create_app", factory=True, host=a.host, port=a.port)
        return 0

    if a.cmd == "docs":
        from .docgen.drift import check_site
        from .docgen.generate import write_site
        from .metrics import parse_observed_errors

        if a.action == "build":
            observed = None
            if a.observed_metrics:
                src = a.observed_metrics
                text = urllib.request.urlopen(src, timeout=10).read().decode() if src.startswith("http") else open(src).read()
                observed = parse_observed_errors(text)
            files = write_site(a.dir, observed)
            print(f"wrote {len(files)} files to {a.dir}")
            return 0
        problems = check_site(a.dir)
        for p in problems:
            print("DRIFT:", p)
        print("docs OK" if not problems else f"{len(problems)} problem(s)")
        return 1 if problems else 0

    if a.cmd == "bench":
        from .bench import format_table, run_bench

        rows = asyncio.run(run_bench(cache_chunks=a.cache_chunks, pods=a.pods, seed=a.seed, isolate=a.isolate))
        print(json.dumps(rows, indent=2) if a.json else format_table(rows))
        return 0

    if a.cmd == "eval":
        from .evals import run_evals
        from .gateway import GatewayState

        state = GatewayState(load_config())
        res = asyncio.run(run_evals(state))
        for r in res["results"]:
            print(("PASS " if r["ok"] else "FAIL ") + r["q"])
        print(f"{res['passed']}/{res['total']} passed; overall prefix match {res['prefix_match_overall']:.1%}")
        return 0 if res["passed"] / res["total"] >= a.min_pass else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
