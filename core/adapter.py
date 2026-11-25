"""二期预报适配层：把一期新安江内核封装成面向服务的接口。

职责
----
1. 参数转换与校验：dict ↔ ``Params``，越界参数在入口处拒绝；
2. 状态初始化：直接使用数据包 events_index 给出的初始状态，不做二次率定；
3. 结果标准化：统一输出时间、过程线、精度指标与预警等级，供 API/数据库使用；
4. 实时校正（O1）：逐时段驱动内核，在滚动同化窗口内累计实测/模拟流量比值，
   于起报时刻按比例更新三水源出流状态，使后续预报承接实测信息；
5. 集合预报（O3）：多情景并行模拟，统计分位数区间与超警概率。

本模块只依赖 ``core.xaj`` 的公开积木函数，不修改一期内核代码。
"""
from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np

from .xaj.data import AREA_KM2, DT_H, U_CONV
from .xaj.engine import (SimResult, free_water_separation, linear_reservoir,
                         muskingum_coefficients, simulate,
                         tension_water_runoff, three_layer_evap)
from .xaj.ensemble import shift_series
from .xaj.metrics import evaluate
from .xaj.parameters import (BOUNDS, PARAM_NAMES, Params, UPPER, LOWER)

LEVEL_NORMAL = '正常'
LEVEL_WARN = '超警戒'
LEVEL_GUAR = '超保证'
LEVEL_ORDER = {LEVEL_NORMAL: 0, LEVEL_WARN: 1, LEVEL_GUAR: 2}


# --------------------------------------------------------------------------- #
# 参数与输入
# --------------------------------------------------------------------------- #
def params_from_dict(d: Dict[str, Any]) -> Params:
    """把参数字典转为 ``Params``，并检查是否完整、是否落在参考范围内。"""
    missing = [n for n in PARAM_NAMES if n not in d]
    if missing:
        raise ValueError(f'缺少参数: {missing}')
    unknown = [n for n in d if n not in PARAM_NAMES]
    if unknown:
        raise ValueError(f'未知参数: {unknown}')
    out = {n: float(d[n]) for n in PARAM_NAMES}
    bad = []
    for i, n in enumerate(PARAM_NAMES):
        lo, hi = LOWER[i], UPPER[i]
        if not (lo - 1e-9 <= out[n] <= hi + 1e-9):
            bad.append(f'{n}={out[n]:g} 不在 [{lo:g}, {hi:g}]')
    if bad:
        raise ValueError('参数超出参考范围: ' + '; '.join(bad))
    return Params(**out)


def params_to_dict(p: Params) -> Dict[str, float]:
    return {n: float(getattr(p, n)) for n in PARAM_NAMES}


def initial_state_from_index(row: Dict[str, Any]) -> List[float]:
    """按 events_index 一行的列名组装内核初始状态（WU, WL, WD, S, QS, QI, QG）。"""
    return [
        float(row['初始WU(mm)']), float(row['初始WL(mm)']), float(row['初始WD(mm)']),
        float(row['初始S(mm)']), float(row['初始QS(m³/s)']),
        float(row['初始QI(m³/s)']), float(row['初始QG(m³/s)']),
    ]


def series_hash(series: Iterable[float]) -> str:
    """输入序列指纹：用于 M5 回放时证明“输入未被篡改”。"""
    payload = '|'.join(f'{float(v):.6f}' for v in series)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


# --------------------------------------------------------------------------- #
# 单场模拟（含可选的实时校正）
# --------------------------------------------------------------------------- #
@dataclass
class ForecastOutput:
    """一场预报的标准化结果。"""
    time: List[datetime]
    q_sim: np.ndarray                     # 模型原始输出
    q_corr: np.ndarray                    # 校正后输出（未启用校正时等于 q_sim）
    q_obs: np.ndarray                     # 实测流量，缺测为 nan
    p: np.ndarray
    em: np.ndarray
    corrections: List[Dict[str, Any]] = field(default_factory=list)
    final_state: List[float] = field(default_factory=list)
    state0: List[float] = field(default_factory=list)

    def as_series(self) -> List[Dict[str, Any]]:
        rows = []
        for i, t in enumerate(self.time):
            rows.append({
                'step': i,
                'time': t.isoformat(sep=' ') if hasattr(t, 'isoformat') else str(t),
                'p': round(float(self.p[i]), 3),
                'em': round(float(self.em[i]), 3),
                'q_sim': round(float(self.q_sim[i]), 3),
                'q_corr': round(float(self.q_corr[i]), 3),
                'q_obs': None if not np.isfinite(self.q_obs[i]) else round(float(self.q_obs[i]), 3),
            })
        return rows


def simulate_forecast(P, EM, initial, params: Params,
                      times: Optional[Sequence[datetime]] = None,
                      q_obs: Optional[Sequence[float]] = None,
                      correction_enabled: bool = False,
                      correction_window: int = 0,
                      correction_strength: float = 0.8) -> ForecastOutput:
    """驱动内核完成一场预报。

    与 ``core.xaj.engine.simulate`` 的计算顺序完全一致；仅当启用实时校正时，
    在前 ``correction_window`` 个时段用实测流量对三水源出流状态做误差反馈修正。
    """
    P = np.asarray(P, dtype=float)
    EM = np.asarray(EM, dtype=float)
    n = P.size
    if EM.size != n:
        raise ValueError('降雨与蒸发序列长度不一致')
    if times is None:
        times = [datetime(2023, 1, 1)] * n

    obs = np.full(n, np.nan)
    if q_obs is not None:
        raw = np.asarray(q_obs, dtype=float)
        if raw.size == n:
            obs = raw

    p = params
    WU, WL, WD, S, QS, QI, QG = [float(v) for v in initial]
    # 与一期内核一致：初始蓄量超过参数容量时按容量截断
    WU = min(WU, p.WUM); WL = min(WL, p.WLM); WD = min(WD, p.WDM)
    state0 = [WU, WL, WD, S, QS, QI, QG]

    C0, C1, C2 = muskingum_coefficients(p.KE, p.X)

    q_sim = np.empty(n); q_corr = np.empty(n); q_obs_out = obs.copy()
    qs_s = np.empty(n); qi_s = np.empty(n); qg_s = np.empty(n)
    e_s = np.empty(n); r_s = np.empty(n)
    corrections: List[Dict[str, Any]] = []
    ratios: List[tuple] = []

    prev_qin = 0.0
    prev_qout = 0.0
    FR = 0.0

    for i in range(n):
        EU, EL, ED = three_layer_evap(WU, WL, WD, EM[i], p.K, p.C, p.WLM)
        E = EU + EL + ED
        WU = max(WU - EU, 0.0)
        WL = max(WL - EL, 0.0)
        WD = max(WD - ED, 0.0)

        R, WU, WL, WD = tension_water_runoff(P[i], E, WU, WL, WD, p)
        RS, RI, RG, S, FR = free_water_separation(S, R, FR, p)

        QS = linear_reservoir(QS, RS, p.CS, U_CONV)
        QI = linear_reservoir(QI, RI, p.CI, U_CONV)
        QG = linear_reservoir(QG, RG, p.CG, U_CONV)

        qin = QS + QI + QG
        qout = qin if i == 0 else C0 * qin + C1 * prev_qin + C2 * prev_qout

        q_sim[i] = qout
        qs_s[i] = QS; qi_s[i] = QI; qg_s[i] = QG
        e_s[i] = E; r_s[i] = R

        corrected = qout
        if (correction_enabled and i < correction_window
                and np.isfinite(obs[i]) and obs[i] > 0.0 and qout > 0.5):
            ratios.append((i, float(obs[i] / qout)))

        if correction_enabled and ratios and i == correction_window - 1:
            # 状态更新：用同化窗口末段实测/模拟流量的平均比值修正三水源出流状态。
            # 只在起报时刻修正一次，避免逐时段缩放造成的累积漂移；增益可调。
            raw_k = float(np.clip(np.mean([r for _, r in ratios[-3:]]), 0.5, 2.0))
            k = 1.0 + float(np.clip(correction_strength, 0.0, 1.0)) * (raw_k - 1.0)
            QS *= k; QI *= k; QG *= k
            qin *= k
            corrected = qout * k
            corrections.append({
                'step': i,
                'obs': round(float(obs[i]), 3),
                'sim_before': round(float(qout), 3),
                'factor': round(k, 4),
                'sim_after': round(float(corrected), 3),
            })
        q_corr[i] = corrected
        prev_qin = qin
        prev_qout = corrected

    return ForecastOutput(
        time=list(times), q_sim=q_sim, q_corr=q_corr, q_obs=q_obs_out,
        p=P, em=EM, corrections=corrections,
        final_state=[float(WU), float(WL), float(WD), float(S), float(QS), float(QI), float(QG)],
        state0=state0,
    )


# --------------------------------------------------------------------------- #
# 精度评价
# --------------------------------------------------------------------------- #
def _clean(v: Any) -> Any:
    if isinstance(v, (np.floating, float)):
        v = float(v)
        return None if not np.isfinite(v) else v
    return v


def evaluate_output(out: ForecastOutput, start: int = 0) -> Dict[str, Any]:
    """按整段或“预报段”（跳过校正窗口）评价精度。"""
    mask = np.isfinite(out.q_obs[start:])
    if not mask.any():
        return {'n': 0}
    qo = out.q_obs[start:][mask]
    qs = out.q_corr[start:][mask]
    m = evaluate(qo, qs)
    m = {k: _clean(v) for k, v in m.items()}
    m['n'] = int(mask.sum())
    m['start_step'] = int(start)
    return m


def compare_metrics(base: ForecastOutput, corrected: ForecastOutput,
                    start: int) -> Dict[str, Any]:
    """给出校正前后在“预报段”的指标对比，用于 O1 效果说明。"""
    a = evaluate_output(base, start)
    b = evaluate_output(corrected, start)
    delta = {}
    if a.get('DC') is not None and b.get('DC') is not None:
        delta['DC_gain'] = round(float(b['DC']) - float(a['DC']), 4)
    if a.get('RMSE') is not None and b.get('RMSE') is not None:
        delta['RMSE_reduction_pct'] = round(
            (float(a['RMSE']) - float(b['RMSE'])) / float(a['RMSE']) * 100.0, 2
        )
    return {'without_correction': a, 'with_correction': b, 'delta': delta}


# --------------------------------------------------------------------------- #
# 预警等级
# --------------------------------------------------------------------------- #
def classify_level(peak: float, thresholds: Dict[str, Any]) -> str:
    if peak >= float(thresholds['guar_q']):
        return LEVEL_GUAR
    if peak >= float(thresholds['warn_q']):
        return LEVEL_WARN
    return LEVEL_NORMAL


def water_level(q: float, thresholds: Dict[str, Any]) -> float:
    """两点锚定线性内插水位，仅用于展示量级。"""
    q1, z1 = float(thresholds['warn_q']), float(thresholds['warn_z'])
    q2, z2 = float(thresholds['guar_q']), float(thresholds['guar_z'])
    if q <= 0:
        return 0.0
    return z1 + (q - q1) * (z2 - z1) / (q2 - q1)


# --------------------------------------------------------------------------- #
# 集合预报
# --------------------------------------------------------------------------- #
def _run_one_scenario(P, EM, initial, params, scenario, correction_enabled,
                      correction_window, q_obs, times) -> Dict[str, Any]:
    scaled = shift_series(np.asarray(P, float) * float(scenario['scale']),
                          int(scenario['shift']))
    out = simulate_forecast(
        scaled, EM, initial, params, times=times, q_obs=q_obs,
        correction_enabled=correction_enabled, correction_window=correction_window,
    )
    return {'scenario': scenario, 'output': out}


def run_ensemble(P, EM, initial, params: Params, scenarios: Sequence[Dict[str, Any]],
                 times: Optional[Sequence[datetime]] = None,
                 q_obs: Optional[Sequence[float]] = None,
                 correction_enabled: bool = False,
                 correction_window: int = 0,
                 max_workers: int = 8) -> Dict[str, Any]:
    """多情景并行模拟，返回成员结果、分位数区间与超警概率。"""
    if not scenarios:
        raise ValueError('情景列表为空，无法执行集合预报')
    workers = max(1, min(max_workers, len(scenarios)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        members = list(pool.map(
            lambda sc: _run_one_scenario(P, EM, initial, params, sc,
                                         correction_enabled, correction_window,
                                         q_obs, times),
            scenarios,
        ))

    stack = np.vstack([m['output'].q_corr for m in members])
    lower = np.percentile(stack, 10, axis=0)
    median = np.percentile(stack, 50, axis=0)
    upper = np.percentile(stack, 90, axis=0)
    peaks = np.array([float(m['output'].q_corr.max()) for m in members])
    return {
        'members': members,
        'lower': lower,
        'median': median,
        'upper': upper,
        'peaks': peaks,
    }


def ensemble_metrics(ens: Dict[str, Any], thresholds: Dict[str, Any]) -> Dict[str, Any]:
    peaks = np.asarray(ens['peaks'], float)
    n = int(peaks.size)
    warn, guar = float(thresholds['warn_q']), float(thresholds['guar_q'])
    levels = [classify_level(float(v), thresholds) for v in peaks]
    dist = {lv: int(sum(1 for x in levels if x == lv)) for lv in LEVEL_ORDER}
    peak_med = float(np.median(peaks))
    return {
        'members': n,
        'peak_median': round(peak_med, 3),
        'peak_min': round(float(peaks.min()), 3),
        'peak_max': round(float(peaks.max()), 3),
        'peak_p10': round(float(np.percentile(peaks, 10)), 3),
        'peak_p90': round(float(np.percentile(peaks, 90)), 3),
        'p_warn': round(float((peaks >= warn).mean()), 4),
        'p_guar': round(float((peaks >= guar).mean()), 4),
        'level_distribution': dist,
        'level': classify_level(peak_med, thresholds),
        'Z_median': round(water_level(peak_med, thresholds), 3),
        'scenario_peaks': [
            {'code': m['scenario']['code'], 'scale': m['scenario']['scale'],
             'shift': m['scenario']['shift'], 'peak': round(float(m['output'].q_corr.max()), 3),
             'level': levels[i]}
            for i, m in enumerate(ens['members'])
        ],
    }
