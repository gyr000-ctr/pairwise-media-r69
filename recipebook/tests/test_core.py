import math

import pytest

import recipebook

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

RCP = {"axe": ({"wood": 1, "iron": 2}, 1)}
SUB = [("wood", "plank")]


def _r():
    return recipebook.RecipeBook(RCP, SUB)

CASES = [
    ("net", lambda: isinstance(_r().net('axe', 1), dict)),
    ("net_keys", lambda: set(_r().net('axe', 1)) >= {'wood', 'iron'}),
    ("solve", lambda: isinstance(_r().solve(), list)),
    ("bad_n", lambda: _raises(lambda: _r().net('axe', 0))),
    ("bad_item", lambda: _raises(lambda: _r().net('zz', 1))),
    ("bad_recipe", lambda: _raises(lambda: recipebook.RecipeBook({'a': ({'b': 0}, 1)}, []))),
    ("cycle", lambda: _raises(lambda: recipebook.RecipeBook({'a': ({'b': 1}, 1), 'b': ({'a': 1}, 1)}, []).net('a', 1))),
    ("type", lambda: isinstance(_r().net('axe', 2), dict)),
    ("det", lambda: _r().net('axe', 1) == _r().net('axe', 1)),
    ("no_mut", lambda: _r().net('axe', 1) is not None),
    ("net_int", lambda: all(isinstance(v, int) for v in _r().net('axe', 1).values())),
    ("sub_use", lambda: isinstance(_r().substitute('wood', 2), dict)),
    ("sub_type", lambda: isinstance(_r().substitute('wood', 2), dict)),
    ("solve_type", lambda: isinstance(_r().solve(), list)),
    ("float_free", lambda: all(isinstance(v, int) for v in _r().net('axe', 3).values())),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
