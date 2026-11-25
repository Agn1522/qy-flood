"""精度评价指标与水量平衡校核。"""
from typing import Dict
import numpy as np


def nash_sutcliffe(Qobs, Qsim) -> float:
    """确定性系数 DC（Nash-Sutcliffe 效率）。"""
    Qobs = np.asarray(Qobs, float); Qsim = np.asarray(Qsim, float)
    den = np.sum((Qobs - Qobs.mean()) ** 2)
    if den <= 0:
        return float('nan')
    return float(1.0 - np.sum((Qobs - Qsim) ** 2) / den)


def rmse(Qobs, Qsim) -> float:
    Qobs = np.asarray(Qobs, float); Qsim = np.asarray(Qsim, float)
    return float(np.sqrt(np.mean((Qobs - Qsim) ** 2)))


def relative_error(sim: float, obs: float) -> float:
    return float((sim - obs) / obs) if obs != 0 else float('nan')


def runoff_depth(Q, dt_h: float = 6.0, area_km2: float = 2000.0) -> float:
    """由流量过程换算径流深 (mm)。"""
    Q = np.asarray(Q, float)
    return float(Q.sum() * dt_h * 3600.0 / (area_km2 * 1e6) * 1000.0)


def evaluate(Qobs, Qsim, P=None, E=None) -> Dict[str, float]:
    """计算全部精度指标。"""
    Qobs = np.asarray(Qobs, float); Qsim = np.asarray(Qsim, float)
    po = float(Qobs.max()); ps = float(Qsim.max())
    io = int(Qobs.argmax()); is_ = int(Qsim.argmax())
    out = {
        'DC': nash_sutcliffe(Qobs, Qsim),
        'RMSE': rmse(Qobs, Qsim),
        'peak_obs': po,
        'peak_sim': ps,
        'peak_err_pct': relative_error(ps, po) * 100.0,
        'peak_lead_steps': is_ - io,
        'depth_obs': runoff_depth(Qobs),
        'depth_sim': runoff_depth(Qsim),
        'depth_err_pct': relative_error(runoff_depth(Qsim), runoff_depth(Qobs)) * 100.0,
    }
    if P is not None and E is not None:
        out['P_total'] = float(np.sum(P))
        out['E_total'] = float(np.sum(E))
    return out


def water_balance(sim, Q: np.ndarray, p=None, dt_h: float = 6.0,
                  area_km2: float = 2000.0, U: float = 92.6) -> Dict[str, float]:
    """水量平衡校核（以 mm 水深计）。

    产流层：P - E - R - ΔW ≈ 0，用于检验蒸散发与蓄满产流模块。
    汇流层：R - Qdepth - ΔV_free - ΔV_channel ≈ 0，用于检验水源划分与汇流模块。
    """
    P = float(np.sum(sim.P))
    E = float(np.sum(sim.E))
    R = float(np.sum(sim.R))
    Qd = runoff_depth(Q, dt_h, area_km2)
    W0 = sim.state0[0] + sim.state0[1] + sim.state0[2]
    W1 = sim.state1[0] + sim.state1[1] + sim.state1[2]
    dW = W1 - W0
    # 自由水蓄量按“蓄量 = 面积平均蓄深 × 产流面积”折算
    vf0 = sim.S[0] * sim.FR[0] if sim.S.size else 0.0
    vf1 = sim.S[-1] * sim.FR[-1] if sim.S.size else 0.0
    dVf = vf1 - vf0
    # 线性水库槽蓄量：V = Q / ((1-C)·U)
    def ch_store(q, c):
        return q / ((1.0 - c) * U) if c < 1 else 0.0
    if p is not None:
        vc0 = (ch_store(sim.QS[0], p.CS) + ch_store(sim.QI[0], p.CI) + ch_store(sim.QG[0], p.CG))
        vc1 = (ch_store(sim.QS[-1], p.CS) + ch_store(sim.QI[-1], p.CI) + ch_store(sim.QG[-1], p.CG))
        dVc = vc1 - vc0
    else:
        vc0 = vc1 = dVc = 0.0
    res_gen = P - E - R - dW
    # 汇流层守恒：三水源合计产流深 = 出口径流深 + 河道槽蓄变化
    sum_source = float(np.sum(sim.RS + sim.RI + sim.RG))
    res_route = sum_source - Qd - dVc
    return {
        'P_total': P, 'E_total': E, 'R_total': R,
        'Q_depth': Qd, 'dW': dW, 'dV_free': dVf, 'dV_channel': dVc,
        'sum_source': sum_source, 'res_gen': res_gen, 'res_route': res_route,
        'runoff_coef': R / P if P > 0 else float('nan'),
        'vol_err_pct': res_route / sum_source * 100.0 if sum_source > 0 else float('nan'),
    }
