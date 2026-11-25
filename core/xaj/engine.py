"""模型内核：三水源新安江模型 + 马斯京根河道演算。

计算顺序（每个 6h 时段）
------------------------
1. 三层蒸散发，得 EU/EL/ED，并扣减 WU/WL/WD；
2. 蓄满产流，由 PE = P - E 计算时段产流量 R，并回填土壤张力水；
3. 自由水蓄水库划分水源，得地表 RS、壤中 RI、地下 RG；
4. 三个线性水库分别消退，得 QS/QI/QG；
5. 总入流经马斯京根演算至出口断面。

所有状态量单位：土壤含水量与产流量为 mm，流量为 m3/s。
"""
from dataclasses import dataclass, field
from typing import Tuple
import numpy as np

from .parameters import Params
from .data import U_CONV, DT_H


@dataclass
class SimResult:
    """一次模拟的完整输出，便于水量平衡校核与过程分析。"""
    Q: np.ndarray                 # 出口断面流量 (m3/s)
    QS: np.ndarray                # 地表径流 (m3/s)
    QI: np.ndarray                # 壤中流 (m3/s)
    QG: np.ndarray                # 地下径流 (m3/s)
    Qin: np.ndarray               # 入流（三水源之和，演算前）
    P: np.ndarray
    E: np.ndarray                 # 实际蒸散发 (mm)
    R: np.ndarray                 # 时段产流量 (mm)
    RS: np.ndarray
    RI: np.ndarray
    RG: np.ndarray
    W: np.ndarray                 # 张力水蓄量 (mm)
    S: np.ndarray                 # 自由水蓄量 (mm)
    FR: np.ndarray                # 产流面积比例
    state0: tuple = field(default=())
    state1: tuple = field(default=())


def three_layer_evap(WU: float, WL: float, WD: float, EM: float,
                     K: float, C: float, WLM: float) -> Tuple[float, float, float]:
    """三层蒸散发模型（只计算蒸发通量，不改变状态）。

    返回 (EU, EL, ED)，单位 mm。
    上层优先蒸发；上层不足时由下层按 C 系数补充，下层枯竭再由深层供给。
    """
    E = K * EM
    if WU >= E:
        EU, EL, ED = E, 0.0, 0.0
    else:
        EU = WU
        rem = E - EU
        if WL >= C * WLM:
            EL = min(rem * WL / (WLM + C * WLM), WL)
            ED = 0.0
        elif WL >= C * rem:
            EL = C * rem
            ED = 0.0
        else:
            EL = WL
            ED = min(C * rem - EL, WD)
    ED = max(ED, 0.0)
    return EU, EL, ED


def tension_water_runoff(P: float, E: float, WU: float, WL: float, WD: float,
                         p: Params) -> Tuple[float, float, float, float]:
    """蓄满产流（含不透水面积）。

    返回 (R, WU, WL, WD)。R 为该时段产流深 (mm)。
    注意：实际蒸发 E 已由三层蒸散发模块扣减，此处只把 P - R 回填土壤，
    保证 P = E + R + ΔW 严格闭合。
    """
    PE = P - E
    if PE <= 0:
        # 降雨不足以补充蒸发，全部回补上层土壤；超过上层容量部分产流
        WU += P
        R = 0.0
        if WU > p.WUM:
            R = WU - p.WUM
            WU = p.WUM
        return R, WU, WL, WD

    WM = p.WUM + p.WLM + p.WDM
    WMM = (1.0 + p.B) * WM / (1.0 - p.IM)
    W = WU + WL + WD
    PEp = PE * (1.0 - p.IM)
    A = WMM * (1.0 - (1.0 - min(W / WM, 1.0)) ** (1.0 / (1.0 + p.B)))
    if PEp + A < WMM:
        Rp = PEp - WM + W + WM * (1.0 - (PEp + A) / WMM) ** (1.0 + p.B)
    else:
        Rp = PEp - (WM - W)
    R = Rp + PE * p.IM
    # 剩余雨量回填张力水：先上层、再下层、后深层
    d = P - R
    add = min(max(p.WUM - WU, 0.0), d)
    WU += add; d -= add
    add = min(max(p.WLM - WL, 0.0), d)
    WL += add; d -= add
    add = min(max(p.WDM - WD, 0.0), d)
    WD += add; d -= add
    R += max(d, 0.0)   # 三层容量全部蓄满后，多余水量并入产流
    return R, WU, WL, WD


def free_water_separation(S: float, R: float, FR_prev: float, p: Params) -> Tuple[float, float, float, float, float]:
    """自由水蓄水库划分三水源。

    返回 (RS, RI, RG, S, FR)。R 为产流深，RS/RI/RG 为三水源深 (mm)。
    产流面积比例 FR 自上一步继承：雨停后壤中流与地下径流仍按该面积消退，
    这样 S 所蓄水分不会因 FR 归零而“滞留”，水量平衡得以闭合。
    """
    if R > 0.0:
        SMM = (1.0 + p.EX) * p.SM
        S += R
        if S <= p.SM:
            AU = SMM * (1.0 - (1.0 - S / p.SM) ** (1.0 / (1.0 + p.EX)))
        else:
            AU = SMM
        if R + AU < SMM:
            RS = R + S - p.SM + p.SM * (1.0 - (R + AU) / SMM) ** (1.0 + p.EX)
        else:
            RS = R + S - p.SM
        RS = min(max(RS, 0.0), R)
        FR = RS / R
        S -= RS
    else:
        RS, FR = 0.0, FR_prev

    RI = p.KI * S * FR
    RG = p.KG * S * FR
    if FR > 0:
        S -= (RI + RG) / FR
    S = max(S, 0.0)
    return RS, RI, RG, S, FR


def linear_reservoir(q_prev: float, inflow_mm: float, coef: float, U: float = U_CONV) -> float:
    """线性水库消退：Q(t) = C*Q(t-1) + (1-C)*U*In(t)。"""
    return coef * q_prev + (1.0 - coef) * inflow_mm * U


def muskingum_coefficients(KE: float, X: float, dt: float = DT_H) -> Tuple[float, float, float]:
    """马斯京根演算系数 C0/C1/C2，满足 C0+C1+C2=1。"""
    den = KE - KE * X + 0.5 * dt
    C0 = (0.5 * dt - KE * X) / den
    C1 = (0.5 * dt + KE * X) / den
    C2 = (KE - KE * X - 0.5 * dt) / den
    return C0, C1, C2


def simulate(P, EM, initial, p: Params, U: float = U_CONV) -> SimResult:
    """驱动整个模型，返回过程线及各项状态。"""
    P = np.asarray(P, dtype=float)
    EM = np.asarray(EM, dtype=float)
    n = P.size
    WU, WL, WD, S, QS, QI, QG = [float(v) for v in initial]
    # 初始状态超过当前参数容量时按容量截断，避免第 1 时段出现虚假的容量溢出
    WU = min(WU, p.WUM); WL = min(WL, p.WLM); WD = min(WD, p.WDM)
    state0 = (WU, WL, WD, S, QS, QI, QG)

    C0, C1, C2 = muskingum_coefficients(p.KE, p.X)

    Q = np.empty(n); QS_s = np.empty(n); QI_s = np.empty(n); QG_s = np.empty(n)
    Qin = np.empty(n); Es = np.empty(n); Rs = np.empty(n)
    RSs = np.empty(n); RIs = np.empty(n); RGs = np.empty(n)
    Ws = np.empty(n); Ss = np.empty(n); FRs = np.empty(n)
    prev_qin = 0.0
    prev_qout = 0.0
    FR = 0.0

    for i in range(n):
        EU, EL, ED = three_layer_evap(WU, WL, WD, EM[i], p.K, p.C, p.WLM)
        E = EU + EL + ED
        WU = max(WU - EU, 0.0)
        WL = max(WL - EL, 0.0)
        WD = max(WD - ED, 0.0)

        PE = P[i] - E
        R, WU, WL, WD = tension_water_runoff(P[i], E, WU, WL, WD, p)

        RS, RI, RG, S, FR = free_water_separation(S, R, FR, p)

        QS = linear_reservoir(QS, RS, p.CS, U)
        QI = linear_reservoir(QI, RI, p.CI, U)
        QG = linear_reservoir(QG, RG, p.CG, U)

        qin = QS + QI + QG
        qout = qin if i == 0 else C0 * qin + C1 * prev_qin + C2 * prev_qout

        Q[i] = qout; QS_s[i] = QS; QI_s[i] = QI; QG_s[i] = QG
        Qin[i] = qin; Es[i] = E; Rs[i] = R
        RSs[i] = RS; RIs[i] = RI; RGs[i] = RG
        Ws[i] = WU + WL + WD; Ss[i] = S; FRs[i] = FR
        prev_qin, prev_qout = qin, qout

    return SimResult(Q=Q, QS=QS_s, QI=QI_s, QG=QG_s, Qin=Qin, P=P, E=Es,
                     R=Rs, RS=RSs, RI=RIs, RG=RGs, W=Ws, S=Ss, FR=FRs,
                     state0=state0, state1=(WU, WL, WD, S, QS, QI, QG))
