"""Tests for adviser.py (CPU four-rank PCA scenario adviser)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import numpy as np
import pytest

_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import adviser


def _make_correlated_residuals(seed: int = 7, n: int = 200) -> np.ndarray:
    rng = np.random.default_rng(seed)
    factors = rng.normal(size=(n, 3))
    weights = np.array(
        [
            [25.0, 5.0, 2.0],
            [24.0, 4.0, -3.0],
            [-18.0, 12.0, 6.0],
            [6.0, -20.0, 10.0],
        ],
        dtype=np.float64,
    )
    bias = np.array([-4.0, 3.0, 1.5, -2.5], dtype=np.float64)
    return bias + factors @ weights.T


class TestFit:
    def test_exact_rank3_mean_and_covariance_recovery(self) -> None:
        residuals = _make_correlated_residuals(seed=11, n=150)
        model = adviser.fit(residuals)

        scen = adviser.scenarios(model, [0.0, 0.0, 0.0, 0.0], mode="shared")
        assert scen.shape == (8, 4)
        assert scen.dtype == np.float64

        expected_mean = np.mean(residuals, axis=0)
        expected_cov = np.cov(residuals, rowvar=False, ddof=1)
        scen_mean = np.mean(scen, axis=0)
        centered = scen - scen_mean
        scen_cov = (centered.T @ centered) / 8.0

        np.testing.assert_allclose(scen_mean, expected_mean, atol=1e-10)
        np.testing.assert_allclose(scen_cov, expected_cov, atol=1e-10)
        assert model["n_samples"] == 150

    def test_standardizes_ranks_before_pca(self) -> None:
        # Construct full-rank data where rank 0 has huge scale so raw-covariance
        # PCA and correlation-PCA (standardized) produce distinct rank-3 fits.
        rng = np.random.default_rng(42)
        z = rng.normal(size=(400, 4))
        mix = np.array(
            [
                [1.0, 0.2, 0.2, 0.2],
                [0.2, 1.0, 0.3, -0.1],
                [0.2, 0.3, 1.0, 0.25],
                [0.2, -0.1, 0.25, 1.0],
            ]
        )
        scales = np.array([1000.0, 1.0, 1.0, 1.0])
        residuals = (z @ mix.T) * scales + np.array([10.0, -5.0, 2.0, 1.0])

        model = adviser.fit(residuals)
        loadings = np.asarray(model["loadings"], dtype=np.float64)
        std = np.asarray(model["std"], dtype=np.float64)
        w_std = loadings / std[:, None]

        # Compare against direct correlation-matrix eigendecomposition.
        corr = np.corrcoef(residuals, rowvar=False)
        evals, evecs = np.linalg.eigh(corr)
        top3_evals = evals[::-1][:3]
        top3_vecs = evecs[:, ::-1][:, :3]
        expected_corr_rank3 = (top3_vecs * top3_evals) @ top3_vecs.T

        np.testing.assert_allclose(model["eigenvalues"], top3_evals, atol=1e-10)
        np.testing.assert_allclose(w_std @ w_std.T, expected_corr_rank3, atol=1e-10)

        # Verify this differs from unstandardized covariance PCA.
        raw_cov = np.cov(residuals, rowvar=False, ddof=1)
        r_evals, r_evecs = np.linalg.eigh(raw_cov)
        raw_rank3 = (r_evecs[:, ::-1][:, :3] * r_evals[::-1][:3]) @ r_evecs[:, ::-1][:, :3].T
        assert not np.allclose(loadings @ loadings.T, raw_rank3, atol=1e-2)

    def test_json_serializable_and_round_trip(self) -> None:
        residuals = _make_correlated_residuals(seed=3, n=80)
        model = adviser.fit(residuals)

        payload = json.dumps(model, allow_nan=False)
        restored = json.loads(payload)
        assert restored == model

        scores = [80.0, 60.0, 45.0, 10.0]
        for mode in ("shared", "independent", "common", "runner"):
            np.testing.assert_array_equal(
                adviser.scenarios(model, scores, mode=mode, seed=123),
                adviser.scenarios(restored, scores, mode=mode, seed=123),
            )
            assert adviser.choose(model, scores, mode=mode, seed=123) == adviser.choose(
                restored, scores, mode=mode, seed=123
            )

    def test_constant_rank_and_all_constant_residuals(self) -> None:
        # One constant rank with non-zero mean.
        residuals = np.array(
            [
                [10.0, 5.0, -2.0, 1.0],
                [-10.0, 5.0, 4.0, -3.0],
                [4.0, 5.0, 1.0, 2.0],
                [-4.0, 5.0, -3.0, 0.0],
            ]
        )
        model = adviser.fit(residuals)
        assert model["std"][1] == 0.0
        assert model["mean"][1] == pytest.approx(5.0)
        assert model["loadings"][1] == [0.0, 0.0, 0.0]
        json.dumps(model, allow_nan=False)

        # All four ranks constant: zero loadings, mean shifts still apply.
        const = np.tile(np.array([-5.0, 0.0, 20.0, -10.0]), (5, 1))
        c_model = adviser.fit(const)
        assert c_model["std"] == [0.0, 0.0, 0.0, 0.0]
        assert c_model["loadings"] == [[0.0, 0.0, 0.0]] * 4
        assert c_model["common_std"] == 0.0
        assert adviser.choose(c_model, [100, 95, 85, 50], mode="shared") == 2

    def test_minimum_sample_sizes_and_collinear_residuals(self) -> None:
        for n in (2, 3):
            base = np.arange(1, n + 1, dtype=np.float64)[:, None]
            residuals = base * np.array([[10.0, -5.0, 20.0, 0.0]])
            model = adviser.fit(residuals)
            assert all(ev >= 0.0 for ev in model["eigenvalues"])
            scen = adviser.scenarios(model, [0.0, 0.0, 0.0, 0.0], mode="shared")
            expected_cov = np.cov(residuals, rowvar=False, ddof=1)
            centered = scen - np.mean(scen, axis=0)
            np.testing.assert_allclose((centered.T @ centered) / 8.0, expected_cov, atol=1e-10)


class TestModesAndChoose:
    def test_shared_vs_independent_correlation_effect(self) -> None:
        # Rank 0 and rank 1 share identical shocks (+40/-40), while rank 2 is
        # anti-correlated with rank 0. Under shared signs rank 1 never catches
        # rank 0, whereas rank 2 reverses rank 0 in 4/8 scenarios.
        rng = np.random.default_rng(0)
        f1 = rng.normal(scale=40.0, size=500)
        f2 = rng.normal(scale=5.0, size=500)
        residuals = np.column_stack([f1, f1, -f1, f2])
        model = adviser.fit(residuals)
        scores = [100.0, 95.0, 60.0, 0.0]

        assert adviser.choose(model, scores, mode="shared") == 2
        # Seed does not affect deterministic shared mode.
        np.testing.assert_array_equal(
            adviser.scenarios(model, scores, mode="shared", seed=0),
            adviser.scenarios(model, scores, mode="shared", seed=99),
        )

        # Under independent shuffling, rank 1's shock decouples from rank 0 so
        # rank 1 frequently wins the reversal count across seeds.
        ind_choices = [adviser.choose(model, scores, mode="independent", seed=s) for s in range(50)]
        assert 1 in ind_choices

    def test_independent_preserves_marginals_and_breaks_covariance(self) -> None:
        residuals = _make_correlated_residuals(seed=5, n=250)
        model = adviser.fit(residuals)
        scores = [120.0, 90.0, 60.0, 30.0]

        s_shared = adviser.scenarios(model, scores, mode="shared")
        s_ind_0 = adviser.scenarios(model, scores, mode="independent", seed=0)
        s_ind_0_repeat = adviser.scenarios(model, scores, mode="independent", seed=0)
        s_ind_1 = adviser.scenarios(model, scores, mode="independent", seed=1)

        np.testing.assert_array_equal(s_ind_0, s_ind_0_repeat)
        assert not np.array_equal(s_ind_0, s_ind_1)

        for r in range(4):
            np.testing.assert_allclose(np.sort(s_ind_0[:, r]), np.sort(s_shared[:, r]))

        # Average off-diagonal correlation across many independent seeds vanishes.
        cov_accum = np.zeros((4, 4), dtype=np.float64)
        n_seeds = 1000
        for s in range(n_seeds):
            sc = adviser.scenarios(model, [0.0, 0.0, 0.0, 0.0], mode="independent", seed=s)
            c = sc - np.mean(sc, axis=0)
            cov_accum += (c.T @ c) / 8.0
        mean_cov = cov_accum / n_seeds
        shared_cov = np.cov(residuals, rowvar=False, ddof=1)

        diag = np.diag(shared_cov)
        np.testing.assert_allclose(np.diag(mean_cov), diag, atol=1e-10)
        mean_corr = mean_cov / np.sqrt(np.outer(diag, diag))
        off_diag_corr = mean_corr - np.diag(np.diag(mean_corr))
        assert np.max(np.abs(off_diag_corr)) < 0.05

    def test_common_mode_pure_scalar_shift(self) -> None:
        residuals = _make_correlated_residuals(seed=9, n=120)
        model = adviser.fit(residuals)
        scores = [50.0, 50.0, 20.0, -10.0]

        scen = adviser.scenarios(model, scores, mode="common")
        assert scen.shape == (8, 4)
        shifts = scen - np.asarray(scores)[None, :]
        # Every rank receives the exact same scalar shift in each scenario.
        np.testing.assert_allclose(shifts, np.repeat(shifts[:, [0]], 4, axis=1), atol=1e-12)
        assert np.mean(shifts[:, 0]) == pytest.approx(model["common_mean"])
        assert np.std(shifts[:, 0], ddof=0) == pytest.approx(model["common_std"])
        # Common shift can never make a challenger strictly beat the incumbent.
        assert adviser.choose(model, scores, mode="common") == 1

        # On pure common-shift residuals, common and shared match identically.
        rng = np.random.default_rng(13)
        u = rng.normal(loc=7.5, scale=18.0, size=(100, 1))
        pure_model = adviser.fit(np.repeat(u, 4, axis=1))
        np.testing.assert_allclose(
            adviser.scenarios(pure_model, scores, mode="common"),
            adviser.scenarios(pure_model, scores, mode="shared"),
            atol=1e-10,
        )

        # Fallback when a minimal hand-crafted dict omits common_mean/common_std.
        minimal = {"mean": model["mean"], "loadings": model["loadings"]}
        fallback = adviser.scenarios(minimal, scores, mode="common")
        fb_shifts = fallback - np.asarray(scores)[None, :]
        np.testing.assert_allclose(fb_shifts, np.repeat(fb_shifts[:, [0]], 4, axis=1), atol=1e-12)

    def test_runner_mode_no_residual_and_always_runner_up(self) -> None:
        scores = [100.0, 75.0, 75.0, -5.0]
        scen = adviser.scenarios(None, scores, mode="runner")
        assert scen.shape == (8, 4)
        assert scen.dtype == np.float64
        np.testing.assert_array_equal(scen, np.tile(scores, (8, 1)))

        choice = adviser.choose(None, scores, mode="runner")
        assert type(choice) is int
        assert choice == 1

    def test_tie_breaking_and_strict_outranking(self) -> None:
        # Hand-crafted model with exact known scenarios.
        # Strict inequality: equal scores do NOT count as outranking.
        eq_model = {
            "mean": [0.0, 10.0, 10.0, 10.0],
            "loadings": [[0.0, 0.0, 0.0]] * 4,
        }
        assert adviser.choose(eq_model, [100.0, 90.0, 90.0, 90.0], mode="shared") == 1

        # Challenger 3 outranks incumbent in all 8 scenarios, others in 0.
        c3_model = {
            "mean": [0.0, 0.0, 0.0, 50.0],
            "loadings": [[0.0, 0.0, 0.0]] * 4,
        }
        idx = adviser.choose(c3_model, [100.0, 90.0, 80.0, 60.0], mode="shared")
        assert type(idx) is int
        assert idx == 3

        # Challengers 2 and 3 tie at 4/8 reversals while challenger 1 has 0 -> pick 2.
        tie23_model = {
            "mean": [0.0, 0.0, 0.0, 0.0],
            "loadings": [
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
                [30.0, 0.0, 0.0],
                [0.0, 50.0, 0.0],
            ],
        }
        assert adviser.choose(tie23_model, [100.0, 90.0, 80.0, 60.0], mode="shared") == 2

        # Challengers 1 and 2 tie at 4/8 reversals -> break tie in favor of rank 1.
        tie12_model = {
            "mean": [0.0, 0.0, 0.0, 0.0],
            "loadings": [
                [0.0, 0.0, 0.0],
                [20.0, 0.0, 0.0],
                [30.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
            ],
        }
        assert adviser.choose(tie12_model, [100.0, 90.0, 80.0, 60.0], mode="shared") == 1


class TestValidation:
    @pytest.mark.parametrize(
        "bad_residuals",
        [
            [],
            [[1.0, 2.0, 3.0, 4.0]],
            [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]],
            [[1.0, 2.0, 3.0, 4.0, 5.0], [1.0, 2.0, 3.0, 4.0, 5.0]],
            [1.0, 2.0, 3.0, 4.0],
            [[1.0, np.nan, 3.0, 4.0], [1.0, 2.0, 3.0, 4.0]],
            [[1.0, np.inf, 3.0, 4.0], [1.0, 2.0, 3.0, 4.0]],
            [[True, False, True, False], [False, True, False, True]],
            [["a", "b", "c", "d"], ["e", "f", "g", "h"]],
        ],
    )
    def test_fit_rejects_invalid_residuals(self, bad_residuals: object) -> None:
        with pytest.raises(ValueError):
            adviser.fit(bad_residuals)

    @pytest.mark.parametrize(
        "bad_scores",
        [
            [10.0, 5.0, 0.0],
            [10.0, 5.0, 0.0, -5.0, -10.0],
            [[10.0, 5.0, 0.0, -5.0]],
            [10.0, 20.0, 5.0, 0.0],
            [10.0, 10.0, 11.0, 0.0],
            [10.0, np.nan, 0.0, -5.0],
            [np.inf, 5.0, 0.0, -5.0],
            [True, True, False, False],
        ],
    )
    def test_scenarios_and_choose_reject_invalid_scores(self, bad_scores: object) -> None:
        model = adviser.fit(_make_correlated_residuals(n=20))
        with pytest.raises(ValueError):
            adviser.scenarios(model, bad_scores)
        with pytest.raises(ValueError):
            adviser.choose(model, bad_scores)

    def test_rejects_invalid_mode_and_model(self) -> None:
        model = adviser.fit(_make_correlated_residuals(n=20))
        scores = [50.0, 40.0, 30.0, 20.0]
        with pytest.raises(ValueError):
            adviser.scenarios(model, scores, mode="invalid")
        with pytest.raises(ValueError):
            adviser.choose(model, scores, mode="invalid")
        with pytest.raises(ValueError):
            adviser.scenarios("not-a-dict", scores, mode="shared")
        with pytest.raises(ValueError):
            adviser.scenarios({"mean": [0.0, 0.0, 0.0]}, scores, mode="shared")
        with pytest.raises(ValueError):
            adviser.scenarios(
                {"mean": [0.0, 0.0, 0.0, 0.0], "loadings": [[0.0, 0.0]] * 4},
                scores,
                mode="shared",
            )
        with pytest.raises(ValueError):
            adviser.scenarios(
                {"common_mean": 0.0, "common_std": -1.0},
                scores,
                mode="common",
            )
