# recipebook

## 题面（可直接粘贴）

配方书（净产出与替代材料）。约束：按依赖求净产出，循环配方用线性方程组求解且与高斯消元 ≤1e-9；替代材料组内消耗总量守恒（≤1e-12）；按批次向上取整后中间产物不重复计算；1 万节点不超过 700 ms；非法替代组可区分报错。 工作目录为仓库内的 recipebook/。 验收：cd recipebook && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd recipebook && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：游戏开发
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
