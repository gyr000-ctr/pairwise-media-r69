"""threatlist 核心 API（仅使用 Python 标准库）。

仇恨列表特性
------------
* 按仇恨值降序排列，仇恨相同时按加入顺序稳定排序；
* 总仇恨超过上限时按比例整体缩放（钳制到上限），任何条目都不会被丢弃；
* 仇恨按半衰期指数衰减，任意时刻的值等于解析解；
* 任意次更新（add / tick / remove）之后，排序结果只由输入决定。

实现要点
--------
所有条目的衰减因子相同，因此可以把时间相关的衰减提取成一个全局因子
``g``：条目内部保存 ``s``，真实仇恨为 ``s * g``。于是

* ``tick(dt)`` 只需 ``g *= 0.5 ** (dt / half_life)``，复杂度 O(1)；
* 溢出钳制只需缩小 ``g``，复杂度 O(1)，条目值无需逐个修改；
* 排序按 ``s`` 进行即可（``g > 0`` 时与按 ``s * g`` 排序等价）。

``s`` 的累加使用 Kahan 补偿求和，保证钳制时的总量精度。极端情况下
（``g`` 极小或仇恨极大）改用对数空间整体重标定，避免浮点溢出 /
下溢造成条目丢失。
"""

import math

__all__ = [
    "ThreatList",
    "ThreatError",
    "InvalidCapError",
    "InvalidHalfLifeError",
    "InvalidAmountError",
    "InvalidDtError",
    "InvalidNameError",
    "InvalidCountError",
    "UnknownThreatError",
]

# delta = amount / g 仍能用 float 表示的最大自然对数。
_LOG_MAX = math.log(1.7976931348623157e308)
# g 低于该值就把全局因子合并回条目，避免后续除法溢出。
_MIN_G = 1e-200
# 可靠地判断 exp() 不会下溢的下界。
_LOG_MIN = -745.0


# ---------------------------------------------------------------------------
# 异常：全部是 ValueError 的子类，可被 ``except ValueError`` 统一捕获；
# 类型错误额外继承 TypeError，便于与其它 ValueError 区分。
# ---------------------------------------------------------------------------
class ThreatError(ValueError):
    """threatlist 参数错误基类。"""


class InvalidCapError(ThreatError, TypeError):
    """仇恨上限非法（必须是有限正数）。"""


class InvalidHalfLifeError(ThreatError, TypeError):
    """半衰期非法（必须是有限正数）。"""


class InvalidAmountError(ThreatError, TypeError):
    """仇恨增量非法（必须是有限的非负数）。"""


class InvalidDtError(ThreatError, TypeError):
    """衰减时间非法（必须是有限的非负数）。"""


class InvalidNameError(ThreatError, TypeError):
    """条目名称非法（必须是可哈希且非 None 的对象）。"""


class InvalidCountError(ThreatError, TypeError):
    """前 n 名中的 n 非法（必须是非负整数）。"""


class UnknownThreatError(ThreatError, KeyError):
    """查询或移除不存在的条目。"""

    def __str__(self):  # KeyError 默认会给消息加引号，这里保持可读。
        return str(self.args[0]) if self.args else "unknown threat target"


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _as_finite_number(value, exc, label):
    """把 value 转成有限的 float；非法时抛 exc。"""
    if isinstance(value, bool) or isinstance(value, (str, bytes)):
        raise exc("%s must be a real number, got %r" % (label, value))
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise exc("%s must be a real number, got %r" % (label, value)) from None
    if not math.isfinite(number):
        raise exc("%s must be finite, got %r" % (label, value))
    return number


def _check_name(name):
    if name is None:
        raise InvalidNameError("target name must not be None")
    try:
        hash(name)
    except TypeError:
        raise InvalidNameError("target name must be hashable, got %r" % (name,)) from None
    return name


def _logsumexp(logs):
    """log(sum(exp(x) for x in logs))，数值稳定。"""
    top = max(logs)
    if top == -math.inf:
        return top
    return top + math.log(math.fsum(math.exp(x - top) for x in logs))


def _safe_fsum(values):
    """math.fsum，溢出时退化为 inf（后续会走重标定分支）。"""
    try:
        return math.fsum(values)
    except OverflowError:
        return math.inf


# ---------------------------------------------------------------------------
# 仇恨列表
# ---------------------------------------------------------------------------
class ThreatList:
    """带总量上限与指数衰减的仇恨列表。"""

    __slots__ = (
        "_cap",
        "_half_life",
        "_values",
        "_order",
        "_next_order",
        "_g",
        "_sum",
        "_comp",
    )

    def __init__(self, cap, half_life):
        cap = _as_finite_number(cap, InvalidCapError, "cap")
        if cap <= 0.0:
            raise InvalidCapError("cap must be > 0, got %r" % (cap,))
        half_life = _as_finite_number(half_life, InvalidHalfLifeError, "half_life")
        if half_life <= 0.0:
            raise InvalidHalfLifeError("half_life must be > 0, got %r" % (half_life,))

        self._cap = cap
        self._half_life = half_life
        self._values = {}       # name -> 内部值 s
        self._order = {}        # name -> 加入序号
        self._next_order = 0
        self._g = 1.0           # 全局因子：真实仇恨 = s * g
        self._sum = 0.0         # sum(s) 的 Kahan 主项
        self._comp = 0.0        # Kahan 补偿项

    # -- 只读属性 ---------------------------------------------------------
    @property
    def cap(self):
        return self._cap

    @property
    def half_life(self):
        return self._half_life

    # -- Kahan 补偿求和 ---------------------------------------------------
    def _kadd(self, value):
        adjusted = value - self._comp
        total = self._sum + adjusted
        self._comp = (total - self._sum) - adjusted
        self._sum = total

    # -- 全局因子重标定 ---------------------------------------------------
    def _fold(self):
        """把全局因子 g 合并进所有条目，令 g = 1。"""
        factor = self._g
        values = self._values
        if factor != 1.0:
            for name in values:
                values[name] *= factor
        self._g = 1.0
        self._sum = _safe_fsum(values.values())
        self._comp = 0.0

    def _rescale(self):
        """按对数空间把所有条目整体缩放到总量恰好为 cap，并令 g = 1。

        只在前向钳制遇到浮点溢出 / 下溢时使用，复杂度 O(m)。
        """
        cap = self._cap
        values = self._values
        logs = [math.log(v) for v in values.values() if v > 0.0]
        if not logs:
            for name in values:
                values[name] = 0.0
            self._g = 1.0
            self._sum = 0.0
            self._comp = 0.0
            return
        shift = math.log(cap) - _logsumexp(logs)
        for name, value in list(values.items()):
            if value > 0.0:
                values[name] = math.exp(math.log(value) + shift)
            else:
                values[name] = 0.0
        self._g = 1.0
        self._sum = _safe_fsum(values.values())
        self._comp = 0.0

    def _clamp(self):
        """把总仇恨钳制到上限（保证 ``total() <= cap`` 严格成立）。"""
        total = self._sum * self._g
        if math.isfinite(total) and total <= self._cap:
            return
        if math.isfinite(self._sum) and self._sum > 0.0:
            # 直接由 cap / sum 求新因子，比 cap / total * g 少一次舍入。
            new_g = self._cap / self._sum
            if math.isfinite(new_g) and new_g >= _MIN_G:
                if self._sum * new_g > self._cap:
                    new_g = math.nextafter(new_g, 0.0)
                self._g = new_g
                return
        # 总量溢出或缩放因子会下溢：走对数空间重标定。
        self._rescale()

    def _tighten(self):
        """消除重算总量时的 1 ULP 级舍入，严格保证 total() <= cap。"""
        if not (self._g > 0.0) or not math.isfinite(self._sum) or self._sum <= 0.0:
            return
        if self._sum * self._g > self._cap:
            self._g = math.nextafter(self._cap / self._sum, 0.0)

    def _add_via_logs(self, name, amount):
        """在对数空间完成一次 add（必要时整体钳制到 cap）。

        仅在 ``amount / g`` 无法表示为有限 float 时使用。
        """
        cap = self._cap
        values = self._values
        logs = [math.log(v) for v in values.values() if v > 0.0]
        log_new = math.log(amount) - math.log(self._g)
        if logs:
            log_total = _logsumexp(logs + [log_new])
        else:
            log_total = log_new
        log_cap = math.log(cap)
        # 只在确实超过上限时整体缩放；否则保持原值，g 归一为 1。
        shift = log_cap - log_total if log_total > log_cap else 0.0

        for target, value in list(values.items()):
            if value > 0.0:
                values[target] = math.exp(math.log(value) + shift)
            else:
                values[target] = 0.0

        exponent = log_new + shift
        # exp() 下溢时得到 0.0，不会抛异常。
        values[name] += math.exp(exponent) if exponent < _LOG_MAX else math.inf

        self._g = 1.0
        self._sum = _safe_fsum(values.values())
        self._comp = 0.0

    # -- 公共 API ---------------------------------------------------------
    def add(self, name, amount):
        """给 ``name`` 增加 ``amount`` 点仇恨（amount >= 0）。

        返回加入并钳制之后该条目的当前仇恨值（与 ``threat(name)`` 一致），
        便于调用方立即使用而不必二次查询。
        """
        _check_name(name)
        amount = _as_finite_number(amount, InvalidAmountError, "amount")
        if amount < 0.0:
            raise InvalidAmountError("amount must be >= 0, got %r" % (amount,))

        values = self._values
        if name not in values:
            values[name] = 0.0
            self._order[name] = self._next_order
            self._next_order += 1

        if amount == 0.0:
            return float(values[name] * self._g)

        if not (self._g > 0.0):
            # g 已下溢为 0：所有现存的真实仇恨都是 0。
            for target in values:
                values[target] = 0.0
            self._sum = 0.0
            self._comp = 0.0
            self._g = 1.0

        # 先判断 amount / g 是否可表示，避免溢出为 inf 后污染累加。
        log_delta = math.log(amount) - math.log(self._g)
        if log_delta > _LOG_MAX:
            self._add_via_logs(name, amount)
            self._tighten()
            return float(values[name] * self._g)

        delta = amount / self._g
        if not math.isfinite(delta) or not math.isfinite(self._sum + delta):
            self._add_via_logs(name, amount)
            self._tighten()
            return float(values[name] * self._g)

        values[name] += delta
        self._kadd(delta)
        self._clamp()
        self._tighten()
        return float(values[name] * self._g)

    def tick(self, dt):
        """让时间前进 ``dt`` 秒，所有仇恨按半衰期指数衰减。"""
        dt = _as_finite_number(dt, InvalidDtError, "dt")
        if dt < 0.0:
            raise InvalidDtError("dt must be >= 0, got %r" % (dt,))
        if dt == 0.0:
            return self

        factor = math.pow(0.5, dt / self._half_life)
        self._g *= factor
        if self._g < _MIN_G:
            if self._sum > 0.0:
                self._fold()
            else:
                self._g = 1.0
        return self

    def threat(self, name):
        """返回 ``name`` 当前的仇恨值；不存在时抛 UnknownThreatError。"""
        _check_name(name)
        try:
            value = self._values[name]
        except KeyError:
            raise UnknownThreatError(name) from None
        return float(value * self._g)

    def top(self, n):
        """返回仇恨最高的前 ``n`` 个名字（降序、稳定、仅名字）。"""
        if isinstance(n, bool) or not isinstance(n, int):
            raise InvalidCountError("n must be a non-negative int, got %r" % (n,))
        if n < 0:
            raise InvalidCountError("n must be non-negative, got %r" % (n,))
        if n == 0 or not self._values:
            return []
        if self._g > 0.0:
            # g > 0 时按 s 排序与按 s * g 排序等价。
            ordered = sorted(
                self._values.items(),
                key=lambda item: (-item[1], self._order[item[0]]),
            )
        else:  # 防御分支：所有真实仇恨均为 0，按加入序。
            ordered = sorted(
                self._values.items(), key=lambda item: self._order[item[0]]
            )
        return [name for name, _ in ordered[:n]]

    def remove(self, name):
        """移除条目并保持剩余条目的相对顺序稳定。"""
        _check_name(name)
        try:
            del self._values[name]
            del self._order[name]
        except KeyError:
            raise UnknownThreatError(name) from None
        if self._values:
            self._sum = _safe_fsum(self._values.values())
        else:
            self._sum = 0.0
        self._comp = 0.0
        self._tighten()
        return None

    def total(self):
        """当前所有仇恨的总和（不会超过 cap）。"""
        return float(self._sum * self._g)

    def names(self):
        """按加入顺序返回当前条目名。"""
        return sorted(self._values, key=self._order.__getitem__)

    def __len__(self):
        return len(self._values)

    def __contains__(self, name):
        try:
            return name in self._values
        except TypeError:
            return False

    def __repr__(self):
        return "ThreatList(cap=%r, half_life=%r, size=%d)" % (
            self._cap,
            self._half_life,
            len(self._values),
        )
