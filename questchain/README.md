# questchain

## 题面（可直接粘贴）

任务链求解（前置与互斥）。约束：任务链必须满足全部前置且检测环（报出参与节点）；互斥组内最多同时激活一个（违反即报错并给出冲突对）；链的最短可完成长度与动态规划对照 ≤1e-12；已完成后置任务不能重入；1 万节点不超过 600 ms；非法边可区分报错。 工作目录为仓库内的 questchain/。 验收：cd questchain && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd questchain && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：游戏开发
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
