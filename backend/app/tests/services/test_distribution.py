"""Sharing a short delivery between levels."""

from decimal import Decimal

import pytest

from app.services.distribution import allot
from app.services.distribution_export import qty_text

D = Decimal


@pytest.mark.parametrize(
    ("total", "needs", "expected"),
    [
        ("100", ["40", "20"], ["40", "20"]),  # enough: everyone gets their need
        ("60", ["40", "20"], ["40", "20"]),
        ("0", ["40", "20"], ["0", "0"]),
        ("30", ["40", "20"], ["20", "10"]),  # in proportion
        ("10", ["10", "10", "10"], ["4", "3", "3"]),  # whole pieces
        ("5", [], []),
        ("0.5", ["0.4", "0.4"], ["0.4", "0.1"]),  # never above the need
    ],
)
def test_allot(total: str, needs: list[str], expected: list[str]) -> None:
    got = allot(D(total), [D(n) for n in needs])
    assert got == [D(e) for e in expected]


@pytest.mark.parametrize("total", ["1", "7", "33.3", "99.999999"])
def test_allot_adds_up(total: str) -> None:
    needs = [D("13.5"), D("0.14"), D("61"), D("25.36")]
    got = allot(D(total), needs)
    assert sum(got) == D(total)
    assert all(0 <= g <= n for g, n in zip(got, needs, strict=True))


def test_qty_text() -> None:
    assert qty_text(D("1200"), "g") == "1.2 kg"
    assert qty_text(D("40"), "piece") == "40 pcs"
    assert qty_text(D("0"), "ml") == "0 ml"
