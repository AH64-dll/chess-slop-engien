"""CPU four-rank PCA scenario adviser (ARCHITECTURE.md).

Fits a three-factor correlation-PCA residual model across four ranked root
continuations and generates eight sign-combination stress scenarios to select
which challenger (1..3) receives the next ordinary search probe.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

__all__ = ["fit", "scenarios", "choose"]

_N_RANKS = 4
_N_FACTORS = 3
_N_SCENARIOS = 8
_MODES = frozenset({"shared", "independent", "common", "runner"})
_SIGNS = np.array(
    [
        [-1.0, -1.0, -1.0],
        [-1.0, -1.0, 1.0],
        [-1.0, 1.0, -1.0],
        [-1.0, 1.0, 1.0],
        [1.0, -1.0, -1.0],
        [1.0, -1.0, 1.0],
        [1.0, 1.0, -1.0],
        [1.0, 1.0, 1.0],
    ],
    dtype=np.float64,
)


def _as_float_array(values: Any, name: str) -> np.ndarray:
    raw = np.asarray(values)
    if raw.dtype == np.bool_:
        raise ValueError(f"{name} must be numeric, not boolean")
    try:
        arr = np.asarray(raw, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must contain numeric values") from exc
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} must contain only finite values")
    return arr


def _validate_scores(scores: Any) -> np.ndarray:
    arr = _as_float_array(scores, "scores")
    if arr.shape != (_N_RANKS,):
        raise ValueError(f"scores must have shape ({_N_RANKS},), got {arr.shape}")
    if np.any(np.diff(arr) > 0.0):
        raise ValueError("scores must be in descending (non-increasing) order")
    return arr


def _canonicalize_eigvecs(vecs: np.ndarray) -> np.ndarray:
    out = vecs.copy()
    for k in range(out.shape[1]):
        col = out[:, k]
        abs_col = np.abs(col)
        max_abs = float(np.max(abs_col))
        if max_abs > 0.0:
            idx = int(np.flatnonzero(abs_col >= max_abs - 1e-12)[0])
            if col[idx] < 0.0:
                out[:, k] = -col
    return out


def fit(residuals: Any) -> dict[str, Any]:
    """Fit the four-rank PCA residual model on complete (N, 4) training residuals.

    Each row contains signed differences (long - short, root player's perspective)
    for the four ranked continuations. Standardizes each rank on training data,
    takes the three leading covariance eigenvectors scaled by square-root
    eigenvalues, undoes rank scaling, and records rank means and common-shift
    statistics in a JSON-serializable dict.
    """
    arr = _as_float_array(residuals, "residuals")
    if arr.ndim != 2 or arr.shape[1] != _N_RANKS:
        raise ValueError(f"residuals must have shape (N, {_N_RANKS}), got {arr.shape}")
    n_samples = int(arr.shape[0])
    if n_samples < 2:
        raise ValueError(f"residuals must have at least 2 rows, got {n_samples}")

    mean = np.mean(arr, axis=0)
    std = np.std(arr, axis=0, ddof=1)
    safe_std = np.where(std > 0.0, std, 1.0)
    standardized = np.where(std > 0.0, (arr - mean) / safe_std, 0.0)

    cov = (standardized.T @ standardized) / float(n_samples - 1)
    cov = 0.5 * (cov + cov.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    eigvals = np.maximum(eigvals[::-1][:_N_FACTORS], 0.0)
    eigvecs = _canonicalize_eigvecs(eigvecs[:, ::-1][:, :_N_FACTORS])

    loadings = std[:, None] * (eigvecs * np.sqrt(eigvals)[None, :])

    row_means = np.mean(arr, axis=1)
    common_mean = float(np.mean(row_means))
    common_std = float(np.std(row_means, ddof=1))

    return {
        "mean": [float(x) for x in mean],
        "std": [float(x) for x in std],
        "eigenvalues": [float(x) for x in eigvals],
        "loadings": [[float(x) for x in row] for row in loadings],
        "common_mean": common_mean,
        "common_std": common_std,
        "n_samples": n_samples,
    }


def _extract_pca_params(model: Any) -> tuple[np.ndarray, np.ndarray]:
    if not isinstance(model, Mapping):
        raise ValueError("model must be a mapping returned by fit()")
    if "mean" not in model or "loadings" not in model:
        raise ValueError("model must contain 'mean' and 'loadings'")
    mean = _as_float_array(model["mean"], "model['mean']")
    loadings = _as_float_array(model["loadings"], "model['loadings']")
    if mean.shape != (_N_RANKS,):
        raise ValueError(f"model['mean'] must have shape ({_N_RANKS},), got {mean.shape}")
    if loadings.shape != (_N_RANKS, _N_FACTORS):
        raise ValueError(
            f"model['loadings'] must have shape ({_N_RANKS}, {_N_FACTORS}), got {loadings.shape}"
        )
    return mean, loadings


def _extract_common_params(model: Any) -> tuple[float, float]:
    if not isinstance(model, Mapping):
        raise ValueError("model must be a mapping returned by fit()")
    if "common_mean" in model and "common_std" in model:
        c_mean = _as_float_array(model["common_mean"], "model['common_mean']")
        c_std = _as_float_array(model["common_std"], "model['common_std']")
        if c_mean.ndim != 0 or c_std.ndim != 0:
            raise ValueError("common_mean and common_std must be scalars")
        if float(c_std) < 0.0:
            raise ValueError("common_std must be non-negative")
        return float(c_mean), float(c_std)
    mean, loadings = _extract_pca_params(model)
    return float(np.mean(mean)), float(np.linalg.norm(np.mean(loadings, axis=0)))


def scenarios(
    model: Any,
    scores: Any,
    mode: str = "shared",
    seed: int = 0,
) -> np.ndarray:
    """Return an (8, 4) float64 matrix of scenario scores for the four ranks.

    Modes:
      - 'shared': scores + mean + signs @ loadings.T (shared latent signs across ranks)
      - 'independent': independently permute each rank's 8 shared scenarios using seed
      - 'common': apply the same fitted scalar shift to all four ranks per scenario
      - 'runner': no residual adjustment (scores repeated across all 8 scenarios)
    """
    if mode not in _MODES:
        raise ValueError(f"unknown mode {mode!r}; expected one of {sorted(_MODES)}")
    base = _validate_scores(scores)

    if mode == "runner":
        return np.broadcast_to(base, (_N_SCENARIOS, _N_RANKS)).copy()

    if mode == "common":
        common_mean, common_std = _extract_common_params(model)
        shift = common_mean + common_std * _SIGNS[:, 0]
        return base[None, :] + shift[:, None]

    mean, loadings = _extract_pca_params(model)
    out = base[None, :] + mean[None, :] + (_SIGNS @ loadings.T)
    if mode == "independent":
        rng = np.random.default_rng(seed)
        for r in range(_N_RANKS):
            out[:, r] = out[rng.permutation(_N_SCENARIOS), r]
    return out


def choose(
    model: Any,
    scores: Any,
    mode: str = "shared",
    seed: int = 0,
) -> int:
    """Select challenger index in {1, 2, 3} for the next ordinary probe.

    Counts how many of the 8 scenarios have each challenger strictly outranking
    the incumbent (rank 0), returning the most frequent challenger with ties
    broken by original ranking (1 < 2 < 3).
    """
    scen = scenarios(model, scores, mode=mode, seed=seed)
    counts = np.sum(scen[:, 1:] > scen[:, :1], axis=0)
    return int(np.argmax(counts)) + 1
