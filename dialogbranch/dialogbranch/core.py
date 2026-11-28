"""dialogbranch 核心 API（初始未实现，仅标准库）。"""


class DialogBranch:
    def __init__(self, nodes, start):
        """构造"""
        raise NotImplementedError

    def run(self, state):
        """执行"""
        raise NotImplementedError

    def unreachable(self):
        """不可达节点"""
        raise NotImplementedError

    def cycles(self):
        """环"""
        raise NotImplementedError
