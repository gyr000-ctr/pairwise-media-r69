"""dialogbranch: 对话分支与状态断言（仅使用 Python 标准库）。

节点表格式::

    {
        "start": [("a", True), ("b", lambda state: state["hp"] > 10)],
        "a": [("end", True)],
        "end": [],
    }

* 键是节点名（字符串），值是出边序列；每条出边是 ``(目标节点, 谓词)``。
* 谓词可以是 ``bool``，也可以是 ``callable(state) -> bool``。
  非 ``bool`` 的返回值或非 ``bool``/``callable`` 的谓词都会抛出
  :class:`InvalidPredicate`（``ValueError`` 的子类），错误信息带节点与边序号。
* 权重：一个节点当前可用的分支（谓词为真的出边）等概率，权重之和为 1；
  谓词为假的边权重为 0。终端节点没有出边，权重为空列表。
* ``run`` 沿"第一条谓词为真的出边"前进；若走到已访问过的节点（死循环）
  抛出 :class:`CycleError` 并在异常中报出该环。
* 所有遍历均为显式栈迭代实现，不使用递归，10k 规模节点安全。
* 输出顺序只依赖输入顺序，保证同一状态的多次求值完全一致（确定性）。
"""

from collections.abc import Mapping, Sequence

__all__ = [
    "DialogBranch",
    "DialogBranchError",
    "InvalidGraph",
    "InvalidPredicate",
    "CycleError",
]


class DialogBranchError(ValueError):
    """dialogbranch 所有错误的基类（仍是 ValueError）。"""


class InvalidGraph(DialogBranchError):
    """节点表 / 起点非法。"""


class InvalidPredicate(DialogBranchError):
    """谓词非法（类型错误或返回值不是 bool）。"""


class CycleError(DialogBranchError):
    """执行路径上出现死循环；``cycle`` 属性给出环上的节点序列。"""

    def __init__(self, message, cycle=None):
        super().__init__(message)
        self.cycle = list(cycle) if cycle is not None else []


def _is_edge_sequence(value):
    """出边容器必须是序列，且不能是字符串这类"看似序列"的对象。"""
    return isinstance(value, Sequence) and not isinstance(
        value, (str, bytes, bytearray)
    )


def _check_predicate(pred, where):
    if not isinstance(pred, bool) and not callable(pred):
        raise InvalidPredicate(
            "%s: 谓词必须是 bool 或 callable(state) -> bool，得到 %s"
            % (where, type(pred).__name__)
        )


class DialogBranch:
    """对话分支图。构造时完成全部静态校验，之后的执行是纯只读的。"""

    def __init__(self, nodes, start):
        if not isinstance(nodes, Mapping):
            raise InvalidGraph("nodes 必须是映射（dict）")
        if not nodes:
            raise InvalidGraph("nodes 不能为空")

        edges = {}
        order = []
        for name, outs in nodes.items():
            if not isinstance(name, str):
                raise InvalidGraph(
                    "节点名必须是字符串，得到 %s" % type(name).__name__
                )
            if not _is_edge_sequence(outs):
                raise InvalidGraph(
                    "节点 %r 的出边必须是列表/元组，得到 %s"
                    % (name, type(outs).__name__)
                )
            normalized = []
            for index, item in enumerate(outs):
                where = "节点 %r 第 %d 条边" % (name, index)
                if not _is_edge_sequence(item) or len(item) != 2:
                    raise InvalidGraph(
                        "%s 必须是 (目标节点, 谓词) 二元组" % where
                    )
                target, pred = item
                if not isinstance(target, str):
                    raise InvalidGraph(
                        "%s 的目标节点必须是字符串，得到 %s"
                        % (where, type(target).__name__)
                    )
                _check_predicate(pred, where)
                normalized.append((target, pred))
            edges[name] = tuple(normalized)
            order.append(name)

        if not isinstance(start, str):
            raise InvalidGraph(
                "start 必须是字符串，得到 %s" % type(start).__name__
            )
        if start not in edges:
            raise InvalidGraph("start 节点 %r 不在节点表中" % (start,))

        for name in order:
            for target, _pred in edges[name]:
                if target not in edges:
                    raise InvalidGraph(
                        "节点 %r 的边指向未定义的节点 %r" % (name, target)
                    )

        self._edges = edges
        self._order = order
        self._start = start

    # ------------------------------------------------------------------ 只读视图

    @property
    def start(self):
        return self._start

    @property
    def nodes(self):
        """返回节点表的浅拷贝，避免调用方修改内部状态。"""
        return {name: list(outs) for name, outs in self._edges.items()}

    # ------------------------------------------------------------------ 内部求值

    def _require_node(self, node):
        try:
            return self._edges[node]
        except KeyError:
            raise InvalidGraph("未知节点 %r" % (node,)) from None

    def _evaluate(self, node, state):
        """按出边顺序对节点的每条谓词求值，返回 bool 列表。

        所有分支都会求值（而非短路），这样任何非法谓词都能被稳定地报出，
        也使结果与调用顺序无关。
        """
        outs = self._require_node(node)
        results = []
        for index, (target, pred) in enumerate(outs):
            where = "节点 %r 第 %d 条边(-> %r)" % (node, index, target)
            if isinstance(pred, bool):
                results.append(pred)
                continue
            try:
                value = pred(state)
            except DialogBranchError:
                raise
            except Exception as exc:  # noqa: BLE001 - 统一转成可区分的领域错误
                raise InvalidPredicate(
                    "%s: 谓词求值抛出 %s: %s"
                    % (where, type(exc).__name__, exc)
                ) from exc
            if not isinstance(value, bool):
                raise InvalidPredicate(
                    "%s: 谓词必须返回 bool，得到 %s"
                    % (where, type(value).__name__)
                )
            results.append(value)
        return results

    # ------------------------------------------------------------------ 公开 API

    def run(self, state=None):
        """从 start 执行，返回途经的节点名列表（含起点）。

        每个节点选择第一条谓词为真的出边；没有出边或没有可用分支时正常结束。
        若前进到已访问节点则说明死循环，抛出 :class:`CycleError`。
        """
        if state is None:
            state = {}
        path = [self._start]
        positions = {self._start: 0}
        node = self._start
        while True:
            outs = self._edges[node]
            if not outs:
                break
            results = self._evaluate(node, state)
            nxt = None
            for (target, _pred), ok in zip(outs, results):
                if ok:
                    nxt = target
                    break
            if nxt is None:
                # 所有条件都不满足：对话在此节点结束。
                break
            if nxt in positions:
                cycle = path[positions[nxt]:] + [nxt]
                raise CycleError(
                    "检测到死循环: %s" % " -> ".join(cycle), cycle=cycle
                )
            positions[nxt] = len(path)
            path.append(nxt)
            node = nxt
        return path

    def trace(self, state=None):
        """返回逐步求值详情，用于断言确定性与谓词结果。

        每一步是 ``{"node", "branches", "chosen", "weight"}``：
        ``branches`` 为 ``[(目标节点, 谓词结果), ...]``；
        ``chosen`` 为被选中的目标节点（无可用分支时为 ``None``）；
        ``weight`` 为该分支在本步中的权重。
        """
        if state is None:
            state = {}
        steps = []
        path = [self._start]
        positions = {self._start: 0}
        node = self._start
        while True:
            outs = self._edges[node]
            results = self._evaluate(node, state)
            active = sum(results)
            weight = 0.0 if active == 0 else 1.0 / active
            nxt = None
            for (target, _pred), ok in zip(outs, results):
                if ok:
                    nxt = target
                    break
            branches = [
                (target, ok) for (target, _pred), ok in zip(outs, results)
            ]
            steps.append(
                {
                    "node": node,
                    "branches": branches,
                    "chosen": nxt,
                    "weight": weight if nxt is not None else 0.0,
                }
            )
            if nxt is None:
                break
            if nxt in positions:
                cycle = path[positions[nxt]:] + [nxt]
                raise CycleError(
                    "检测到死循环: %s" % " -> ".join(cycle), cycle=cycle
                )
            positions[nxt] = len(path)
            path.append(nxt)
            node = nxt
        return steps

    def weights(self, node, state=None):
        """返回节点 ``node`` 各出边的权重（与出边顺序一一对应）。

        谓词为真的分支等概率，权重之和为 1（浮点误差远小于 1e-12）；
        谓词为假的分支权重为 0。终端节点返回 ``[]``。若当前状态没有任何
        可用分支，返回全 0 列表。
        """
        if state is None:
            state = {}
        outs = self._require_node(node)
        if not outs:
            return []
        results = self._evaluate(node, state)
        active = sum(results)
        if active == 0:
            return [0.0] * len(outs)
        weight = 1.0 / active
        return [weight if ok else 0.0 for ok in results]

    def path_probability(self, state=None):
        """执行路径上各步分支权重的乘积（同一状态恒为确定值）。"""
        probability = 1.0
        for step in self.trace(state):
            probability *= step["weight"]
        return probability

    def unreachable(self):
        """返回从 start 出发不可达的所有节点名（按字典序，确定性输出）。"""
        reached = {self._start}
        stack = [self._start]
        while stack:
            node = stack.pop()
            for target, _pred in self._edges[node]:
                if target not in reached:
                    reached.add(target)
                    stack.append(target)
        return sorted(name for name in self._order if name not in reached)

    def cycles(self):
        """返回图中的所有简单环（每个环为不重复的节点名列表）。

        采用显式栈的深度优先搜索（避免递归深度限制），对所有字段名做
        旋转规范化后去重并按字典序输出，因此结果与遍历起点无关、可重复。
        自环返回 ``[node]``；``s -> t -> s`` 返回 ``['s', 't']``。
        """
        WHITE, GRAY, BLACK = 0, 1, 2
        color = {name: WHITE for name in self._order}
        found = []
        seen = set()

        for root in self._order:
            if color[root] != WHITE:
                continue
            color[root] = GRAY
            path = [root]
            positions = {root: 0}
            stack = [(root, iter(self._edges[root]))]
            while stack:
                node, iterator = stack[-1]
                descended = False
                for target, _pred in iterator:
                    state = color[target]
                    if state == WHITE:
                        color[target] = GRAY
                        positions[target] = len(path)
                        path.append(target)
                        stack.append((target, iter(self._edges[target])))
                        descended = True
                        break
                    if state == GRAY:
                        cycle = path[positions[target]:]
                        key = self._canonical_cycle(cycle)
                        if key not in seen:
                            seen.add(key)
                            found.append(list(key))
                if not descended:
                    stack.pop()
                    color[node] = BLACK
                    path.pop()
                    del positions[node]

        found.sort()
        return found

    @staticmethod
    def _canonical_cycle(cycle):
        """把环旋转到以最小节点名开头，作为去重键。"""
        smallest = cycle.index(min(cycle))
        rotated = cycle[smallest:] + cycle[:smallest]
        return tuple(rotated)
