"""questchain 核心 API（初始未实现，仅标准库）。"""


class QuestChain:
    def __init__(self, edges, exclusive):
        """构造"""
        raise NotImplementedError

    def chain(self, target):
        """任务链"""
        raise NotImplementedError

    def order(self):
        """拓扑序"""
        raise NotImplementedError

    def can_accept(self, done, quest):
        """能否接受"""
        raise NotImplementedError
