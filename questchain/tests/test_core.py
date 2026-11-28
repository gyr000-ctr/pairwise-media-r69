import math

import pytest

import questchain

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

E = [("a", "b"), ("b", "c")]
X = [("x1", "x2")]


def _q():
    return questchain.QuestChain(E, X)

CASES = [
    ("chain", lambda: isinstance(_q().chain('c'), list)),
    ("chain_len", lambda: len(_q().chain('c')) == 3),
    ("order", lambda: isinstance(_q().order(), list)),
    ("cycle", lambda: _raises(lambda: questchain.QuestChain([('a', 'b'), ('b', 'a')], []).order())),
    ("exclusive", lambda: _raises(lambda: _q().check_exclusive(['x1', 'x2']))),
    ("accept", lambda: isinstance(_q().can_accept(['a', 'b'], 'c'), bool)),
    ("not_ready", lambda: _q().can_accept([], 'c') is False),
    ("bad_edge", lambda: _raises(lambda: questchain.QuestChain([('a',)], []))),
    ("type", lambda: isinstance(_q().chain('b'), list)),
    ("det", lambda: _q().chain('c') == _q().chain('c')),
    ("no_mut", lambda: _q().chain('b') is not None),
    ("nan", lambda: _raises(lambda: _q().chain(float('nan')))),
    ("missing", lambda: _raises(lambda: _q().chain('zz'))),
    ("done_reentry", lambda: _q().can_accept(['a', 'b', 'c'], 'c') is False),
    ("order_type", lambda: isinstance(_q().order(), list)),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
