"""模型参数定义：名称、物理含义、单位、参考取值范围与初值。

参数顺序在整个工程中固定，率定时按该顺序在上下界内搜索。
"""
from dataclasses import dataclass, asdict, fields
from typing import Dict, List, Tuple
import numpy as np

# 参数名（顺序固定）
PARAM_NAMES: List[str] = [
    'K', 'WUM', 'WLM', 'WDM', 'C', 'B', 'IM', 'SM',
    'EX', 'KI', 'KG', 'CS', 'CI', 'CG', 'KE', 'X',
]

# 物理含义与单位（用于报告表格自动生成）
PARAM_META: Dict[str, Tuple[str, str]] = {
    'K':   ('蒸发皿折算系数', '-'),
    'WUM': ('上层张力水蓄水容量', 'mm'),
    'WLM': ('下层张力水蓄水容量', 'mm'),
    'WDM': ('深层张力水蓄水容量', 'mm'),
    'C':   ('深层蒸散发系数', '-'),
    'B':   ('蓄水容量曲线指数', '-'),
    'IM':  ('不透水面积比例', '-'),
    'SM':  ('自由水蓄水容量', 'mm'),
    'EX':  ('自由水分布曲线指数', '-'),
    'KI':  ('壤中流出流系数', '-'),
    'KG':  ('地下径流出流系数', '-'),
    'CS':  ('地表径流消退系数', '-'),
    'CI':  ('壤中流消退系数', '-'),
    'CG':  ('地下径流消退系数', '-'),
    'KE':  ('马斯京根河段传播时间', 'h'),
    'X':   ('马斯京根楔蓄权重', '-'),
}

# 参考取值范围（来自数据包 params_initial.csv）
BOUNDS: Dict[str, Tuple[float, float]] = {
    'K': (0.7, 1.1), 'WUM': (10, 25), 'WLM': (50, 90), 'WDM': (10, 40),
    'C': (0.1, 0.2), 'B': (0.1, 0.5), 'IM': (0.0, 0.05), 'SM': (15, 40),
    'EX': (0.5, 2.0), 'KI': (0.1, 0.4), 'KG': (0.05, 0.25), 'CS': (0.4, 0.8),
    'CI': (0.5, 0.9), 'CG': (0.9, 0.99), 'KE': (6, 18), 'X': (0.0, 0.4),
}

# 数据包给定初值
INITIAL: Dict[str, float] = {
    'K': 0.75, 'WUM': 15.0, 'WLM': 70.0, 'WDM': 25.0, 'C': 0.2, 'B': 0.5,
    'IM': 0.02, 'SM': 35.0, 'EX': 1.5, 'KI': 0.35, 'KG': 0.1, 'CS': 0.55,
    'CI': 0.5, 'CG': 0.95, 'KE': 6.0, 'X': 0.3,
}

# 固定参数：张力水容量由流域土壤属性决定，属不可识别参数，不参与率定
# （率定期内改变它们的取值对目标函数影响很小，却会显著恶化检验场的外推效果）
FIXED: Dict[str, float] = {'WUM': 15.0, 'WLM': 70.0, 'WDM': 25.0}

LOWER = np.array([BOUNDS[n][0] for n in PARAM_NAMES], dtype=float)
UPPER = np.array([BOUNDS[n][1] for n in PARAM_NAMES], dtype=float)
X0 = np.array([INITIAL[n] for n in PARAM_NAMES], dtype=float)
for _n, _v in FIXED.items():
    _j = PARAM_NAMES.index(_n)
    LOWER[_j] = UPPER[_j] = _v


@dataclass
class Params:
    """模型参数集合（字段与 PARAM_NAMES 一一对应）。"""
    K: float = 0.75
    WUM: float = 15.0
    WLM: float = 70.0
    WDM: float = 25.0
    C: float = 0.2
    B: float = 0.5
    IM: float = 0.02
    SM: float = 35.0
    EX: float = 1.5
    KI: float = 0.35
    KG: float = 0.1
    CS: float = 0.55
    CI: float = 0.5
    CG: float = 0.95
    KE: float = 6.0
    X: float = 0.3

    def to_vector(self) -> np.ndarray:
        return np.array([getattr(self, n) for n in PARAM_NAMES], dtype=float)

    @classmethod
    def from_vector(cls, x) -> 'Params':
        x = np.asarray(x, dtype=float)
        return cls(**{n: float(v) for n, v in zip(PARAM_NAMES, x)})

    def as_dict(self) -> Dict[str, float]:
        return asdict(self)

    def clipped(self) -> 'Params':
        """将参数裁剪到参考范围内，保证物理解释合理。"""
        x = np.clip(self.to_vector(), LOWER, UPPER)
        return Params.from_vector(x)


def n_params() -> int:
    return len(fields(Params))
