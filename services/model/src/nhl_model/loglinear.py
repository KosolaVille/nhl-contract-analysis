"""Ridge Poisson regression with a log link: the mean of a count from a few inputs."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import exp

import numpy as np

RIDGE = 50.0  # on standardized coefficients


@dataclass(frozen=True)
class LogLinear:
    intercept: float
    coef: dict[str, float]
    rows: int

    def mean(self, x: Mapping[str, float]) -> float:
        return exp(self.intercept + sum(c * x[k] for k, c in self.coef.items()))

    def dump(self) -> dict:
        return {
            "intercept": round(self.intercept, 5),
            "coef": {k: round(v, 5) for k, v in self.coef.items()},
            "rows": self.rows,
        }

    @classmethod
    def load(cls, d: dict) -> LogLinear:
        return cls(d["intercept"], dict(d["coef"]), d["rows"])


def fit_poisson(X: np.ndarray, y: np.ndarray, names: Sequence[str]) -> LogLinear:
    mean, sd = X.mean(axis=0), X.std(axis=0)
    sd[sd == 0] = 1.0
    Z = np.column_stack([np.ones(len(X)), (X - mean) / sd])
    pen = np.full(Z.shape[1], RIDGE)
    pen[0] = 0.0
    b = np.zeros(Z.shape[1])
    b[0] = np.log(y.mean())
    for _ in range(50):
        mu = np.exp(Z @ b)
        step = np.linalg.solve((Z * mu[:, None]).T @ Z + np.diag(pen), Z.T @ (y - mu) - pen * b)
        b += step
        if np.abs(step).max() < 1e-9:
            break
    coef = b[1:] / sd
    return LogLinear(
        float(b[0] - coef @ mean),
        {k: float(c) for k, c in zip(names, coef, strict=True)},
        len(y),
    )
