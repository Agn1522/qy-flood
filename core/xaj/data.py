"""数据读取：场次文件、场次索引、流域信息与集合预报情景。"""
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List
import pandas as pd

ROOT = Path(__file__).resolve().parents[2] / '青河流域数据包-学生版_QQ浏览器压缩包' / '青河流域数据包-学生版'

AREA_KM2 = 2000.0
DT_H = 6.0
U_CONV = AREA_KM2 / (3.6 * DT_H)   # 流量换算系数 (m3/s)/(mm/6h) = 92.6


@dataclass
class Event:
    """单场洪水的基本信息与初始状态。"""
    eid: int
    purpose: str
    time: pd.DatetimeIndex
    P: 'np.ndarray'
    EM: 'np.ndarray'
    Qobs: 'np.ndarray'
    WU0: float
    WL0: float
    WD0: float
    S0: float
    QS0: float
    QI0: float
    QG0: float

    @property
    def initial(self):
        return (self.WU0, self.WL0, self.WD0, self.S0, self.QS0, self.QI0, self.QG0)

    @property
    def peak_obs(self) -> float:
        return float(self.Qobs.max())

    @property
    def peak_index(self) -> int:
        return int(self.Qobs.argmax())


def load_events(root: Path = ROOT) -> Dict[int, Event]:
    idx = pd.read_csv(root / 'events_index.csv', encoding='utf-8-sig')
    events: Dict[int, Event] = {}
    for _, row in idx.iterrows():
        eid = int(str(row['场次编号']).replace('event', ''))
        df = pd.read_csv(root / 'events' / f'event{eid}.csv', encoding='utf-8-sig')
        events[eid] = Event(
            eid=eid,
            purpose=str(row['用途']),
            time=pd.DatetimeIndex(pd.to_datetime(df['时间'])),
            P=df['面雨量P(mm)'].to_numpy(dtype=float),
            EM=df['蒸发皿EM(mm)'].to_numpy(dtype=float),
            Qobs=df['实测流量Q(m3/s)'].to_numpy(dtype=float),
            WU0=float(row['初始WU(mm)']), WL0=float(row['初始WL(mm)']),
            WD0=float(row['初始WD(mm)']), S0=float(row['初始S(mm)']),
            QS0=float(row['初始QS(m³/s)']), QI0=float(row['初始QI(m³/s)']),
            QG0=float(row['初始QG(m³/s)']),
        )
    return events


def load_scenarios(root: Path = ROOT) -> List[dict]:
    """读取集合预报情景（降雨缩放/时移）。"""
    df = pd.read_csv(root / '集合预报情景.csv', encoding='utf-8-sig')
    out = []
    for _, r in df.iterrows():
        out.append({
            'sid': str(r['情景编号']),
            'base': int(str(r['基准场次']).replace('event', '')),
            'scale': float(r['降雨缩放系数']),
            'shift': int(r['雨型时移(时段)']),
            'note': str(r['说明']),
        })
    return out


def load_flood_thresholds(root: Path = ROOT) -> dict:
    df = pd.read_csv(root / '防汛特征值.csv', encoding='utf-8-sig')
    out = {}
    for _, r in df.iterrows():
        out[str(r['项目'])] = {'Z': float(r['水位(m)']), 'Q': float(r['相应流量(m³/s)'])}
    return out
