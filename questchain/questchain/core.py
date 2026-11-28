"""questchain 核心 API：前置拓扑、环检测、互斥组与最短可完成长度（仅标准库）。

边 ``(u, v)`` 表示 ``u`` 是 ``v`` 的前置任务（必须先完成 ``u`` 才能接受 ``v``）。
互斥对 ``(x, y)`` 表示两个任务不能同时处于激活状态；互斥关系按连通分量成组，
组内任意两个成员同时激活即报 :class:`ExclusiveConflictError`。
"""

import math
from collections import deque

__all__ = [
    "QuestChain",
    "QuestChainError",
    "IllegalEdgeError",
    "CycleError",
    "UnknownQuestError",
    "ExclusiveConflictError",
]

_WHITE = 0
_GRAY = 1
_BLACK = 2


class QuestChainError(ValueError):
    """本模块所有错误的公共基类（仍为 ``ValueError``，可按 ``ValueError`` 捕获）。"""


class IllegalEdgeError(QuestChainError):
    """边或互斥对结构非法（元素个数不对、节点不可哈希、浮点值非有限等）。"""


class CycleError(QuestChainError):
    """依赖图中存在环；``nodes`` 给出参与环的全部节点（按插入序）。"""

    def __init__(self, nodes):
        self.nodes = list(nodes)
        super().__init__(f"检测到环，参与节点: {self.nodes!r}")


class UnknownQuestError(QuestChainError):
    """引用了图中不存在的任务。"""


class ExclusiveConflictError(QuestChainError):
    """同一互斥组内有多个任务被同时激活；``pair`` 为首个冲突对。"""

    def __init__(self, pair, group):
        self.pair = tuple(pair)
        self.group = list(group)
        super().__init__(
            f"互斥冲突: {self.pair[0]!r} 与 {self.pair[1]!r} 属于同一互斥组，不能同时激活"
        )


class QuestChain:
    """前置任务链求解器。

    参数:
        edges: ``(u, v)`` 序列，``u`` 为 ``v`` 的前置；重复边自动去重。
        exclusive: ``(x, y)`` 序列，互斥任务对（可传递成组）。
    """

    def __init__(self, edges, exclusive):
        # 节点按首次出现顺序编号，保证所有输出确定。
        self._order = []            # 节点插入序
        self._index = {}            # 节点 -> 位下标
        self._succ_set = {}         # 节点 -> 后继集合（去重）
        self._succ_list = {}        # 节点 -> 后继列表（插入序，确定性遍历）
        self._pred_set = {}         # 节点 -> 直接前置集合
        self._pred_list = {}        # 节点 -> 直接前置列表
        self._bits = []             # 下标 -> 1 << 下标

        try:
            edge_iter = iter(edges)
        except TypeError as exc:
            raise IllegalEdgeError("edges 必须是 (u, v) 二元组的可迭代序列") from exc
        for edge in edge_iter:
            self._add_edge(edge)

        self._mutex_adj = {}        # 互斥图（独立于任务图，不引入任务节点）
        try:
            pair_iter = iter(exclusive)
        except TypeError as exc:
            raise IllegalEdgeError("exclusive 必须是 (x, y) 二元组的可迭代序列") from exc
        for pair in pair_iter:
            self._add_exclusive(pair)
        self._mutex_groups = self._build_mutex_groups()

        self._topo = None           # 缓存的拓扑序
        self._masks = None          # 缓存的祖先位掩码 DP

    # ------------------------------------------------------------------ 构造

    def _register(self, node):
        """登记一个任务节点，返回其位下标。"""
        try:
            idx = self._index.get(node)
        except TypeError as exc:  # 不可哈希的节点
            raise IllegalEdgeError(f"非法节点 {node!r}：任务名必须可哈希") from exc
        if idx is not None:
            return idx  # 已知节点此前已完成全部合法性校验
        if isinstance(node, float) and not math.isfinite(node):
            raise IllegalEdgeError(f"非法节点 {node!r}：浮点任务名必须是有限值")
        idx = len(self._order)
        try:
            self._index[node] = idx
        except TypeError as exc:  # 不可哈希的节点
            raise IllegalEdgeError(f"非法节点 {node!r}：任务名必须可哈希") from exc
        self._order.append(node)
        self._bits.append(1 << idx)
        self._succ_set[node] = set()
        self._succ_list[node] = []
        self._pred_set[node] = set()
        self._pred_list[node] = []
        return idx

    def _add_edge(self, edge):
        if isinstance(edge, (str, bytes)):
            raise IllegalEdgeError(
                f"非法边 {edge!r}：每条边必须是恰好包含 2 个元素的 (u, v)"
            )
        try:
            u, v = edge
        except (TypeError, ValueError) as exc:
            raise IllegalEdgeError(
                f"非法边 {edge!r}：每条边必须是恰好包含 2 个元素的 (u, v)"
            ) from exc
        self._register(u)
        self._register(v)
        if v not in self._succ_set[u]:
            self._succ_set[u].add(v)
            self._succ_list[u].append(v)
            self._pred_set[v].add(u)
            self._pred_list[v].append(u)

    def _add_exclusive(self, pair):
        if isinstance(pair, (str, bytes)):
            raise IllegalEdgeError(
                f"非法互斥对 {pair!r}：每对必须是恰好包含 2 个元素的 (x, y)"
            )
        try:
            x, y = pair
        except (TypeError, ValueError) as exc:
            raise IllegalEdgeError(
                f"非法互斥对 {pair!r}：每对必须是恰好包含 2 个元素的 (x, y)"
            ) from exc
        try:
            hash(x)
            hash(y)
        except TypeError as exc:
            raise IllegalEdgeError(f"非法互斥节点：任务名必须可哈希") from exc
        self._mutex_adj.setdefault(x, []).append(y)
        self._mutex_adj.setdefault(y, []).append(x)

    def _build_mutex_groups(self):
        """把互斥对按连通分量聚成互斥组，保持插入序确定。"""
        groups = []
        seen = set()
        for start in self._mutex_adj:
            if start in seen:
                continue
            group = []
            stack = [start]
            seen.add(start)
            while stack:
                node = stack.pop()
                group.append(node)
                for other in self._mutex_adj[node]:
                    if other not in seen:
                        seen.add(other)
                        stack.append(other)
            groups.append(group)
        return groups

    # ------------------------------------------------------------- 拓扑与环

    def _check_known(self, quest):
        if quest not in self._index:
            raise UnknownQuestError(f"未知任务 {quest!r}：不在任务链图中")

    def _ensure_topo(self):
        """返回确定性拓扑序；图中有环时抛出含参与节点的 :class:`CycleError`。"""
        if self._topo is not None:
            return self._topo

        indegree = {node: len(self._pred_set[node]) for node in self._order}
        ready = deque(node for node in self._order if indegree[node] == 0)
        topo = []
        while ready:
            node = ready.popleft()
            topo.append(node)
            for nxt in self._succ_list[node]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    ready.append(nxt)

        if len(topo) != len(self._order):
            raise CycleError(self._find_cycle_nodes())
        self._topo = topo
        return topo

    def _find_cycle_nodes(self):
        """迭代 DFS 三色标记，收集所有参与环的节点（避免递归深度限制）。"""
        color = {node: _WHITE for node in self._order}
        on_cycle = set()
        for start in self._order:
            if color[start] != _WHITE:
                continue
            path = []
            stack = [(start, 0)]
            color[start] = _GRAY
            path.append(start)
            while stack:
                node, edge_pos = stack[-1]
                neighbors = self._succ_list[node]
                if edge_pos < len(neighbors):
                    nxt = neighbors[edge_pos]
                    stack[-1] = (node, edge_pos + 1)
                    if color[nxt] == _WHITE:
                        color[nxt] = _GRAY
                        path.append(nxt)
                        stack.append((nxt, 0))
                    elif color[nxt] == _GRAY:
                        # 回边 node -> nxt：path 中 nxt 及其之后的节点构成环。
                        cut = path.index(nxt)
                        on_cycle.update(path[cut:])
                else:
                    color[node] = _BLACK
                    path.pop()
                    stack.pop()
        return [node for node in self._order if node in on_cycle]

    def _ensure_masks(self):
        """拓扑序上的动态规划：``mask[v]`` 为 v 的全部传递前置的位掩码。"""
        if self._masks is not None:
            return self._masks
        topo = self._ensure_topo()
        masks = {}
        for node in topo:
            mask = 0
            for pred in self._pred_list[node]:
                mask |= masks[pred] | self._bits[self._index[pred]]
            masks[node] = mask
        self._masks = masks
        return masks

    # ----------------------------------------------------------------- API

    def order(self):
        """全部任务的确定性拓扑序（返回副本）。"""
        return list(self._ensure_topo())

    def chain(self, target):
        """完成 ``target`` 所需的最短任务链。

        返回 ``target`` 及其全部传递前置的列表，按拓扑序排列；
        长度即最短可完成任务数（每个前置只需完成一次）。
        """
        self._check_known(target)
        topo = self._ensure_topo()
        masks = self._ensure_masks()
        needed = masks[target] | self._bits[self._index[target]]
        return [node for node in topo if needed & self._bits[self._index[node]]]

    def min_length(self, target):
        """``target`` 的最短可完成长度。

        动态规划值（祖先位掩码计数 + 1）与 :meth:`chain` 的实际链长对照，
        差值超过 ``1e-12`` 即视为内部不一致并报错。
        """
        self._check_known(target)
        masks = self._ensure_masks()
        dp_length = float(masks[target].bit_count() + 1)
        chain_length = float(len(self.chain(target)))
        if abs(dp_length - chain_length) > 1e-12:
            raise QuestChainError(
                f"最短长度 DP 结果 {dp_length} 与链长 {chain_length} 不一致"
            )
        return int(dp_length)

    # 语义别名：最短可完成长度。
    shortest_length = min_length

    def check_exclusive(self, active):
        """校验激活任务列表；同一互斥组内激活多个任务时报冲突对。"""
        try:
            active_set = set(active)
        except TypeError as exc:
            raise IllegalEdgeError("active 中的任务名必须可哈希") from exc
        for group in self._mutex_groups:
            conflicts = [node for node in group if node in active_set]
            if len(conflicts) >= 2:
                raise ExclusiveConflictError((conflicts[0], conflicts[1]), group)

    def can_accept(self, done, quest):
        """判断在已完成任务集合 ``done`` 下能否接受 ``quest``。

        - ``quest`` 的全部传递前置都必须已完成；
        - ``quest`` 自身已完成时不可重入，返回 ``False``；
        - 未知任务抛 :class:`UnknownQuestError`。
        """
        self._check_known(quest)
        try:
            done_set = set(done)
        except TypeError as exc:
            raise IllegalEdgeError("done 中的任务名必须可哈希") from exc
        if quest in done_set:
            return False
        masks = self._ensure_masks()
        remaining = masks[quest]
        while remaining:
            lowest = remaining & -remaining
            idx = lowest.bit_length() - 1
            if self._order[idx] not in done_set:
                return False
            remaining -= lowest
        return True
