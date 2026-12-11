"""Unit tests for the sample PR utility module."""

import pytest
from calculator import moving_average, safe_divide


def test_safe_divide() -> None:
    assert safe_divide(10, 2) == 5.0
    with pytest.raises(ZeroDivisionError):
        safe_divide(1, 0)


def test_moving_average() -> None:
    assert moving_average([2.0, 4.0, 6.0, 8.0], 2) == [3.0, 5.0, 7.0]
    assert moving_average([1.0], 3) == []
