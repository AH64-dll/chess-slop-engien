from itertools import product

import numpy as np
import pytest

from replicate import target_screen


def test_screen_null():
    p = 1 / (1 + 10 ** (-100/400))
    assert target_screen([p]*64) == pytest.approx(1)
    # Check the expectation under two different distributions at the floor.
    for probs in ([p]*5, [p-.2,p+.2,p-.1,p+.1,p]):
        expectation = 0
        for outcomes in product([0,1],repeat=5):
            mass = np.prod([v if x else 1-v for x,v in zip(outcomes,probs)])
            expectation += mass * target_screen(outcomes)
        assert expectation <= 1+1e-12
    assert target_screen([1]*64) < 1
    assert target_screen([.5]*64) > 20
    with pytest.raises(ValueError):
        target_screen([1.5])
