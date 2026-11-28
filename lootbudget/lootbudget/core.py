"""lootbudget 核心 API（初始未实现，仅标准库）。"""


class LootBudget:
    def __init__(self, table, budget):
        """构造"""
        raise NotImplementedError

    def fill(self):
        """最优组合"""
        raise NotImplementedError

    def value(self, items):
        """总价值"""
        raise NotImplementedError
