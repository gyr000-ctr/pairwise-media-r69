# dialogbranch

## 题面（可直接粘贴）

对话分支与状态断言。约束：分支条件按谓词求值且与布尔代数化简后一致（≤1e-12）；必须检测不可达节点与死循环（报出环）；同一状态多次求值路径一致（确定性）；分支权重归一且和为 1（≤1e-12）；1 万节点不超过 600 ms；非法谓词可区分报错。 工作目录为仓库内的 dialogbranch/。 验收：cd dialogbranch && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd dialogbranch && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：游戏开发
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
