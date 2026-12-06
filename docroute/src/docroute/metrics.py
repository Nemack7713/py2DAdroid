from __future__ import annotations

import re
from collections import defaultdict


class Metrics:
    def __init__(self):
        self.counters: dict[tuple, float] = defaultdict(float)
        self.match_sum = 0.0
        self.match_n = 0

    def inc(self, name: str, n: float = 1.0, **labels) -> None:
        self.counters[(name, tuple(sorted(labels.items())))] += n

    def observe_match(self, matched: int, total: int) -> None:
        if total:
            self.match_sum += matched / total
            self.match_n += 1

    def render(self, pod_gauges: list[tuple[str, int]] | None = None) -> str:
        lines: list[str] = []
        seen: set[str] = set()
        for (name, labels), v in sorted(self.counters.items()):
            if name not in seen:
                lines.append(f"# TYPE docroute_{name} counter")
                seen.add(name)
            lab = ",".join(f'{k}="{val}"' for k, val in labels)
            lines.append(f"docroute_{name}{{{lab}}} {v:g}" if lab else f"docroute_{name} {v:g}")
        lines += ["# TYPE docroute_prefix_match_ratio_sum counter", f"docroute_prefix_match_ratio_sum {self.match_sum:g}",
                  "# TYPE docroute_prefix_match_ratio_count counter", f"docroute_prefix_match_ratio_count {self.match_n}"]
        if pod_gauges:
            lines.append("# TYPE docroute_pod_queue_depth gauge")
            lines += [f'docroute_pod_queue_depth{{pod="{p}"}} {q}' for p, q in pod_gauges]
        return "\n".join(lines) + "\n"


_ERR_LINE = re.compile(r'^docroute_errors_total\{code="([a-z_]+)"\}\s+([0-9.e+-]+)$', re.M)


def parse_observed_errors(prometheus_text: str) -> dict[str, int]:
    """Router -> docs feedback: error codes seen in production, from /metrics text."""
    return {m.group(1): int(float(m.group(2))) for m in _ERR_LINE.finditer(prometheus_text)}
