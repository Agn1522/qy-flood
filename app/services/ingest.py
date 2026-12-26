"""M1 数据入库与质控。

流程
----
1. 结构校验（缺列、时间不可解析）→ 直接拒绝；
2. 逐时段逐列检查：缺测（空值 / -999）、负值、超阈值极值、时间乱序；
3. 缺测与负值用线性插值修补并留痕；极值只标记不修改；
4. 写入 dataset / observation，保存原始值、修补值、问题清单与质控摘要。

设计原则与一期数据包校验器一致：**只报告、可修补，但修补必须留痕**。
"""
from __future__ import annotations

import hashlib
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.audit import log_action
from app.services.loader import (DatasetExists, EVENT_COLUMNS, REQUIRED_COLUMNS,
                                 STATION_COLUMNS, load_thresholds, read_event_csv,
                                 read_index)
from app.services.util import jsonable
from db.models import Dataset, Observation

MISSING_MARK = -999
DT_HOURS = 6.0
LIMITS = {'P': 200.0, 'EM': 30.0, 'Q': 3000.0}

DEFAULT_INITIAL_STATE = {
    'WU0': 20.0, 'WL0': 20.0, 'WD0': 0.0, 'S0': 25.0,
    'QS0': 0.5, 'QI0': 3.0, 'QG0': 6.0,
}


def _index_state(code: str) -> Dict[str, float]:
    index = read_index()
    row = index.get(code)
    if row is None:
        row = index.get(code.split('_')[0])
    if row is not None and '初始WU(mm)' in row:
        return {
            'WU0': float(row['初始WU(mm)']), 'WL0': float(row['初始WL(mm)']),
            'WD0': float(row['初始WD(mm)']), 'S0': float(row['初始S(mm)']),
            'QS0': float(row['初始QS(m³/s)']), 'QI0': float(row['初始QI(m³/s)']),
            'QG0': float(row['初始QG(m³/s)']),
        }
    return dict(DEFAULT_INITIAL_STATE)


def _clean_series(s: pd.Series) -> pd.Series:
    """缺测/负值置 NaN 后线性插值，返回修补后的序列（仍可能含 NaN）。"""
    return s.interpolate(method='linear', limit_direction='both')


def prepare_frame(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[int, List[dict]], Dict[str, Any]]:
    """执行质控与修补，返回 (清洗后的表, 每行问题清单, 质控摘要)。"""
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f'文件缺少必需列: {missing}')

    try:
        times = pd.to_datetime(df['时间'])
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f'时间列无法解析: {exc}') from exc
    if times.isna().any():
        raise ValueError('时间列存在空值或无法解析的时刻')

    raw = pd.DataFrame({'time': times})
    for col in EVENT_COLUMNS[1:]:
        raw[col] = pd.to_numeric(df[col], errors='coerce')

    flags: Dict[int, List[dict]] = {i: [] for i in range(len(raw))}
    cleaned = raw.copy()
    stat = {'缺测': 0, '负值': 0, '越界': 0, '乱序': 0}

    def add(i: int, col: str, issue: str, value: Any, action: str) -> None:
        stat[issue] += 1
        flags[i].append({
            'step': i, 'column': col, 'issue': issue,
            'value': None if value is None or (isinstance(value, float) and math.isnan(value)) else value,
            'action': action,
        })

    # 缺测与负值
    for col in EVENT_COLUMNS[1:]:
        vals = raw[col]
        for i in range(len(vals)):
            v = vals.iat[i]
            if pd.isna(v) or float(v) == MISSING_MARK:
                add(i, col, '缺测', None if pd.isna(v) else float(v), '线性插值修补')
                cleaned.iat[i, cleaned.columns.get_loc(col)] = np.nan
            elif float(v) < 0:
                add(i, col, '负值', float(v), '按缺测处理并插值')
                cleaned.iat[i, cleaned.columns.get_loc(col)] = np.nan

    # 极值（只标记，不修改）
    for i in range(len(cleaned)):
        p = cleaned['面雨量P(mm)'].iat[i]
        if pd.notna(p) and float(p) > LIMITS['P']:
            add(i, '面雨量P(mm)', '越界', float(p), '保留原值，标记可疑')
        em = cleaned['蒸发皿EM(mm)'].iat[i]
        if pd.notna(em) and float(em) > LIMITS['EM']:
            add(i, '蒸发皿EM(mm)', '越界', float(em), '保留原值，标记可疑')
        q = cleaned['实测流量Q(m3/s)'].iat[i]
        if pd.notna(q) and float(q) > LIMITS['Q']:
            add(i, '实测流量Q(m3/s)', '越界', float(q), '保留原值，标记可疑')

    # 时间乱序
    for i in range(1, len(raw)):
        gap = (raw['time'].iat[i] - raw['time'].iat[i - 1]).total_seconds() / 3600.0
        if gap <= 0:
            add(i, '时间', '乱序', gap, '保持原顺序入库')
        elif abs(gap - DT_HOURS) > 1e-6:
            add(i, '时间', '乱序', gap, '保持原顺序入库')

    # 修补：数值列线性插值；面雨量与蒸发端点补 0；实测流量保持缺测
    for col in EVENT_COLUMNS[1:]:
        cleaned[col] = _clean_series(cleaned[col])
    cleaned['面雨量P(mm)'] = cleaned['面雨量P(mm)'].fillna(0.0)
    cleaned['蒸发皿EM(mm)'] = cleaned['蒸发皿EM(mm)'].fillna(0.0)
    for col in STATION_COLUMNS:
        cleaned[col] = cleaned[col].fillna(0.0)

    status_by_row = {i: ('suspect' if flags[i] else 'ok') for i in flags}
    qvals = [v for v in cleaned['实测流量Q(m3/s)'] if pd.notna(v)]
    summary = {
        'n_steps': int(len(cleaned)),
        'issues_total': int(sum(stat.values())),
        'by_type': stat,
        'flagged_steps': int(sum(1 for fs in flags.values() if fs)),
        'status': {
            'ok': int(sum(1 for s in status_by_row.values() if s == 'ok')),
            'suspect': int(sum(1 for s in status_by_row.values() if s == 'suspect')),
        },
        'time_range': [times.iloc[0].isoformat(sep=' '), times.iloc[-1].isoformat(sep=' ')],
        'p_total': round(float(cleaned['面雨量P(mm)'].sum()), 2),
        'peak_obs': round(float(max(qvals)), 2) if qvals else None,
    }
    return cleaned, flags, summary


def ingest_dataframe(db: Session, df: pd.DataFrame, code: str, name: str | None = None,
                     source_file: str = '', notes: str = '', actor: str = 'operator',
                     commit: bool = True) -> Dataset:
    code = code.strip()
    if not code:
        raise ValueError('数据集编码不能为空')
    exists = db.scalar(select(Dataset).where(Dataset.code == code))
    if exists is not None:
        raise DatasetExists(f'数据集 {code} 已存在')

    cleaned, flags, summary = prepare_frame(df)
    thresholds = load_thresholds()
    ds = Dataset(
        code=code,
        name=name or code,
        source_file=source_file,
        n_steps=len(cleaned),
        initial_state=_index_state(code),
        thresholds=thresholds,
        qc_summary=jsonable(summary),
        notes=notes,
        created_at=datetime.now(),
    )
    db.add(ds)
    db.flush()

    for i in range(len(cleaned)):
        row = cleaned.iloc[i]
        stations = {
            col.replace('P_', '').replace('(mm)', ''): round(float(row[col]), 2)
            for col in STATION_COLUMNS
        }
        raw_vals = {}
        for col in EVENT_COLUMNS[1:]:
            v = pd.to_numeric(pd.Series([df[col].iloc[i]]), errors='coerce').iat[0]
            raw_vals[col] = None if pd.isna(v) else float(v)
        q = row['实测流量Q(m3/s)']
        db.add(Observation(
            dataset_id=ds.id,
            step=i,
            time=row['time'].to_pydatetime(),
            p=round(float(row['面雨量P(mm)']), 3),
            em=round(float(row['蒸发皿EM(mm)']), 3),
            q_obs=None if pd.isna(q) else round(float(q), 3),
            p_stations=jsonable(stations),
            raw=jsonable(raw_vals),
            flags=jsonable(flags[i]),
            status='suspect' if flags[i] else 'ok',
        ))

    log_action(db, actor=actor, action='dataset.ingest', object_type='dataset',
               object_id=str(ds.id),
               detail={'code': code, 'n_steps': len(cleaned), 'qc': summary},
               commit=False)
    # UC5：入库即时质控巡检，发现异常立即告警值班人员（数秒内完成，满足 5 min 内告警）
    from app.services import qc as qc_svc
    qc_svc.raise_if_needed(db, ds, source='ingest', actor=actor)
    if commit:
        db.commit()
        db.refresh(ds)
    else:
        db.flush()
    return ds


def ingest_file(db: Session, path: Path, code: str | None = None,
                name: str | None = None, notes: str = '',
                actor: str = 'operator', commit: bool = True) -> Dataset:
    path = Path(path)
    df = read_event_csv(path)
    ds_code = code or path.stem
    return ingest_dataframe(db, df, ds_code, name=name, source_file=path.name,
                            notes=notes, actor=actor, commit=commit)


def ingest_bytes(db: Session, content: bytes, filename: str, code: str | None = None,
                 name: str | None = None, actor: str = 'operator') -> Dataset:
    import io
    df = pd.read_csv(io.BytesIO(content), encoding='utf-8-sig')
    ds_code = code or Path(filename).stem
    return ingest_dataframe(db, df, ds_code, name=name or filename,
                            source_file=filename, actor=actor)


def random_code(prefix: str = 'upload') -> str:
    seed = datetime.now().isoformat()
    return f'{prefix}-{hashlib.sha1(seed.encode()).hexdigest()[:8]}'
