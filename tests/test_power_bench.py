"""Unit tests for power_bench: paired statistics and power telemetry."""

import math
import shutil
import time
from pathlib import Path

import pytest

from power_bench import (
    PowerMonitor,
    PowerSample,
    find_apu_sensor,
    integrate_samples,
    paired_stats,
    parse_gpu_power,
)


# ---------------------------------------------------------------- paired stats

def test_paired_stats_even_split_is_zero_elo():
    stats = paired_stats([0.5] * 20)
    assert stats["pairs"] == 20
    assert stats["games"] == 40
    assert stats["score"] == pytest.approx(0.5)
    assert stats["elo"] == pytest.approx(0.0, abs=1e-9)
    assert stats["ci95_low"] == pytest.approx(0.5)
    assert stats["ci95_high"] == pytest.approx(0.5)
    assert stats["elo_ci95_low"] == pytest.approx(0.0, abs=1e-9)
    assert stats["elo_ci95_high"] == pytest.approx(0.0, abs=1e-9)


def test_paired_stats_64_percent_is_about_plus_100_elo():
    # 64 wins and 36 losses out of 100 pairs -> 64.00% -> +99.9 Elo.
    stats = paired_stats([1.0] * 64 + [0.0] * 36)
    assert stats["score"] == pytest.approx(0.64)
    assert stats["elo"] == pytest.approx(400 * math.log10(0.64 / 0.36), abs=1e-9)
    assert abs(stats["elo"] - 100.0) < 1.0
    assert stats["elo_ci95_low"] < stats["elo"] < stats["elo_ci95_high"]


def test_paired_stats_clamps_perfect_and_zero_scores():
    perfect = paired_stats([1.0] * 50)
    zero = paired_stats([0.0] * 50)
    for stats in (perfect, zero):
        for key in ("elo", "elo_ci95_low", "elo_ci95_high"):
            assert math.isfinite(stats[key])
    assert perfect["elo"] > 0
    assert zero["elo"] < 0
    # All-equal pairs collapse the bootstrap distribution to the point estimate.
    assert perfect["elo_ci95_low"] == pytest.approx(perfect["elo"])
    assert perfect["elo_ci95_high"] == pytest.approx(perfect["elo"])
    assert zero["elo_ci95_low"] == pytest.approx(zero["elo"])
    assert zero["elo_ci95_high"] == pytest.approx(zero["elo"])


def test_paired_stats_is_deterministic_per_seed():
    pairs = [1.0, 0.75, 0.5, 0.25, 1.0, 0.0, 0.5, 0.75] * 5
    first = paired_stats(pairs, seed=42, n_boot=2000)
    second = paired_stats(pairs, seed=42, n_boot=2000)
    other = paired_stats(pairs, seed=7, n_boot=2000)
    assert first == second
    assert (other["ci95_low"], other["ci95_high"]) != (
        first["ci95_low"],
        first["ci95_high"],
    )
    assert first["ci95_low"] < first["ci95_high"]
    assert first["elo_ci95_low"] < first["elo_ci95_high"]


def test_paired_stats_rejects_bad_input():
    with pytest.raises(ValueError):
        paired_stats([])
    with pytest.raises(ValueError):
        paired_stats([0.5, 1.5])
    with pytest.raises(ValueError):
        paired_stats([0.5], n_boot=0)


# ------------------------------------------------------------------ integration

def test_integrate_rectangle_constant_power():
    samples = [PowerSample(t=float(i), apu_w=10.0) for i in range(3)]
    stats = integrate_samples(samples)
    assert stats["wall_s"] == pytest.approx(2.0)
    assert stats["apu_joules"] == pytest.approx(20.0)
    assert stats["apu_watts_mean"] == pytest.approx(10.0)
    assert stats["apu_watts_peak"] == pytest.approx(10.0)
    assert stats["gpu_joules"] == 0.0
    assert stats["gpu_watts_mean"] is None
    assert stats["samples"] == 3


def test_integrate_trapezoid_ramp():
    samples = [
        PowerSample(0.0, 0.0, 0.0),
        PowerSample(1.0, 10.0, 20.0),
        PowerSample(2.0, 10.0, 20.0),
    ]
    stats = integrate_samples(samples)
    assert stats["apu_joules"] == pytest.approx(15.0)  # 5 + 10
    assert stats["gpu_joules"] == pytest.approx(30.0)  # 10 + 20
    assert stats["total_joules"] == pytest.approx(45.0)
    assert stats["apu_watts_mean"] == pytest.approx(7.5)
    assert stats["gpu_watts_peak"] == pytest.approx(20.0)
    assert stats["samples"] == 3


def test_integrate_handles_missing_sensor():
    stats = integrate_samples([PowerSample(0.0, None, None), PowerSample(1.0, None, None)])
    assert stats["apu_joules"] == 0.0
    assert stats["gpu_joules"] == 0.0
    assert stats["total_joules"] == 0.0
    assert stats["apu_watts_mean"] is None
    assert stats["apu_watts_peak"] is None
    assert integrate_samples([])["wall_s"] == 0.0


# ------------------------------------------------------------------ PowerMonitor

def test_find_apu_sensor_picks_amdgpu_power1_input(tmp_path):
    amd = tmp_path / "hwmon3"
    amd.mkdir()
    (amd / "name").write_text("amdgpu\n")
    (amd / "power1_average").write_text("1000000\n")
    (amd / "power1_input").write_text("2000000\n")
    other = tmp_path / "hwmon9"
    other.mkdir()
    (other / "name").write_text("k10temp\n")
    (other / "power1_input").write_text("3000000\n")

    assert find_apu_sensor(str(tmp_path)) == str(amd / "power1_input")
    assert find_apu_sensor(str(tmp_path / "missing")) is None


def test_monitor_reads_apu_microwatts_as_watts(tmp_path):
    sensor = tmp_path / "power1_input"
    sensor.write_text("31041000\n")
    monitor = PowerMonitor(apu_path=str(sensor), gpu_reader=None, threaded=False)
    assert monitor.sample(0.0).apu_w == pytest.approx(31.041)

    sensor.write_text("not-a-number\n")
    assert monitor.sample(0.1).apu_w is None


def test_monitor_integrates_mock_run(tmp_path):
    sensor = tmp_path / "power1_input"
    sensor.write_text("10000000\n")  # 10 W
    now = [0.0]
    monitor = PowerMonitor(
        apu_path=str(sensor),
        gpu_reader=lambda: 5.0,
        threaded=False,
        clock=lambda: now[0],
    )
    monitor.start()
    for t in (0.5, 1.0):
        now[0] = t
        monitor.sample()
    stats = monitor.stop()

    assert stats["wall_s"] == pytest.approx(1.0)
    assert stats["apu_joules"] == pytest.approx(10.0)
    assert stats["gpu_joules"] == pytest.approx(5.0)
    assert stats["total_joules"] == pytest.approx(15.0)
    assert stats["apu_watts_mean"] == pytest.approx(10.0)
    assert stats["gpu_watts_mean"] == pytest.approx(5.0)
    assert stats["samples"] >= 3
    assert stats["apu_sensor"] == str(sensor)


def test_parse_gpu_power():
    assert parse_gpu_power("1.97\n") == pytest.approx(1.97)
    assert parse_gpu_power("12.5 W") == pytest.approx(12.5)
    assert parse_gpu_power("[N/A]") is None
    assert parse_gpu_power("") is None


# ------------------------------------------------------------------- live smoke

def _live_sensors_available():
    return find_apu_sensor() is not None or shutil.which("nvidia-smi") is not None


@pytest.mark.skipif(not _live_sensors_available(), reason="no power sensors on this host")
def test_live_smoke_runs_and_shuts_down_cleanly():
    with PowerMonitor(poll_interval=0.05) as monitor:
        gpu_pid = monitor.gpu_pid
        time.sleep(0.4)
    stats = monitor.result()

    assert stats["wall_s"] > 0.3
    assert stats["samples"] >= 2
    assert stats["total_joules"] >= 0.0
    if gpu_pid:
        assert not Path(f"/proc/{gpu_pid}").exists()
