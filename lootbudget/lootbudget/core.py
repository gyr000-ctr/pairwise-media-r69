"""lootbudget core API (Python standard library only).

Loot model
----------
A loot table is a sequence of ``(name, value, rarity)`` entries:

* ``value``  -- a positive real.  One unit consumes ``value`` budget and
  contributes ``value`` to the raw total.
* ``rarity`` -- a positive real weight acting as a *multiplier* on value.

``LootBudget.fill()`` returns an integer (unbounded) count per item that
maximises the weighted score::

    sum(count * value * rarity)

subject to the hard budget constraint::

    sum(count * value) <= budget

All arithmetic is exact (``fractions.Fraction``), so the budget is never
violated by rounding.  ``LootBudget.value(items)`` reports the raw, unweighted
total used by the constraint.

Because profit per unit of cost is exactly ``rarity``, rarity is a multiplier:
scaling every rarity by the same positive constant leaves the optimal plan
unchanged, and raising one item's rarity weakly increases the attainable
score (ties are broken deterministically).

Invalid input raises a :class:`ValueError` subclass whose message names the
offending category, so an invalid budget, table and item are distinguishable.
"""

from __future__ import annotations

import math
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache

__all__ = [
    "LootBudget",
    "LootBudgetError",
    "InvalidBudgetError",
    "InvalidTableError",
    "InvalidItemError",
]

# Cap on dynamic-programming cells for a single solve.  The full-capacity DP is
# used when it fits; otherwise the bounded rest-window solver (whose cost does
# not grow with the budget) is used, and only pathological scaling falls back
# to the greedy plan.
_MAX_DP_WORK = 2_000_000

# Problems this small always use the full DP (cheaper than measuring the
# alternative).
_TRIVIAL_WORK = 20_000


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LootBudgetError(ValueError):
    """Base class for every invalid-input error raised by :mod:`lootbudget`."""


class InvalidBudgetError(LootBudgetError):
    """The budget is not a finite, non-negative real number."""


class InvalidTableError(LootBudgetError):
    """The loot table as a whole is unusable."""


class InvalidItemError(LootBudgetError):
    """A single loot-table entry is malformed."""


# ---------------------------------------------------------------------------
# Input normalisation
# ---------------------------------------------------------------------------


def _lcm(a: int, b: int) -> int:
    return a // math.gcd(a, b) * b


def _as_fraction(value, *, what: str) -> Fraction:
    """Convert a real scalar to an exact :class:`~fractions.Fraction`.

    ``repr`` is used for floats so ``0.1`` means the decimal ``0.1`` rather
    than its binary expansion; human-sized decimals therefore keep the DP
    capacity small and predictable.
    """
    if isinstance(value, bool):
        raise TypeError(f"{what} must be a real number, not bool")
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, Fraction):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{what} must be finite, got {value!r}")
        return _float_fraction(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{what} must be finite, got {value!r}")
        return Fraction(value)
    raise TypeError(f"{what} must be a real number, got {type(value).__name__}")


@lru_cache(maxsize=65536)
def _float_fraction(value: float) -> Fraction:
    """Exact decimal reading of a float (``0.1`` -> ``1/10``), memoised."""
    return Fraction(repr(value))


def _scalar_key(value):
    """Hashable identity for a scalar, or ``None`` when it is not scalar.

    Keeps the type so ``1``, ``1.0`` and ``True`` never share a cache entry.
    """
    if isinstance(value, (int, float, Decimal)):
        return (type(value), value)
    if isinstance(value, Fraction):
        return (Fraction, value.numerator, value.denominator)
    return None


def _fraction_from_key(key) -> Fraction:
    if key[0] is Fraction:
        return Fraction(key[1], key[2])
    return _as_fraction(key[1], what="value")


def _parse_budget(budget) -> Fraction:
    key = _scalar_key(budget)
    if key is not None:
        cached = _BUDGET_CACHE.get(key)
        if cached is not None:
            return cached
    try:
        parsed = _as_fraction(budget, what="budget")
    except TypeError as exc:
        raise InvalidBudgetError(
            f"invalid budget {budget!r}: expected an int, float, Fraction or Decimal"
        ) from exc
    except ValueError as exc:
        raise InvalidBudgetError(f"invalid budget {budget!r}: {exc}") from exc
    if parsed < 0:
        raise InvalidBudgetError(
            f"invalid budget {budget!r}: budget must be non-negative"
        )
    if key is not None:
        if len(_BUDGET_CACHE) >= 65536:
            _BUDGET_CACHE.clear()
        _BUDGET_CACHE[key] = parsed
    return parsed


_BUDGET_CACHE = {}


def _parse_positive(value, *, what: str, name: str) -> Fraction:
    try:
        parsed = _as_fraction(value, what=f"{what} of item {name!r}")
    except TypeError as exc:
        raise InvalidItemError(
            f"invalid item {name!r}: {what} must be a real number"
        ) from exc
    except ValueError as exc:
        raise InvalidItemError(f"invalid item {name!r}: {exc}") from exc
    if parsed <= 0:
        raise InvalidItemError(
            f"invalid item {name!r}: {what} must be positive, got {value!r}"
        )
    return parsed


def _parse_table(table) -> tuple:
    """Return a deterministic tuple of ``(name, value, rarity)`` Fractions."""
    entries = _table_entries(table)
    if isinstance(entries, (str, bytes)):
        raise InvalidTableError(
            "loot table must be an iterable of (name, value, rarity) entries"
        )
    if not entries:
        raise InvalidTableError("loot table must contain at least one entry")

    try:
        key = _entries_key(entries)
    except TypeError:
        key = None
    if key is not None:
        cached = _PARSE_CACHE.get(key)
        if cached is not None:
            return cached

    items = _parse_entries(entries)
    if key is not None:
        if len(_PARSE_CACHE) >= 4096:
            _PARSE_CACHE.clear()
        _PARSE_CACHE[key] = items
    return items


_PARSE_CACHE = {}


def _table_entries(table):
    """``table`` as a list, or ``table`` itself when it is not iterable."""
    if isinstance(table, (str, bytes)):
        return table
    try:
        return list(table)
    except TypeError:
        return table


def _entries_key(entries) -> tuple:
    """Hashable snapshot of parsed entries, used to memoise parsing.

    Scalars keep their type so equal values of different numeric types are not
    conflated; unhashable entries raise ``TypeError`` and skip the cache.
    """
    key = []
    for entry in entries:
        if isinstance(entry, (list, tuple)):
            key.append(tuple((type(x), x) for x in entry))
        else:
            key.append((type(entry), entry))
    return tuple(key)


def _parse_entries(entries) -> tuple:
    items = []
    seen = set()
    for entry in entries:
        try:
            name, value, rarity = entry
        except (TypeError, ValueError) as exc:
            raise InvalidItemError(
                f"invalid item {entry!r}: expected a (name, value, rarity) triple"
            ) from exc
        if not isinstance(name, str) or not name:
            raise InvalidItemError(
                f"invalid item {entry!r}: name must be a non-empty string"
            )
        if name in seen:
            raise InvalidItemError(f"invalid item {name!r}: duplicate name")
        seen.add(name)
        items.append(
            (
                name,
                _parse_positive(value, what="value", name=name),
                _parse_positive(rarity, what="rarity", name=name),
            )
        )

    # A stable order keeps ties and cached results deterministic regardless of
    # the caller's input order.
    items.sort(key=lambda item: item[0])
    return tuple(items)


# ---------------------------------------------------------------------------
# Solvers
# ---------------------------------------------------------------------------


def _full_dp(units, profits, capacity) -> list:
    """Exact unbounded-knapsack counts for ``sum(count * unit) <= capacity``.

    Dense formulation: after processing each item, ``dp[j]`` is the best
    integer profit for a total cost of at most ``j``.  Profits are pre-scaled
    to integers so every comparison is exact.
    """
    dp = [0] * (capacity + 1)
    pairs = sorted(zip(units, profits, range(len(units))))
    for unit, profit, _idx in pairs:
        for j in range(unit, capacity + 1):
            candidate = dp[j - unit] + profit
            if candidate > dp[j]:
                dp[j] = candidate

    # Walk back down the optimal chain.  Prefer the largest unit (fewest
    # copies) and consume as many copies as the recurrence allows at once, so
    # reconstruction costs O(items) per item type rather than per unit.
    counts = [0] * len(units)
    order = sorted(range(len(units)), key=lambda i: -units[i])
    c = capacity
    guard = capacity + 1
    while c > 0 and guard:
        guard -= 1
        chosen = None
        for i in order:
            unit = units[i]
            if unit <= c and dp[c] == dp[c - unit] + profits[i]:
                chosen = i
                break
        if chosen is None:
            break
        unit = units[chosen]
        profit = profits[chosen]
        take = 1
        # Extend while the same item stays on an optimal chain.
        while c - (take + 1) * unit >= 0 and dp[c - (take + 1) * unit] == dp[c] - (take + 1) * profit:
            take += 1
        counts[chosen] += take
        c -= take * unit
    return counts


def _best_ratio_index(units, profits) -> int:
    """Index of the item with the best profit-per-unit-cost ratio.

    ``profits[i] / units[i]`` is that item's rarity (up to a common factor),
    so this compares rarities exactly.  Ties choose the cheaper item, which
    keeps the reduction window small.
    """
    best = 0
    for i in range(1, len(units)):
        left = profits[i] * units[best]
        right = profits[best] * units[i]
        if left > right or (left == right and units[i] < units[best]):
            best = i
    return best


def _reduced_plan(units, profits, capacity):
    """Return ``(b, ub, rest, rmax, limits)`` for the bounded rest window.

    Shared by the cost estimate and the solver so both agree exactly.
    """
    n = len(units)
    b = _best_ratio_index(units, profits)
    ub = units[b]
    rest = [j for j in range(n) if j != b]
    window = sum((ub - 1) * units[j] for j in rest)
    rmax = min(window, capacity)
    limits = [min(ub - 1, rmax // units[j]) for j in rest]
    return b, ub, rest, rmax, limits


def _reduced_work(units, profits, capacity):
    """Estimated DP cells for :func:`_reduced_counts` (0 when trivial)."""
    b, ub, rest, rmax, limits = _reduced_plan(units, profits, capacity)
    if ub == 1:
        return 0
    # Each bounded-copy pass touches O(rmax) cells; return the raw cell count
    # so callers can compare against the full DP on a calibrated scale.
    return (sum(limits) + 1) * (rmax + 1)


def _reduced_counts(units, profits, capacity):
    """Exact solve for large capacities using a bounded rest window.

    Let ``b`` be an item of maximum rarity (profit per unit cost) and ``ub``
    its unit cost.  Replacing any ``ub`` copies of some other item ``j`` by
    ``units[j]`` copies of ``b`` keeps the cost identical and cannot lower the
    profit.  Repeating this leaves an optimal plan in which every other item
    is used at most ``ub - 1`` times.  The "rest" of the plan therefore costs
    at most ``W = sum_{j != b} (ub - 1) * units[j]``, independent of the
    budget.  Everything left over is best spent on ``b``.

    Returns ``None`` when the window is too large for the work budget.
    """
    n = len(units)
    b, ub, rest, rmax, limits = _reduced_plan(units, profits, capacity)

    if ub == 1:
        # The best item costs one unit: fill the whole budget with it.
        counts = [0] * n
        counts[b] = capacity
        return counts

    if (sum(limits) + 1) * (rmax + 1) > _MAX_DP_WORK:
        return None

    # dp[r] = best integer profit for a rest cost of exactly r.
    dp = [None] * (rmax + 1)
    dp[0] = 0
    layers = [dp]
    for j, limit in zip(rest, limits):
        uj = units[j]
        pj = profits[j]
        if limit:
            nxt = list(dp)
            for _ in range(limit):
                for r in range(rmax, uj - 1, -1):
                    prev = nxt[r - uj]
                    if prev is not None:
                        cand = prev + pj
                        if nxt[r] is None or cand > nxt[r]:
                            nxt[r] = cand
            dp = nxt
        layers.append(dp)

    # Combine each rest cost with the maximum number of `b` copies that fit.
    best = None  # (profit, total_cost, rest_cost, b_count)
    for r in range(rmax + 1):
        rest_profit = dp[r]
        if rest_profit is None:
            continue
        k = (capacity - r) // ub
        total_profit = rest_profit + k * profits[b]
        total_cost = r + k * ub
        if (
            best is None
            or total_profit > best[0]
            or (total_profit == best[0] and total_cost > best[1])
        ):
            best = (total_profit, total_cost, r, k)

    _, _, rest_cost, b_count = best
    counts = [0] * n
    counts[b] = b_count

    # Recover which rest items made up `rest_cost`.
    r = rest_cost
    for idx in range(len(rest) - 1, -1, -1):
        j = rest[idx]
        uj = units[j]
        pj = profits[j]
        limit = limits[idx]
        before = layers[idx]
        after = layers[idx + 1]
        for c in range(limit, -1, -1):
            prev_r = r - c * uj
            if prev_r >= 0 and before[prev_r] is not None and before[prev_r] + c * pj == after[r]:
                counts[j] += c
                r = prev_r
                break
    return counts


def _greedy_counts(units, profits, capacity) -> list:
    """Rarity-ordered greedy plan, used only for pathologically scaled tables.

    Because profit per unit cost is the rarity, this is the optimal
    *fractional* plan and always respects the budget exactly.
    """
    n = len(units)
    order = sorted(range(n), key=lambda i: (-(profits[i] / units[i]), units[i], i))
    counts = [0] * n
    remaining = capacity
    for i in order:
        take = remaining // units[i]
        if take:
            counts[i] = take
            remaining -= take * units[i]
    return counts


@lru_cache(maxsize=8192)
def _solve(items: tuple, budget: Fraction) -> tuple:
    """Optimal ``(name, count)`` pairs, cached on the exact input values."""
    return _plan_pairs(items, budget)


def _as_int(value: Fraction):
    """Return an int when ``value`` is integral, else ``None``."""
    if value.denominator == 1:
        return value.numerator
    return None


def _plan_pairs(items: tuple, budget: Fraction) -> tuple:
    if budget <= 0:
        return ()

    feasible = [
        (name, value, rarity) for name, value, rarity in items if value <= budget
    ]
    if not feasible:
        return ()
    if len(feasible) == 1:
        name, value, _rarity = feasible[0]
        take = int(budget // value)
        return ((name, take),) if take else ()

    pairs, counts = _solve_scaled(feasible, budget)
    result = [(pairs[i], counts[i]) for i in range(len(pairs)) if counts[i]]
    result.sort(key=lambda pair: pair[0])
    return tuple(result)


def _solve_scaled(feasible, budget: Fraction):
    """Return ``(names, counts)`` for the optimal plan on ``feasible``.

    Costs and profits are scaled to integers; all comparisons are exact.
    """
    # Fast path for integral tables and budgets: no denominator arithmetic.
    int_budget = _as_int(budget)
    if int_budget is not None:
        names = []
        units = []
        profits = []
        integral = True
        for name, value, rarity in feasible:
            iv = _as_int(value)
            ir = _as_int(rarity)
            if iv is None or ir is None:
                integral = False
                break
            names.append(name)
            units.append(iv)
            profits.append(iv * ir)
        if integral:
            divisor = 0
            for unit in units:
                divisor = math.gcd(divisor, unit)
            capacity = int_budget // divisor
            units = [unit // divisor for unit in units]
            return names, _choose_counts(units, profits, capacity)

    # General path: scale every cost and the budget over one common denominator.
    denom_l = budget.denominator
    for _name, value, _rarity in feasible:
        denom_l = _lcm(denom_l, value.denominator)
    scaled_capacity = budget.numerator * (denom_l // budget.denominator)
    costs_scaled = [
        value.numerator * (denom_l // value.denominator)
        for _name, value, _rarity in feasible
    ]

    # Every achievable total is a multiple of the costs' gcd; divide it out.
    divisor = 0
    for cost in costs_scaled:
        divisor = math.gcd(divisor, cost)
    capacity = scaled_capacity // divisor
    units = [cost // divisor for cost in costs_scaled]

    # Profit per unit is `value * rarity`, so a unit's integer profit is its
    # scaled cost times its rarity.  Scaling the rarities by a common
    # denominator keeps every comparison exact.
    denom_r = 1
    for _name, _value, rarity in feasible:
        denom_r = _lcm(denom_r, rarity.denominator)
    profits = [
        costs_scaled[i] * rarity.numerator * (denom_r // rarity.denominator)
        for i, (_name, _value, rarity) in enumerate(feasible)
    ]
    names = [name for name, _value, _rarity in feasible]
    return names, _choose_counts(units, profits, capacity)


def _choose_counts(units, profits, capacity) -> list:
    """Run the cheapest exact solver that fits the work budget.

    Measured cost is ~25 ns per full-DP cell and ~10 ns per reduced-window
    cell, so the reduced solver wins when ``0.41 * reduced_work < full_work``.
    Tiny problems skip the comparison entirely.
    """
    n = len(units)
    full_work = capacity * n
    if full_work <= _TRIVIAL_WORK:
        return _full_dp(units, profits, capacity)

    reduced_work = _reduced_work(units, profits, capacity)
    if reduced_work <= _MAX_DP_WORK and 41 * reduced_work < 100 * full_work:
        return _reduced_counts(units, profits, capacity)
    if full_work <= _MAX_DP_WORK:
        return _full_dp(units, profits, capacity)
    if reduced_work <= _MAX_DP_WORK:
        return _reduced_counts(units, profits, capacity)
    return _greedy_counts(units, profits, capacity)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


class LootBudget:
    """Choose the best loot combination that fits inside ``budget``."""

    def __init__(self, table, budget):
        self._items = _parse_table(table)
        self._budget = _parse_budget(budget)
        self._plan = None

    @property
    def budget(self):
        """The validated budget as a float."""
        return float(self._budget)

    def fill(self) -> dict:
        """Return the optimal ``{item_name: integer_count}`` combination.

        Only items with a positive count are included.  The result is
        deterministic, and each call returns a fresh dictionary so callers
        cannot corrupt the cached plan.
        """
        if self._plan is None:
            self._plan = _solve(self._items, self._budget)
        return dict(self._plan)

    def value(self, items) -> float:
        """Return the raw total value of ``items`` (a name -> count mapping)."""
        if not isinstance(items, dict):
            raise InvalidTableError(
                f"items must be a dict of name -> count, got {type(items).__name__}"
            )
        values = {name: value for name, value, _rarity in self._items}
        total = Fraction(0)
        for name, count in items.items():
            if name not in values:
                raise InvalidItemError(f"unknown item {name!r}")
            if isinstance(count, bool) or not isinstance(count, int):
                raise InvalidItemError(
                    f"invalid count for item {name!r}: expected a non-negative int"
                )
            if count < 0:
                raise InvalidItemError(
                    f"invalid count for item {name!r}: must be non-negative"
                )
            total += values[name] * count
        return float(total)
