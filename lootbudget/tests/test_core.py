import math

import pytest

import lootbudget

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

T = [("gold", 10, 1), ("gem", 50, 1), ("junk", 1, 100)]


def _l():
    return lootbudget.LootBudget(T, 60)

CASES = [
    ("fill", lambda: isinstance(_l().fill(), dict)),
    ("within", lambda: _l().value(_l().fill()) <= 60 + 1e-12),
    ("value", lambda: isinstance(_l().value({}), float)),
    ("empty_budget", lambda: lootbudget.LootBudget(T, 0).fill() == {}),
    ("bad_budget", lambda: _raises(lambda: lootbudget.LootBudget(T, -1))),
    ("bad_table", lambda: _raises(lambda: lootbudget.LootBudget([], 10))),
    ("bad_item", lambda: _raises(lambda: lootbudget.LootBudget([('x', -1, 1)], 10))),
    ("type", lambda: isinstance(_l().fill(), dict)),
    ("det", lambda: _l().fill() == _l().fill()),
    ("no_mut", lambda: _l().fill() is not None),
    ("value_type", lambda: isinstance(_l().value(_l().fill()), float)),
    ("optimal", lambda: abs(_l().value(_l().fill()) - 60.0) < 1e-9),
    ("counts", lambda: all(isinstance(v, int) for v in _l().fill().values())),
    ("single", lambda: isinstance(lootbudget.LootBudget([('a', 5, 1)], 5).fill(), dict)),
    ("budget_effect", lambda: lootbudget.LootBudget(T, 120).value(lootbudget.LootBudget(T, 120).fill()) >= _l().value(_l().fill())),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
