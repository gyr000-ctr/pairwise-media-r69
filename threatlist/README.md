# threatlist

## 题面（可直接粘贴）

仇恨列表（排序 + 溢出 + 追踪）。约束：列表按仇恨降序且同值按加入序稳定；溢出钳制到上限且不丢条目（总量守恒 ≤1e-12）；指数衰减与解析式 ≤1e-9；移除后重排稳定（同输入同输出）；10 万次更新不超过 400 ms；非法上限可区分报错。 工作目录为仓库内的 threatlist/。 验收：cd threatlist && python -m pytest tests -q。 实现只允许使用 Python 标准库。

## 运行方式

```bash
cd threatlist && python -m pytest tests -q
```

初始 15 failed（实现前）。仅使用 Python 标准库。

## 字段

- 所属领域：游戏、图形与多媒体
- 子方向：游戏开发
- 任务类型：Bugfix
- 语言/框架：Python 3, pytest
- 环境可复现等级：无外部依赖
