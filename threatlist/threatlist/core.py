"""threatlist 核心 API（初始未实现，仅标准库）。"""


class ThreatList:
    def __init__(self, cap, half_life):
        """构造"""
        raise NotImplementedError

    def add(self, name, amount):
        """加仇恨"""
        raise NotImplementedError

    def tick(self, dt):
        """衰减"""
        raise NotImplementedError

    def top(self, n):
        """前 n 名"""
        raise NotImplementedError
