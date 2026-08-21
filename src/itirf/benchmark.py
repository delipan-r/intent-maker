from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from math import ceil
from time import perf_counter

from itirf.framework import IntentFramework
from itirf.contracts import ClientPrincipal


@dataclass(frozen=True)
class BenchmarkReport:
    request_count: int
    concurrency: int
    median_latency_ms: float
    p95_latency_ms: float
    throughput_per_second: float
    failure_count: int


def benchmark_framework(
    framework: IntentFramework,
    inputs: tuple[str, ...],
    *,
    principal: ClientPrincipal | None = None,
    iterations: int = 100,
    concurrency: int = 1,
) -> BenchmarkReport:
    if not inputs:
        raise ValueError("benchmark requires at least one input")
    if iterations < 1:
        raise ValueError("iterations must be positive")
    if concurrency < 1:
        raise ValueError("concurrency must be positive")

    work = tuple(inputs[index % len(inputs)] for index in range(iterations))

    def measure(text: str) -> tuple[float, bool]:
        started = perf_counter()
        try:
            framework.resolve(text, principal=principal)
            failed = False
        except Exception:
            failed = True
        return (perf_counter() - started) * 1000, failed

    started = perf_counter()
    if concurrency == 1:
        measurements = tuple(measure(text) for text in work)
    else:
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            measurements = tuple(executor.map(measure, work))
    elapsed = perf_counter() - started

    latencies = sorted(latency for latency, _ in measurements)
    p95_index = min(len(latencies) - 1, ceil(len(latencies) * 0.95) - 1)
    midpoint = len(latencies) // 2
    median = (
        latencies[midpoint]
        if len(latencies) % 2
        else (latencies[midpoint - 1] + latencies[midpoint]) / 2
    )
    return BenchmarkReport(
        request_count=len(work),
        concurrency=concurrency,
        median_latency_ms=round(median, 3),
        p95_latency_ms=round(latencies[p95_index], 3),
        throughput_per_second=round(len(work) / elapsed, 3),
        failure_count=sum(failed for _, failed in measurements),
    )