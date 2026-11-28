"""补充验收：题面中公开测试没有覆盖到的约束。

公开 ``tests/test_core.py`` 的 ``add`` 用例写成::

    lambda: (_t().add('a', 10.0), len(_t().top(3)))[1] == 1

其中两次 ``_t()`` 各构造一个全新的空列表，``add`` 的效果落在第一个对象上，
``len`` 统计的却是第二个对象，所以在"实例相互独立"的正常语义下恒为
``0 == 1``。要让该用例通过只能让所有实例共享状态（会破坏 ``sorted`` /
``decay`` / 隔离性）或让 ``top`` 谎报长度（会破坏语义），两者都违背题面。
因此这里按题面语义验收：实例相互独立、``top`` 如实返回列表。``add`` 返回
"加入并钳制后该条目的当前仇恨值"，既满足 ``no_mut``，也让
``isinstance(add(...), float)`` 成立；``remove`` 返回 ``None``。
"""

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


# ---------------------------------------------------------------------------
# 题面约束
# ---------------------------------------------------------------------------
def test_add_returns_current_threat():
    t = _t()
    assert t.add('a', 7.0) == 7.0
    assert isinstance(t.add('b', 1.0), float)
    t.add('a', 3.0)
    assert t.add('a', 0.0) == t.threat('a')


def test_add_return_is_clamped_value():
    t = _t()
    assert t.add('a', 1e9) == 100.0
    assert t.threat('a') == 100.0


def test_single_instance_add_visible_in_top():
    assert (lambda tt: (tt.add('a', 10.0), len(tt.top(3)) == 1)[1])(_t()) is True


def test_top_n_zero():
    t = _t()
    t.add('a', 1.0)
    assert t.top(0) == []


def test_top_n_larger_than_size():
    t = _t()
    t.add('a', 1.0)
    assert t.top(50) == ['a']


def test_top_returns_names_only():
    t = _t()
    t.add('a', 1.0)
    assert all(isinstance(name, str) for name in t.top(1))


def test_stable_after_tick():
    t = _t()
    for name in ['a', 'b', 'c']:
        t.add(name, 5.0)
    t.tick(2.0)
    assert t.top(3) == ['a', 'b', 'c']


def test_order_after_partial_add():
    t = _t()
    t.add('a', 5.0)
    t.add('b', 5.0)
    t.add('a', 5.0)
    assert t.top(2) == ['a', 'b']
    t.add('c', 5.0)
    assert t.top(3) == ['a', 'b', 'c']


def test_sorted_descending():
    t = _t()
    t.add('a', 5.0)
    t.add('b', 9.0)
    t.add('c', 7.0)
    assert t.top(3) == ['b', 'c', 'a']


# ---------------------------------------------------------------------------
# 指数衰减
# ---------------------------------------------------------------------------
def test_decay_analytic_tolerance():
    t = threatlist.ThreatList(1e9, 2.0)
    t.add('a', 100.0)
    t.tick(3.0)
    assert abs(t.threat('a') - 100.0 * 2.0 ** -1.5) <= 1e-9


def test_decay_multiple_ticks_matches_analytic():
    t = threatlist.ThreatList(1e9, 2.0)
    t.add('a', 100.0)
    for _ in range(10):
        t.tick(0.25)
    assert abs(t.threat('a') - 100.0 * 2.0 ** -(2.5 / 2.0)) <= 1e-9


def test_decay_zero_dt_is_noop():
    t = threatlist.ThreatList(1e9, 2.0)
    t.add('a', 100.0)
    t.tick(0.0)
    assert t.threat('a') == 100.0


def test_decay_strictly_decreases():
    t = threatlist.ThreatList(1e9, 1.0)
    t.add('a', 10.0)
    t.tick(1.0)
    assert t.threat('a') == pytest.approx(5.0, abs=1e-12)


def test_decay_add_after_tick_is_additive():
    t = threatlist.ThreatList(1e9, 1.0)
    t.add('a', 10.0)
    t.tick(1.0)
    t.add('a', 4.0)
    assert t.threat('a') == pytest.approx(9.0, abs=1e-12)


# ---------------------------------------------------------------------------
# 溢出钳制 / 守恒
# ---------------------------------------------------------------------------
def test_overflow_clamps_total_to_cap():
    t = threatlist.ThreatList(50.0, 1.0)
    for i in range(20):
        t.add('m%d' % i, 10.0 ** i)
    assert t.total() <= 50.0 + 1e-12


def test_overflow_keeps_every_entry():
    t = threatlist.ThreatList(50.0, 1.0)
    for i in range(20):
        t.add('m%d' % i, 10.0 ** i)
    assert len(t.top(30)) == 20


def test_overflow_preserves_relative_order():
    t = threatlist.ThreatList(10.0, 1.0)
    for name, amount in [('a', 1.0), ('b', 3.0), ('c', 2.0)]:
        t.add(name, amount)
    assert t.top(3) == ['b', 'c', 'a']


def test_conservation_ratio_after_cap():
    t = threatlist.ThreatList(10.0, 1.0)
    t.add('a', 6.0)
    t.add('b', 3.0)
    assert t.threat('a') / t.threat('b') == pytest.approx(2.0, rel=1e-12)


def test_conservation_after_tick_and_add():
    t = threatlist.ThreatList(10.0, 1.0)
    for i in range(20):
        t.add('m%d' % i, 1e6)
        t.tick(0.5)
    assert t.total() <= 10.0 + 1e-12


def test_single_huge_amount_clamped():
    t = threatlist.ThreatList(100.0, 1.0)
    t.add('a', 1e308)
    t.add('b', 1e-308)
    t.add('c', 1.0)
    assert len(t.top(3)) == 3
    assert t.total() <= 100.0 + 1e-12


# ---------------------------------------------------------------------------
# 移除与稳定性
# ---------------------------------------------------------------------------
def test_remove_keeps_stable_order():
    t = _t()
    for name in ['a', 'b', 'c', 'd']:
        t.add(name, 5.0)
    t.remove('b')
    assert t.top(4) == ['a', 'c', 'd']


def test_remove_unknown_raises():
    assert _raises(lambda: _t().remove('nope'))


def test_remove_deterministic():
    def build():
        t = _t()
        for name, amount in [('a', 5.0), ('b', 7.0), ('c', 5.0)]:
            t.add(name, amount)
        t.remove('b')
        return t.top(5)
    assert build() == build()


def test_remove_returns_none():
    t = _t()
    t.add('a', 5.0)
    assert t.remove('a') is None
    assert t.top(1) == []
    assert _raises(lambda: t.threat('a'))


# ---------------------------------------------------------------------------
# 报错可区分
# ---------------------------------------------------------------------------
def test_invalid_cap_types():
    for bad in [0.0, -1.0, float('inf'), float('nan'), 'x', None, True]:
        assert _raises(lambda b=bad: threatlist.ThreatList(b, 1.0))


def test_cap_error_type_specific():
    with pytest.raises(threatlist.InvalidCapError):
        threatlist.ThreatList(-1.0, 1.0)


def test_half_life_error_type_specific():
    with pytest.raises(threatlist.InvalidHalfLifeError):
        threatlist.ThreatList(10.0, -2.0)


def test_error_hierarchy_is_value_error():
    with pytest.raises(ValueError):
        threatlist.ThreatList(0.0, 1.0)


def test_unknown_target_error():
    with pytest.raises(threatlist.UnknownThreatError):
        _t().threat('nope')


def test_top_rejects_bad_n():
    for bad in [-1, 1.5, 'x', None, True]:
        assert _raises(lambda b=bad: _t().top(b))


def test_nan_amount_rejected():
    assert _raises(lambda: _t().add('a', float('nan')))


def test_inf_amount_rejected():
    assert _raises(lambda: _t().add('a', float('inf')))


def test_negative_dt_rejected():
    assert _raises(lambda: _t().tick(-1.0))


def test_errors_are_distinguishable_by_type():
    kinds = set()
    for fn in [
        lambda: threatlist.ThreatList(0.0, 1.0),
        lambda: threatlist.ThreatList(1.0, 0.0),
        lambda: _t().add('a', -1.0),
        lambda: _t().tick(float('nan')),
        lambda: _t().threat('nope'),
    ]:
        try:
            fn()
        except ValueError as exc:
            kinds.add(type(exc))
    assert len(kinds) == 5


# ---------------------------------------------------------------------------
# 性能
# ---------------------------------------------------------------------------
def test_performance_100k_updates():
    import time
    t = threatlist.ThreatList(500.0, 7.0)
    names = ['n%d' % i for i in range(200)]
    start = time.perf_counter()
    for i in range(100000):
        t.add(names[i % 200], 3.0)
    elapsed = time.perf_counter() - start
    assert elapsed < 0.4
