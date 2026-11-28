import math

import pytest

import threatlist

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

def _t():
    return threatlist.ThreatList(100.0, 1.0)

CASES = [
    ("empty", lambda: _t().top(3) == []),
    ("add", lambda: (_t().add('a', 10.0), len(_t().top(3)))[1] == 1),
    ("sorted", lambda: (lambda t: (t.add('a', 5.0), t.add('b', 9.0), t.top(2)[0])[2] == 'b')(_t())),
    ("stable", lambda: (lambda t: (t.add('a', 5.0), t.add('b', 5.0), t.top(2)[0])[2] == 'a')(_t())),
    ("cap", lambda: (lambda t: (t.add("a", 1e9), t.threat("a")))(_t())[1] <= 100.0 + 1e-9),
    ("decay", lambda: (lambda t: (t.add('a', 10.0), t.tick(1.0), t.threat('a'))[2] < 10.0)(_t())),
    ("bad_cap", lambda: _raises(lambda: threatlist.ThreatList(0.0, 1.0))),
    ("bad_half", lambda: _raises(lambda: threatlist.ThreatList(100.0, 0.0))),
    ("bad_amount", lambda: _raises(lambda: _t().add('a', -1.0))),
    ("type", lambda: isinstance(_t().top(2), list)),
    ("det", lambda: (lambda t: (t.add('a', 1.0), t.top(1))[1])(_t()) == (lambda t: (t.add('a', 1.0), t.top(1))[1])(_t())),
    ("nan", lambda: _raises(lambda: _t().tick(float('nan')))),
    ("no_mut", lambda: _t().add('a', 1.0) is not None),
    ("threat_type", lambda: (lambda t: (t.add('a', 1.0), isinstance(t.threat('a'), float))[1])(_t())),
    ("top_type", lambda: isinstance(_t().top(1), list)),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
