"""recipebook: net production and substitute materials.

Only the Python standard library is used.

Model
-----
``recipes`` maps an item to ``(ingredients, output)`` where ``ingredients``
maps each input item to the quantity consumed and ``output`` is the number of
units produced by one craft.

``substitutes`` is a sequence of groups (pairs by convention).  Members of a
group are interchangeable materials.  A group partitions items: an item may
belong to at most one group.  When an item that has a recipe is required but
its group also contains a raw (recipe-less) member, the requirement is
satisfied by that raw member instead.  This keeps the total consumption
within the group unchanged (conservation), it only routes the consumption to
an interchangeable member.

``net(item, n)`` returns the raw materials (items without a recipe) needed to
obtain ``n`` units of ``item``.  Crafting happens in whole batches: a batch
count is rounded up once per item after all consumers have been aggregated, so
intermediate products are never counted twice.

Cycles are solved with Gaussian elimination.  A cyclic recipe group yields a
linear system ``A @ b = d`` where ``b`` is the number of crafts of every
member and ``d`` the outside demand.  The exact craft counts are rounded up to
whole batches.  Inconsistent systems (including the plain two-item zero-yield
cycle) raise :class:`CyclicRecipeError`.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Iterable, Mapping, Sequence
from numbers import Integral

__all__ = [
    "RecipeBook",
    "RecipeBookError",
    "InvalidRecipeError",
    "InvalidItemError",
    "InvalidQuantityError",
    "UnknownItemError",
    "CyclicRecipeError",
    "InvalidSubstituteGroup",
    "DuplicateSubstituteMember",
    "AmbiguousSubstituteGroup",
    "TOL",
]

#: Numerical tolerance used for pivot selection / consistency checks.
TOL = 1e-9


class RecipeBookError(ValueError):
    """Base class for every recipe book error (still a ``ValueError``)."""


class InvalidRecipeError(RecipeBookError):
    """A recipe entry is malformed (quantity <= 0, bad output, ...)."""


class InvalidItemError(RecipeBookError):
    """An item argument is not a valid hashable item."""


class InvalidQuantityError(RecipeBookError):
    """A requested quantity is not a positive integer."""


class UnknownItemError(RecipeBookError):
    """The item does not occur anywhere in the recipe book."""


class CyclicRecipeError(RecipeBookError):
    """A cyclic recipe system has no valid (non-negative) solution."""


class InvalidSubstituteGroup(RecipeBookError):
    """A substitute group entry is malformed."""


class DuplicateSubstituteMember(InvalidSubstituteGroup):
    """The same item appears twice inside one substitute group."""


class AmbiguousSubstituteGroup(InvalidSubstituteGroup):
    """An item belongs to more than one substitute group."""


# ---------------------------------------------------------------------------
# validation helpers


def _is_item(value):
    """Return True for hashable, well-defined item identifiers."""
    if value is None or isinstance(value, bool):
        return False
    try:
        hash(value)
    except TypeError:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    return True


def _is_positive_int(value):
    return (
        isinstance(value, Integral)
        and not isinstance(value, bool)
        and value > 0
    )


def _validate_recipes(recipes):
    if not isinstance(recipes, Mapping):
        raise InvalidRecipeError("recipes must be a mapping")

    validated = {}
    for item, spec in recipes.items():
        if not _is_item(item):
            raise InvalidRecipeError("invalid recipe item: %r" % (item,))
        if (
            isinstance(spec, (str, bytes, bytearray, Mapping))
            or not isinstance(spec, Sequence)
            or len(spec) != 2
        ):
            raise InvalidRecipeError(
                "recipe for %r must be an (ingredients, output) pair" % (item,)
            )
        ingredients, output = spec
        if not isinstance(ingredients, Mapping):
            raise InvalidRecipeError(
                "ingredients for %r must be a mapping" % (item,)
            )
        if not _is_positive_int(output):
            raise InvalidRecipeError(
                "output for %r must be a positive integer" % (item,)
            )
        validated_ingredients = {}
        for ingredient, quantity in ingredients.items():
            if not _is_item(ingredient):
                raise InvalidRecipeError(
                    "invalid ingredient %r in recipe %r" % (ingredient, item)
                )
            if not _is_positive_int(quantity):
                raise InvalidRecipeError(
                    "ingredient quantity for %r in recipe %r must be "
                    "a positive integer" % (ingredient, item)
                )
            validated_ingredients[ingredient] = int(quantity)
        validated[item] = (validated_ingredients, int(output))
    return validated


def _validate_substitutes(substitutes):
    if substitutes is None:
        substitutes = []
    if isinstance(substitutes, (str, bytes, bytearray, Mapping)):
        raise InvalidSubstituteGroup(
            "substitutes must be a sequence of groups"
        )
    if not isinstance(substitutes, Iterable):
        raise InvalidSubstituteGroup(
            "substitutes must be a sequence of groups"
        )

    groups = []
    owner = {}
    for entry in substitutes:
        if isinstance(entry, (str, bytes, bytearray, Mapping)):
            raise InvalidSubstituteGroup(
                "substitute group must contain at least two items"
            )
        if not isinstance(entry, Iterable):
            raise InvalidSubstituteGroup(
                "substitute group must be an iterable of items"
            )
        members = list(entry)
        if isinstance(entry, (set, frozenset)):
            # Sets have no meaningful order: canonicalise deterministically.
            members.sort(key=repr)
        if len(members) < 2:
            raise InvalidSubstituteGroup(
                "substitute group must contain at least two items"
            )
        seen = set()
        for member in members:
            if not _is_item(member):
                raise InvalidSubstituteGroup(
                    "invalid substitute member: %r" % (member,)
                )
            if member in seen:
                raise DuplicateSubstituteMember(
                    "duplicate substitute member: %r" % (member,)
                )
            seen.add(member)
        for member in members:
            if member in owner:
                raise AmbiguousSubstituteGroup(
                    "item %r belongs to more than one substitute group"
                    % (member,)
                )
        for member in members:
            owner[member] = len(groups)
        groups.append(tuple(members))
    return tuple(groups)


# ---------------------------------------------------------------------------
# graph helpers


def _scc_components(nodes, adj):
    """Kosaraju SCCs of ``nodes`` using dependency edges ``adj``.

    ``adj[x]`` lists the items ``x`` depends on.  Returns
    ``(components, dependency_first_order, component_of)``.
    """
    ordered_nodes = sorted(nodes, key=repr)

    # First pass: iterative post-order DFS over dependency edges.
    visited = set()
    postorder = []
    for start in ordered_nodes:
        if start in visited:
            continue
        visited.add(start)
        stack = [(start, iter(adj[start]))]
        while stack:
            node, iterator = stack[-1]
            for nxt in iterator:
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append((nxt, iter(adj[nxt])))
                    break
            else:
                postorder.append(node)
                stack.pop()

    # Reverse graph.
    reverse = {node: [] for node in nodes}
    for node in nodes:
        for dep in adj[node]:
            reverse[dep].append(node)

    # Second pass in reverse post-order.
    component_of = {}
    components = []
    for start in reversed(postorder):
        if start in component_of:
            continue
        cid = len(components)
        component_of[start] = cid
        component = []
        stack = [start]
        while stack:
            node = stack.pop()
            component.append(node)
            for nxt in reverse[node]:
                if nxt not in component_of:
                    component_of[nxt] = cid
                    stack.append(nxt)
        components.append(component)

    # Condensation DAG: edge component -> its dependency components.
    ncomp = len(components)
    dependencies = [set() for _ in range(ncomp)]
    for node in nodes:
        cid = component_of[node]
        for dep in adj[node]:
            dep_cid = component_of[dep]
            if dep_cid != cid:
                dependencies[cid].add(dep_cid)

    dependents = [[] for _ in range(ncomp)]
    remaining = [0] * ncomp
    for cid in range(ncomp):
        remaining[cid] = len(dependencies[cid])
        for dep_cid in dependencies[cid]:
            dependents[dep_cid].append(cid)

    def _key(cid):
        return min(repr(node) for node in components[cid])

    heap = [(_key(cid), cid) for cid in range(ncomp) if remaining[cid] == 0]
    heapq.heapify(heap)
    dependency_first = []
    while heap:
        _, cid = heapq.heappop(heap)
        dependency_first.append(cid)
        for consumer in dependents[cid]:
            remaining[consumer] -= 1
            if remaining[consumer] == 0:
                heapq.heappush(heap, (_key(consumer), consumer))

    return components, dependency_first, component_of


def _solve_linear(matrix, rhs, scale=None):
    """Solve ``matrix @ x = rhs`` with sparse Gauss-Jordan elimination.

    ``matrix`` is a sequence of rows, each a mapping ``{column: value}``.
    Rows are kept as dictionaries and a column -> rows index is maintained,
    so only rows that actually hold the pivot column are touched;
    elimination is therefore near-linear on the sparse, banded structures
    recipes form.

    Rank-deficient systems are handled by fixing free variables to zero.
    Raises :class:`CyclicRecipeError` when the system is inconsistent or the
    arithmetic is not finite.
    """
    row_count = len(rhs)
    if row_count == 0:
        return []
    original = []
    rows = []
    column_rows = {}
    for row in range(row_count):
        coefficients = {}
        for column, value in matrix[row].items():
            value = float(value)
            if value != 0.0:
                coefficients[column] = value
                column_rows.setdefault(column, set()).add(row)
        value = float(rhs[row])
        if not math.isfinite(value) or not all(
            math.isfinite(entry) for entry in coefficients.values()
        ):
            raise CyclicRecipeError("non-finite value in cyclic recipe system")
        original.append(dict(coefficients))
        rows.append([coefficients, value])

    column_count = 0
    for coefficients, _ in rows:
        if coefficients:
            column_count = max(column_count, max(coefficients) + 1)

    if scale is None:
        scale = max([1.0] + [abs(float(value)) for value in rhs])
        for coefficients in original:
            if coefficients:
                scale = max(scale, max(abs(v) for v in coefficients.values()))

    used = [False] * row_count
    pivot_row_for_column = {}

    for column in range(column_count):
        candidates = [
            row for row in column_rows.get(column, ())
            if not used[row]
            and abs(rows[row][0].get(column, 0.0)) > TOL
        ]
        if not candidates:
            continue
        pivot_row = min(
            candidates, key=lambda row: (len(rows[row][0]), row)
        )
        coefficients, value = rows[pivot_row]
        pivot = coefficients[column]
        normalized = {
            col: entry / pivot for col, entry in coefficients.items()
        }
        value = value / pivot
        # A pivot row is finished: drop it from the reverse index so later
        # columns never touch it again and it stays in reduced form.
        for col in coefficients:
            holders = column_rows.get(col)
            if holders is not None:
                holders.discard(pivot_row)
                if not holders:
                    column_rows.pop(col, None)
        rows[pivot_row] = [normalized, value]
        used[pivot_row] = True
        pivot_row_for_column[column] = pivot_row

        affected = [
            row for row in column_rows.get(column, ())
            if not used[row]
        ]
        for row in affected:
            target, target_value = rows[row]
            factor = target.get(column, 0.0)
            if factor == 0.0:
                target.pop(column, None)
                column_rows[column].discard(row)
                continue
            for col, entry in normalized.items():
                if col == column:
                    # Eliminated exactly: the row loses the pivot column.
                    continue
                new_value = target.get(col, 0.0) - factor * entry
                if new_value == 0.0:
                    target.pop(col, None)
                    holders = column_rows.get(col)
                    if holders is not None:
                        holders.discard(row)
                else:
                    target[col] = new_value
                    column_rows.setdefault(col, set()).add(row)
            target.pop(column, None)
            rows[row] = [target, target_value - factor * value]
        column_rows.pop(column, None)

    free_columns = [
        column for column in range(column_count)
        if column not in pivot_row_for_column
    ]
    free_set = set(free_columns)
    # Rows without a pivot hold only free columns (or nothing); with free
    # variables fixed to zero the system is consistent iff their right-hand
    # side is zero.
    for row in range(row_count):
        if used[row]:
            continue
        coefficients, value = rows[row]
        for column, entry in coefficients.items():
            if column in free_set and abs(entry) > TOL:
                raise CyclicRecipeError(
                    "cyclic recipes could not be eliminated stably"
                )
        if abs(value) > TOL * scale:
            raise CyclicRecipeError(
                "cyclic recipes form an inconsistent linear system"
            )

    # Back-substitute: pivot rows still contain later pivot columns, so walk
    # the pivots from last to first (free variables are zero).
    solution = [0.0] * column_count
    for column, row in sorted(
        pivot_row_for_column.items(), reverse=True
    ):
        coefficients, value = rows[row]
        solution[column] = value - math.fsum(
            entry * solution[col]
            for col, entry in coefficients.items()
            if col != column
        )

    if not all(math.isfinite(value) for value in solution):
        raise CyclicRecipeError(
            "cyclic recipes produced a non-finite solution"
        )

    # Verify the residual (guard against pathological near-singular input).
    tolerance = 1e-7 * max(1.0, scale)
    for row in range(row_count):
        residual = math.fsum(
            value * solution[column]
            for column, value in original[row].items()
        ) - float(rhs[row])
        if abs(residual) > tolerance:
            raise CyclicRecipeError(
                "cyclic recipes form an inconsistent linear system"
            )
    return solution


class RecipeBook:
    """A recipe graph with batch-aware net production and substitutes."""

    def __init__(self, recipes, substitutes=None):
        self._recipes = _validate_recipes(recipes)
        self._groups = _validate_substitutes(substitutes)

        self._group_of = {}
        for group in self._groups:
            for member in group:
                self._group_of[member] = group

        self._known = set(self._recipes)
        for ingredients, _ in self._recipes.values():
            self._known.update(ingredients)
        self._known.update(self._group_of)

        # Resolve substitutes and pre-compute effective dependency edges.
        self._effective = {}
        self._adjacency = {}
        for item, (ingredients, _) in self._recipes.items():
            effective = []
            dependencies = []
            seen = set()
            for ingredient, quantity in ingredients.items():
                supplier = self._resolve(ingredient)
                effective.append((supplier, int(quantity)))
                if supplier in self._recipes and supplier not in seen:
                    seen.add(supplier)
                    dependencies.append(supplier)
            self._effective[item] = tuple(effective)
            self._adjacency[item] = tuple(dependencies)

    # -- public API ---------------------------------------------------------

    def net(self, item, n):
        """Raw materials needed to net-obtain ``n`` units of ``item``."""
        self._require_item(item)
        self._require_quantity(n)
        if item not in self._known:
            raise UnknownItemError("unknown item: %r" % (item,))

        # The requested item is crafted through its own recipe when it has
        # one; substitutes only redirect *consumed* ingredients.
        target = item
        target_quantity = int(n)
        if target not in self._recipes:
            return {target: target_quantity}

        demand = {target: target_quantity}
        raw = {}

        # Restrict the graph to items reachable from the target.
        reachable = {target}
        stack = [target]
        while stack:
            node = stack.pop()
            for dependency in self._adjacency[node]:
                if dependency not in reachable:
                    reachable.add(dependency)
                    stack.append(dependency)

        adjacency = {node: self._adjacency[node] for node in reachable}
        components, dependency_first, _ = _scc_components(
            reachable, adjacency
        )

        # Walk consumers before their dependencies so demand is complete
        # before an item is crafted (batches are rounded exactly once).
        for cid in reversed(dependency_first):
            component = components[cid]
            is_self_loop = (
                len(component) == 1
                and component[0] in adjacency[component[0]]
            )
            if len(component) == 1 and not is_self_loop:
                self._expand_acyclic(
                    component[0], demand, raw
                )
            else:
                self._expand_cyclic(
                    component, demand, raw
                )

        return {key: int(raw[key]) for key in sorted(raw, key=repr)}

    def substitute(self, item, quantity):
        """Allocation of ``quantity`` of ``item`` over its substitute group.

        The returned mapping sums to exactly ``quantity`` (conservation).
        """
        self._require_item(item)
        self._require_quantity(quantity)
        if item not in self._known:
            raise UnknownItemError("unknown item: %r" % (item,))
        return {self._resolve(item): int(quantity)}

    def solve(self):
        """Crafting order (dependencies first) of every recipe item."""
        if not self._recipes:
            return []
        components, dependency_first, _ = _scc_components(
            set(self._recipes), self._adjacency
        )
        order = []
        for cid in dependency_first:
            order.extend(sorted(components[cid], key=repr))
        return order

    # -- internals ----------------------------------------------------------

    def _resolve(self, item):
        """Pick the interchangeable supplier for ``item``.

        A recipe-less member of the item's substitute group is preferred when
        the item itself has a recipe; otherwise the item supplies itself.
        """
        group = self._group_of.get(item)
        if group is not None and item in self._recipes:
            for member in group:
                if member not in self._recipes:
                    return member
        return item

    def _expand_acyclic(self, item, demand, raw):
        needed = demand.pop(item, 0)
        if needed <= 0:
            return
        output = self._recipes[item][1]
        batches = (needed + output - 1) // output
        for supplier, quantity in self._effective[item]:
            total = quantity * batches
            if supplier in self._recipes:
                demand[supplier] = demand.get(supplier, 0) + total
            else:
                raw[supplier] = raw.get(supplier, 0) + total

    def _expand_cyclic(self, component, demand, raw):
        members = sorted(component, key=repr)
        index = {member: position for position, member in enumerate(members)}
        size = len(members)

        # ``matrix[node][consumer]`` is the net production of ``node`` by one
        # craft of ``consumer``: own output on the diagonal, minus everything
        # that consumer eats.  Building it from the consumer side keeps it
        # sparse instead of scanning every member's ingredients per node.
        matrix = [dict() for _ in range(size)]
        for position, item in enumerate(members):
            matrix[position][position] = float(self._recipes[item][1])
        for column, consumer in enumerate(members):
            for supplier, quantity in self._effective[consumer]:
                row = index.get(supplier)
                if row is not None:
                    matrix[row][column] = (
                        matrix[row].get(column, 0.0) - float(quantity)
                    )

        outside_demand = [demand.pop(item, 0) for item in members]
        solution = _solve_linear(matrix, [float(v) for v in outside_demand])
        if any(not math.isfinite(value) for value in solution):
            raise CyclicRecipeError(
                "cyclic recipes produced a non-finite solution"
            )
        if any(value < -TOL for value in solution):
            raise CyclicRecipeError(
                "cyclic recipes require negative crafting batches"
            )

        # Whole batches: the linear solution is the exact craft count.  Round
        # up once per member, then let the surplus of a cycle's own products
        # cover the other members of that cycle.  Any remaining surplus is a
        # by-product; the raw materials for it were already counted.
        batches = [
            max(0, int(math.ceil(value - TOL))) for value in solution
        ]

        for position, consumer in enumerate(members):
            count = batches[position]
            if count == 0:
                continue
            for supplier, quantity in self._effective[consumer]:
                if supplier in index:
                    # Internal consumption is covered by the linear system.
                    continue
                total = quantity * count
                if supplier in self._recipes:
                    demand[supplier] = demand.get(supplier, 0) + total
                else:
                    raw[supplier] = raw.get(supplier, 0) + total

    @staticmethod
    def _require_item(item):
        if not _is_item(item):
            raise InvalidItemError("invalid item: %r" % (item,))

    @staticmethod
    def _require_quantity(quantity):
        if not _is_positive_int(quantity):
            raise InvalidQuantityError(
                "quantity must be a positive integer: %r" % (quantity,)
            )
