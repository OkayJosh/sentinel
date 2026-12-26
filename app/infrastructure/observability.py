from __future__ import annotations

import json
import logging
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        for key in ("repo_id", "pr_number", "job_id", "reason_code", "decision_status", "risk_tier"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, sort_keys=True)


def configure_logging(structured: bool = True, level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    handler = logging.StreamHandler()
    if structured:
        handler.setFormatter(JsonLogFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.handlers = [handler]


class MetricsRegistry:
    """Thread-safe Prometheus text-format metrics registry (zero external deps)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._histograms: dict[tuple[str, tuple[tuple[str, str], ...]], list[float]] = defaultdict(list)

    @staticmethod
    def _label_key(labels: dict[str, str] | None) -> tuple[tuple[str, str], ...]:
        if not labels:
            return ()
        return tuple(sorted((str(k), str(v)) for k, v in labels.items()))

    def inc(self, name: str, value: float = 1.0, labels: dict[str, str] | None = None) -> None:
        with self._lock:
            self._counters[(name, self._label_key(labels))] += value

    def set_gauge(self, name: str, value: float, labels: dict[str, str] | None = None) -> None:
        with self._lock:
            self._gauges[(name, self._label_key(labels))] = value

    def observe(self, name: str, value: float, labels: dict[str, str] | None = None) -> None:
        with self._lock:
            bucket = self._histograms[(name, self._label_key(labels))]
            bucket.append(float(value))
            if len(bucket) > 1000:
                del bucket[:-1000]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            counters = {
                f"{name}{self._fmt_labels(labels)}": val
                for (name, labels), val in self._counters.items()
            }
            gauges = {
                f"{name}{self._fmt_labels(labels)}": val
                for (name, labels), val in self._gauges.items()
            }
            summaries: dict[str, dict[str, float]] = {}
            for (name, labels), vals in self._histograms.items():
                if not vals:
                    continue
                ordered = sorted(vals)
                p95_idx = min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))
                p50_idx = min(len(ordered) - 1, int(0.50 * (len(ordered) - 1)))
                summaries[f"{name}{self._fmt_labels(labels)}"] = {
                    "count": float(len(ordered)),
                    "p50": round(ordered[p50_idx], 4),
                    "p95": round(ordered[p95_idx], 4),
                    "max": round(ordered[-1], 4),
                }
            return {"counters": counters, "gauges": gauges, "histograms": summaries}

    def render_prometheus(self) -> str:
        lines: list[str] = []
        with self._lock:
            for (name, labels), val in sorted(self._counters.items()):
                lines.append(f"# TYPE {name} counter")
                lines.append(f"{name}{self._fmt_labels(labels)} {val}")
            for (name, labels), val in sorted(self._gauges.items()):
                lines.append(f"# TYPE {name} gauge")
                lines.append(f"{name}{self._fmt_labels(labels)} {val}")
            for (name, labels), vals in sorted(self._histograms.items()):
                if not vals:
                    continue
                ordered = sorted(vals)
                p95 = ordered[min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))]
                total = sum(vals)
                lines.append(f"# TYPE {name} summary")
                base_labels = dict(labels)
                lines.append(f"{name}{self._fmt_labels(self._label_key({**base_labels, 'quantile': '0.95'}))} {p95}")
                lines.append(f"{name}_count{self._fmt_labels(labels)} {len(vals)}")
                lines.append(f"{name}_sum{self._fmt_labels(labels)} {total}")
        return "\n".join(lines) + ("\n" if lines else "")

    @staticmethod
    def _fmt_labels(labels: tuple[tuple[str, str], ...]) -> str:
        if not labels:
            return ""
        escaped = [f'{k}="{v.replace(chr(92), chr(92)*2).replace(chr(34), chr(92)+chr(34))}"' for k, v in labels]
        return "{" + ",".join(escaped) + "}"

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._histograms.clear()


metrics = MetricsRegistry()


class Timer:
    def __init__(self, metric_name: str, labels: dict[str, str] | None = None) -> None:
        self._metric_name = metric_name
        self._labels = labels
        self._start = 0.0

    def __enter__(self) -> Timer:
        self._start = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        elapsed = time.perf_counter() - self._start
        metrics.observe(self._metric_name, elapsed, self._labels)
