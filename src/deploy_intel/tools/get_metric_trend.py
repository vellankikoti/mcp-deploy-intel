from __future__ import annotations

from datetime import UTC, datetime, timedelta

from deploy_intel.core.context import GuardedContext
from deploy_intel.core.models import Capability, TimeSeries
from deploy_intel.core.tracing import tracer

NEEDS = frozenset({Capability.K8S, Capability.PROM})

_WINDOW_RE = __import__("re").compile(r"^(?P<n>\d+)(?P<unit>[smhd])$")


def _parse_window(window: str) -> timedelta:
    m = _WINDOW_RE.match(window)
    if m is None:
        raise ValueError(f"invalid window: {window}")
    n = int(m.group("n"))
    return {
        "s": timedelta(seconds=n),
        "m": timedelta(minutes=n),
        "h": timedelta(hours=n),
        "d": timedelta(days=n),
    }[m.group("unit")]


def _choose_step(td: timedelta) -> float:
    seconds = td.total_seconds()
    # Rule of thumb: ~300 datapoints max
    return max(15.0, seconds / 300)


async def get_metric_trend(ctx: GuardedContext, promql: str, window: str = "30d") -> TimeSeries:
    with tracer().start_as_current_span("tool.get_metric_trend") as span:
        span.set_attribute("tool.name", "get_metric_trend")
        span.set_attribute("promql.query", promql)
        span.set_attribute("window", window)
        delta = _parse_window(window)
        end = datetime.now(UTC)
        start = end - delta
        step = _choose_step(delta)
        data = await ctx.prom.query_range(promql, start.timestamp(), end.timestamp(), step)
        samples: list[tuple[datetime, float]] = []
        for series in data.get("result") or []:
            for ts, raw in series.get("values", []):
                try:
                    samples.append((datetime.fromtimestamp(float(ts), UTC), float(raw)))
                except (TypeError, ValueError):
                    continue
        span.set_attribute("samples", len(samples))
        return TimeSeries(promql=promql, start=start, end=end, step_s=step, samples=samples)
