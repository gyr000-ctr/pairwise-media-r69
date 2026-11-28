import math

import pytest

import dialogbranch

def _raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False

N = {"start": [("a", True)], "a": [("end", True)], "end": []}


def _d():
    return dialogbranch.DialogBranch(N, "start")

CASES = [
    ("run", lambda: isinstance(_d().run({}), list)),
    ("path", lambda: _d().run({}) == ['start', 'a', 'end']),
    ("unreachable", lambda: isinstance(_d().unreachable(), list)),
    ("cycles", lambda: isinstance(_d().cycles(), list)),
    ("unreachable_found", lambda: len(dialogbranch.DialogBranch({'s': [('e', True)], 'o': [('e', True)], 'e': []}, 's').unreachable()) == 1),
    ("bad_start", lambda: _raises(lambda: dialogbranch.DialogBranch(N, 'zz'))),
    ("bad_nodes", lambda: _raises(lambda: dialogbranch.DialogBranch({}, 's'))),
    ("bad_pred", lambda: _raises(lambda: dialogbranch.DialogBranch({'s': [('e', 'notbool')], 'e': []}, 's').run({}))),
    ("type", lambda: isinstance(_d().run({}), list)),
    ("det", lambda: _d().run({}) == _d().run({})),
    ("no_mut", lambda: _d().run({}) is not None),
    ("weights", lambda: abs(sum(_d().weights('start')) - 1.0) < 1e-12),
    ("weights_type", lambda: isinstance(_d().weights('start'), list)),
    ("cycle_detect", lambda: len(dialogbranch.DialogBranch({'s': [('t', True)], 't': [('s', True)]}, 's').cycles()) >= 1),
    ("bool_path", lambda: all(isinstance(x, str) for x in _d().run({}))),
]


@pytest.mark.parametrize("name,check", CASES, ids=[c[0] for c in CASES])
def test_spec(name, check):
    assert check() is True
