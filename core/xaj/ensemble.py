"""集合预报：降雨缩放/时移情景下的洪水过程与预警等级评定。"""
from typing import Dict, List
import numpy as np

from .parameters import Params
from .engine import simulate


def shift_series(P: np.ndarray, k: int) -> np.ndarray:
    """整段雨型时移 k 个时段（负值前移），空出时段补 0。"""
    P = np.asarray(P, float)
    out = np.zeros_like(P)
    n = P.size
    if k == 0:
        return P.copy()
    if k > 0:
        out[k:] = P[:n - k]
    else:
        out[:n + k] = P[-k:]
    return out


def build_scenario_forcing(P: np.ndarray, EM: np.ndarray, scale: float, shift: int):
    return shift_series(P * scale, shift), EM


def flood_level(Qpeak: float, thresholds: dict) -> str:
    """按警戒/保证流量判定预警等级。"""
    q_warn = thresholds['警戒水位']['Q']
    q_guar = thresholds['保证水位']['Q']
    if Qpeak >= q_guar:
        return '超保证'
    if Qpeak >= q_warn:
        return '超警戒'
    return '正常'


def water_level(Q: float, thresholds: dict, Z0: float = 27.0) -> float:
    """由流量线性内插水位（仅用于量级展示，两点锚定：500/28.0、900/29.5）。"""
    q1, z1 = thresholds['警戒水位']['Q'], thresholds['警戒水位']['Z']
    q2, z2 = thresholds['保证水位']['Q'], thresholds['保证水位']['Z']
    if Q <= q1:
        return q1 + 0.0 if Q <= 0 else z1 - (q1 - Q) * (z2 - z1) / (q2 - q1)
    return z1 + (Q - q1) * (z2 - z1) / (q2 - q1)


def run_scenarios(p: Params, events: Dict[int, object], scenarios: List[dict],
                  thresholds: dict) -> List[dict]:
    """逐个情景模拟，返回洪峰、峰现时间、径流深与预警等级。"""
    rows = []
    for sc in scenarios:
        ev = events[sc['base']]
        P, EM = build_scenario_forcing(ev.P, ev.EM, sc['scale'], sc['shift'])
        sim = simulate(P, EM, ev.initial, p)
        qpk = float(sim.Q.max())
        rows.append({
            'sid': sc['sid'], 'scale': sc['scale'], 'shift': sc['shift'],
            'P_total': float(P.sum()),
            'peak': qpk,
            'peak_step': int(sim.Q.argmax()),
            'depth': float(sim.Q.sum() * 6 * 3600 / (2000e6) * 1000),
            'level': flood_level(qpk, thresholds),
            'Z': water_level(qpk, thresholds),
            'Q': sim.Q,
        })
    return rows
