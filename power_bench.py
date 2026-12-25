"""Hardware power telemetry and paired-match statistics.

Self-contained helpers for measuring the energy cost of a chess benchmark:

* :class:`PowerMonitor` samples the AMD APU PPT sensor (``amdgpu`` hwmon) and
  an NVIDIA GPU, integrates Joules over exact wall time, and shuts every
  subprocess down cleanly.
* :func:`paired_stats` turns opening-pair mean scores into a score, a
  bootstrap 95% CI, and the implied Elo with its CI.

Run ``python power_bench.py`` for a one-second idle baseline as JSON.
"""

from __future__ import annotations

import json
import math
import random
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

__all__ = [
    "PowerMonitor",
    "PowerSample",
    "NvidiaSmiReader",
    "find_apu_sensor",
    "integrate_samples",
    "paired_stats",
    "parse_gpu_power",
    "main",
]

HWMON_ROOT = "/sys/class/hwmon"
APU_POWER_FILES = ("power1_input", "power1_average")


# --------------------------------------------------------------- paired stats

def _elo(score: float, games: int) -> float:
    """Convert a [0, 1] score to Elo, clamped away from the 0/1 singularity."""
    epsilon = 0.5 / games if games > 0 else 0.5
    p = min(max(score, epsilon), 1.0 - epsilon)
    return 400.0 * math.log10(p / (1.0 - p))


def _percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile of an already sorted sequence."""
    if not values:
        return float("nan")
    if len(values) == 1:
        return values[0]
    pos = q * (len(values) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return values[lo]
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def paired_stats(
    pair_scores: Iterable[float],
    seed: int = 42,
    n_boot: int = 10000,
) -> dict:
    """Summarise opening-pair mean scores with a bootstrap confidence interval.

    Each element of ``pair_scores`` is the mean of two reversed-colour games,
    so it lies on the 0 / 0.25 / 0.5 / 0.75 / 1 grid. Returns pair and game
    counts, the mean score, its 95% bootstrap CI, the implied Elo, and the
    95% CI of that Elo.
    """
    scores = [float(s) for s in pair_scores]
    if not scores:
        raise ValueError("paired_stats needs at least one pair")
    if any(math.isnan(s) or s < 0.0 or s > 1.0 for s in scores):
        raise ValueError("pair scores must lie in [0, 1]")
    if n_boot <= 0:
        raise ValueError("n_boot must be positive")

    pairs = len(scores)
    games = pairs * 2
    score = sum(scores) / pairs

    rng = random.Random(seed)
    boot_means = []
    for _ in range(n_boot):
        total = 0.0
        for _ in range(pairs):
            total += scores[rng.randrange(pairs)]
        boot_means.append(total / pairs)
    boot_means.sort()

    boot_elos = sorted(_elo(m, games) for m in boot_means)
    return {
        "pairs": pairs,
        "games": games,
        "score": score,
        "ci95_low": _percentile(boot_means, 0.025),
        "ci95_high": _percentile(boot_means, 0.975),
        "elo": _elo(score, games),
        "elo_ci95_low": _percentile(boot_elos, 0.025),
        "elo_ci95_high": _percentile(boot_elos, 0.975),
    }


# ------------------------------------------------------------------ telemetry

@dataclass(frozen=True)
class PowerSample:
    """One instantaneous reading; watts are ``None`` when unavailable."""

    t: float
    apu_w: float | None = None
    gpu_w: float | None = None


def _channel_joules(samples: Sequence[PowerSample], attr: str) -> float:
    """Trapezoidal integral of one channel; missing readings count as 0 W."""
    joules = 0.0
    for previous, current in zip(samples, samples[1:]):
        dt = current.t - previous.t
        if dt <= 0.0:
            continue
        a = getattr(previous, attr) or 0.0
        b = getattr(current, attr) or 0.0
        joules += 0.5 * (a + b) * dt
    return joules


def _channel_peak(samples: Sequence[PowerSample], attr: str) -> float | None:
    values = [getattr(s, attr) for s in samples if getattr(s, attr) is not None]
    return max(values) if values else None


def integrate_samples(samples: Sequence[PowerSample]) -> dict:
    """Integrate a sample sequence into Joules, means and peaks."""
    samples = list(samples)
    wall_s = max(samples[-1].t - samples[0].t, 0.0) if samples else 0.0

    apu_joules = _channel_joules(samples, "apu_w")
    gpu_joules = _channel_joules(samples, "gpu_w")
    apu_peak = _channel_peak(samples, "apu_w")
    gpu_peak = _channel_peak(samples, "gpu_w")

    def mean(joules: float, peak: float | None) -> float | None:
        if peak is None:
            return None
        return joules / wall_s if wall_s > 0.0 else peak

    return {
        "wall_s": wall_s,
        "samples": len(samples),
        "apu_joules": apu_joules,
        "gpu_joules": gpu_joules,
        "total_joules": apu_joules + gpu_joules,
        "apu_watts_mean": mean(apu_joules, apu_peak),
        "apu_watts_peak": apu_peak,
        "gpu_watts_mean": mean(gpu_joules, gpu_peak),
        "gpu_watts_peak": gpu_peak,
    }


def find_apu_sensor(root: str = HWMON_ROOT) -> str | None:
    """Return the ``amdgpu`` hwmon power file, preferring instantaneous input."""
    try:
        entries = sorted(Path(root).glob("hwmon*"))
    except OSError:
        return None
    for directory in entries:
        try:
            if (directory / "name").read_text().strip() != "amdgpu":
                continue
        except OSError:
            continue
        for filename in APU_POWER_FILES:
            candidate = directory / filename
            if candidate.is_file():
                return str(candidate)
    return None


def parse_gpu_power(text: str) -> float | None:
    """Parse ``nvidia-smi --query-gpu=power.draw`` output into Watts."""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        line = line.removesuffix("W").strip().replace("W", "").strip()
        try:
            return float(line)
        except ValueError:
            return None
    return None


class NvidiaSmiReader:
    """GPU power reader, preferring one long-lived ``nvidia-smi -lms`` process.

    A persistent subprocess avoids ~10 forks per second while polling, which
    would otherwise pollute the very power numbers we are measuring. The
    latest line is cached by a daemon reader thread; ``read`` never blocks on
    the GPU once a value has arrived.
    """

    def __init__(
        self,
        gpu_index: int = 0,
        interval_ms: int = 100,
        persistent: bool = True,
        timeout_s: float = 2.0,
    ) -> None:
        self.gpu_index = gpu_index
        self.interval_ms = interval_ms
        self.persistent = persistent
        self.timeout_s = timeout_s
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._latest: float | None = None
        self._first = threading.Event()
        self._lock = threading.Lock()

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        if not self.persistent or self._proc is not None:
            return
        command = self._command(loop=True)
        try:
            self._proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        except OSError:
            self._proc = None
            self.persistent = False
            return
        self._thread = threading.Thread(
            target=self._pump, name="nvidia-smi-power", daemon=True
        )
        self._thread.start()

    def _pump(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        try:
            for line in proc.stdout:
                value = parse_gpu_power(line)
                if value is None:
                    continue
                with self._lock:
                    self._latest = value
                self._first.set()
        except (OSError, ValueError):
            pass

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=self.timeout_s)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                    proc.wait(timeout=self.timeout_s)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        if self._thread is not None:
            self._thread.join(timeout=self.timeout_s)
            self._thread = None
        with self._lock:
            self._latest = None

    def __enter__(self) -> "NvidiaSmiReader":
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    @property
    def pid(self) -> int | None:
        proc = self._proc
        return proc.pid if proc is not None and proc.poll() is None else None

    # -- reading -----------------------------------------------------------

    def read(self) -> float | None:
        proc = self._proc
        if proc is not None:
            if proc.poll() is not None:
                # Persistent helper died; fall back to one-shot queries.
                self.persistent = False
            else:
                if not self._first.is_set():
                    self._first.wait(timeout=min(self.timeout_s, 0.75))
                with self._lock:
                    if self._latest is not None:
                        return self._latest
        return self._oneshot()

    def _oneshot(self) -> float | None:
        try:
            result = subprocess.run(
                self._command(loop=False),
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode != 0:
            return None
        return parse_gpu_power(result.stdout)

    def _command(self, loop: bool) -> list[str]:
        command = [
            "nvidia-smi",
            "-i",
            str(self.gpu_index),
            "--query-gpu=power.draw",
            "--format=csv,noheader,nounits",
        ]
        if loop:
            command += ["-lms", str(self.interval_ms)]
        # nvidia-smi block-buffers when piped; stdbuf keeps lines flowing.
        if shutil.which("stdbuf"):
            command = ["stdbuf", "-oL"] + command
        return command


_AUTO_GPU = object()


class PowerMonitor:
    """Context manager that measures APU + GPU energy over wall time.

    >>> with PowerMonitor() as monitor:
    ...     run_benchmark()
    >>> monitor.result()["total_joules"]

    ``threaded=False`` disables the polling thread so tests (or callers with
    their own clock) can drive :meth:`sample` manually.
    """

    def __init__(
        self,
        poll_interval: float = 0.1,
        gpu_index: int = 0,
        persistent_gpu: bool = True,
        apu_path: str | None = None,
        gpu_reader=_AUTO_GPU,
        clock: Callable[[], float] | None = None,
        threaded: bool = True,
    ) -> None:
        self.poll_interval = poll_interval
        self.apu_path = apu_path if apu_path is not None else find_apu_sensor()
        self._clock = clock or time.monotonic
        self._threaded = threaded
        if gpu_reader is _AUTO_GPU:
            gpu_reader = NvidiaSmiReader(gpu_index, persistent=persistent_gpu)
        self._gpu_reader = gpu_reader
        self._samples: list[PowerSample] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._running = False
        self._telemetry: dict | None = None

    # -- lifecycle ---------------------------------------------------------

    def __enter__(self) -> "PowerMonitor":
        return self.start()

    def __exit__(self, *_exc) -> None:
        self.stop()

    def start(self) -> "PowerMonitor":
        if self._running:
            return self
        self._samples = []
        self._telemetry = None
        self._stop.clear()
        self._running = True

        reader = self._gpu_reader
        if hasattr(reader, "start"):
            reader.start()

        self.sample()
        if self._threaded:
            self._thread = threading.Thread(
                target=self._loop, name="power-monitor", daemon=True
            )
            self._thread.start()
        return self

    def _loop(self) -> None:
        while not self._stop.wait(self.poll_interval):
            self.sample()

    def stop(self) -> dict:
        if not self._running:
            return self.result()
        self._running = False
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(self.poll_interval * 5, 1.0))
            self._thread = None

        # Take the closing sample while the GPU reader is still alive: after
        # close() a one-shot nvidia-smi fork would pollute the measurement.
        now = self._clock()
        if not self._samples or now > self._samples[-1].t:
            self.sample(now)

        reader = self._gpu_reader
        if hasattr(reader, "close"):
            reader.close()

        telemetry = integrate_samples(self._samples)
        telemetry["apu_sensor"] = self.apu_path
        telemetry["gpu_available"] = self.gpu_pid is not None or self._gpu_seen
        self._telemetry = telemetry
        return dict(telemetry)

    def result(self) -> dict:
        if self._running:
            return self.stop()
        if self._telemetry is not None:
            return dict(self._telemetry)
        return integrate_samples(self._samples)

    @property
    def gpu_pid(self) -> int | None:
        pid = getattr(self._gpu_reader, "pid", None)
        return pid

    @property
    def _gpu_seen(self) -> bool:
        return any(s.gpu_w is not None for s in self._samples)

    # -- sampling ----------------------------------------------------------

    def sample(self, t: float | None = None) -> PowerSample:
        reading = PowerSample(
            t=self._clock() if t is None else t,
            apu_w=self._read_apu(),
            gpu_w=self._read_gpu(),
        )
        self._samples.append(reading)
        return reading

    def _read_apu(self) -> float | None:
        if not self.apu_path:
            return None
        try:
            microwatts = float(Path(self.apu_path).read_text().strip())
        except (OSError, ValueError):
            return None
        return microwatts / 1e6

    def _read_gpu(self) -> float | None:
        reader = self._gpu_reader
        if reader is None:
            return None
        try:
            value = reader() if callable(reader) else reader.read()
        except Exception:  # a flaky driver must never break the benchmark
            return None
        return None if value is None else float(value)


def main(seconds: float = 1.0) -> dict:
    """Measure idle power for ``seconds`` and print the telemetry as JSON."""
    with PowerMonitor() as monitor:
        time.sleep(seconds)
    telemetry = monitor.result()
    telemetry["idle_seconds"] = seconds
    print(json.dumps(telemetry, indent=2))
    return telemetry


if __name__ == "__main__":
    main()
