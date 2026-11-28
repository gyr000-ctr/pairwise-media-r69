# lootbudget

## 题面（可直接粘贴）

掉落预算（总价值约束下的最优组合）。约束：掉落总价值不超过预算（≤1e-12）；在种类 ≤6 时必须与背包 DP 最优解对照（价值差 ≤0）；稀有度权重按乘子作用且单调；空预算返回空；1 万次抽样不超过 500 ms；非法预算可区分报错。 工作目录为仓库内的 lootbudget/。 验收：cd lootbudget && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd lootbudget && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：游戏开发
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
