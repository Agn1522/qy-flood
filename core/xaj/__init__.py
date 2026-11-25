"""青河流域三水源新安江洪水预报模型。

模块划分
--------
data         数据读取与场次组织
parameters   参数定义、参考范围与向量化转换
engine       模型内核（蒸散发/蓄满产流/水源划分/线性水库/马斯京根）
metrics      精度指标与水量平衡校核
calibration  目标函数与 SCE/DE 参数率定
sensitivity  敏感性分析与异参同效抽样
ensemble     集合预报情景与预警等级评定
"""

from .parameters import PARAM_NAMES, BOUNDS, INITIAL, Params
from .engine import simulate, SimResult
from .metrics import nash_sutcliffe, evaluate

__all__ = [
    'PARAM_NAMES', 'BOUNDS', 'INITIAL', 'Params',
    'simulate', 'SimResult', 'nash_sutcliffe', 'evaluate',
]
