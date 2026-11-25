"""内核适配层测试：与一期内核一致、实时校正、集合统计。"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from core.adapter import (ensemble_metrics, evaluate_output, params_from_dict,
                          run_ensemble, simulate_forecast)
from core.xaj.engine import simulate
from core.xaj.ensemble import shift_series

FIX = __import__('pathlib').Path(__file__).resolve().parents[1] / 'fixtures' / 'golden'


def _event(code: str):
    df = pd.read_csv(FIX / 'events' / f'{code}.csv', encoding='utf-8-sig')
    return (df['面雨量P(mm)'].to_numpy(float), df['蒸发皿EM(mm)'].to_numpy(float),
            df['实测流量Q(m3/s)'].to_numpy(float))


def _params():
    return params_from_dict(json.loads((FIX / 'calibrated_params.json').read_text(encoding='utf-8')))


EVENT4_INIT = [20.0, 13.2, 0.0, 25.0, 0.5, 3.0, 6.0]
EVENT2_INIT = [20.0, 24.3, 0.0, 25.0, 0.5, 3.0, 6.0]
THRESHOLDS = {'warn_z': 28.0, 'warn_q': 500.0, 'guar_z': 29.5, 'guar_q': 900.0}


def test_adapter_matches_engine_exactly():
    P, EM, Q = _event('event4')
    p = _params()
    ref = simulate(P, EM, EVENT4_INIT, p)
    out = simulate_forecast(P, EM, EVENT4_INIT, p, q_obs=Q)
    assert np.max(np.abs(out.q_sim - ref.Q)) < 1e-9
    assert np.allclose(out.q_corr, out.q_sim)


def test_baseline_metrics_match_phase_one():
    P, EM, Q = _event('event4')
    out = simulate_forecast(P, EM, EVENT4_INIT, _params(), q_obs=Q)
    m = evaluate_output(out, 0)
    assert m['DC'] == pytest.approx(0.990666997, abs=1e-6)
    assert m['RMSE'] == pytest.approx(10.997070, abs=1e-5)
    assert m['peak_sim'] == pytest.approx(396.640584, abs=1e-4)


def test_realtime_correction_improves_lead_metrics():
    P, EM, Q = _event('event4')
    p = _params()
    base = simulate_forecast(P, EM, EVENT4_INIT, p, q_obs=Q)
    corr = simulate_forecast(P, EM, EVENT4_INIT, p, q_obs=Q,
                             correction_enabled=True, correction_window=8)
    assert len(corr.corrections) == 1
    assert corr.corrections[0]['factor'] < 1.0
    # 起报前 8 段一致，窗口结束后差异显现
    assert np.allclose(corr.q_corr[:7], base.q_sim[:7])
    assert abs(corr.q_corr[-1] - base.q_sim[-1]) > 1e-6
    b = evaluate_output(base, 8)
    c = evaluate_output(corr, 8)
    assert c['RMSE'] < b['RMSE']
    assert c['DC'] > b['DC']


def test_scenario_shift_series():
    arr = np.array([1.0, 2.0, 3.0, 4.0])
    assert np.allclose(shift_series(arr, 1), [0, 1, 2, 3])
    assert np.allclose(shift_series(arr, -2), [3, 4, 0, 0])


def test_ensemble_quantiles_and_probability():
    P, EM, Q = _event('event2')
    scenarios = [
        {'code': 'S07', 'scale': 1.0, 'shift': -2},
        {'code': 'S08', 'scale': 1.0, 'shift': 0},
        {'code': 'S09', 'scale': 1.0, 'shift': 2},
        {'code': 'S14', 'scale': 1.2, 'shift': 0},
    ]
    ens = run_ensemble(P, EM, EVENT2_INIT, _params(), scenarios, q_obs=Q, max_workers=4)
    assert len(ens['members']) == 4
    assert np.all(ens['lower'] <= ens['median'] + 1e-9)
    assert np.all(ens['median'] <= ens['upper'] + 1e-9)
    stats = ensemble_metrics(ens, THRESHOLDS)
    assert stats['members'] == 4
    assert 0.0 <= stats['p_warn'] <= 1.0
    assert 0.0 <= stats['p_guar'] <= 1.0
    assert stats['peak_min'] <= stats['peak_median'] <= stats['peak_max']
