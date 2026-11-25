"""数据源读取：黄金数据集（一期数据包拷贝）与参考阈值。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from app import config

EVENT_COLUMNS = [
    '时间', 'P_青岭(mm)', 'P_石林(mm)', 'P_溪口(mm)', 'P_龙潭(mm)',
    'P_白沙(mm)', 'P_梅溪(mm)', '面雨量P(mm)', '蒸发皿EM(mm)', '实测流量Q(m3/s)',
]
STATION_COLUMNS = EVENT_COLUMNS[1:7]
REQUIRED_COLUMNS = EVENT_COLUMNS


class DatasetExists(ValueError):
    """同一数据集编码重复入库。"""


class DatasetNotFound(LookupError):
    pass


def fixtures_dir() -> Path:
    return Path(config.FIXTURES_DIR)


def read_index() -> Dict[str, Dict[str, Any]]:
    path = fixtures_dir() / 'events_index.csv'
    if not path.exists():
        return {}
    df = pd.read_csv(path, encoding='utf-8-sig')
    out: Dict[str, Dict[str, Any]] = {}
    for _, row in df.iterrows():
        code = str(row['场次编号']).strip()
        out[code] = {k: row[k] for k in df.columns}
    return out


def list_golden_events() -> List[Dict[str, Any]]:
    """列出 fixtures 中实际存在 CSV 的黄金场次。"""
    events_dir = fixtures_dir() / 'events'
    index = read_index()
    rows = []
    for code in config.GOLDEN_EVENT_CODES:
        path = events_dir / f'{code}.csv'
        if not path.exists():
            continue
        meta = index.get(code, {})
        rows.append({
            'code': code,
            'file': path,
            'name': f"{code}（{meta.get('用途', '质控样例')}）",
            'purpose': str(meta.get('用途', '质控样例')),
        })
    return rows


def load_thresholds() -> Dict[str, Any]:
    path = fixtures_dir() / '防汛特征值.csv'
    df = pd.read_csv(path, encoding='utf-8-sig')
    out: Dict[str, Any] = {'warn_z': 28.0, 'warn_q': 500.0,
                           'guar_z': 29.5, 'guar_q': 900.0}
    for _, row in df.iterrows():
        item = str(row['项目']).strip()
        if item == '警戒水位':
            out['warn_z'] = float(row['水位(m)'])
            out['warn_q'] = float(row['相应流量(m³/s)'])
        elif item == '保证水位':
            out['guar_z'] = float(row['水位(m)'])
            out['guar_q'] = float(row['相应流量(m³/s)'])
    return out


def load_scenarios() -> List[Dict[str, Any]]:
    path = fixtures_dir() / '集合预报情景.csv'
    df = pd.read_csv(path, encoding='utf-8-sig')
    rows = []
    for _, r in df.iterrows():
        base = str(r['基准场次']).strip()
        rows.append({
            'code': str(r['情景编号']).strip(),
            'base_event': base,
            'scale': float(r['降雨缩放系数']),
            'shift': int(r['雨型时移(时段)']),
            'note': str(r['说明']),
        })
    return rows


def load_params_file(path: Path | None = None) -> Dict[str, float]:
    import json
    p = path or (fixtures_dir() / 'calibrated_params.json')
    return {k: float(v) for k, v in json.loads(Path(p).read_text(encoding='utf-8')).items()}


def read_event_csv(path: Path) -> pd.DataFrame:
    """读取一场洪水 CSV，缺列属致命错误，直接抛 ValueError。"""
    df = pd.read_csv(path, encoding='utf-8-sig')
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f'文件缺少必需列: {missing}')
    return df
