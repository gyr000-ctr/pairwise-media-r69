"""recipebook 核心 API（初始未实现，仅标准库）。"""


class RecipeBook:
    def __init__(self, recipes, substitutes):
        """构造"""
        raise NotImplementedError

    def net(self, item, n):
        """净需求"""
        raise NotImplementedError

    def solve(self):
        """线性求解"""
        raise NotImplementedError
