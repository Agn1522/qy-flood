"""ORM 模型：数据入库、方案版本、预报运行、预警与操作留痕。

时间统一存为本地业务时间（Asia/Shanghai）的 naive datetime，与观测时段保持同一时间轴。
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from sqlalchemy import (Boolean, DateTime, Float, ForeignKey, Integer, JSON,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now_local() -> datetime:
    return datetime.now()


class Base(DeclarativeBase):
    pass


class Dataset(Base):
    """一场入库洪水（M1）：观测序列 + 质控摘要 + 初始状态。"""
    __tablename__ = 'datasets'

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    basin: Mapped[str] = mapped_column(String(64), default='青河流域')
    area_km2: Mapped[float] = mapped_column(Float, default=2000.0)
    dt_hours: Mapped[float] = mapped_column(Float, default=6.0)
    source_file: Mapped[str] = mapped_column(String(255), default='')
    n_steps: Mapped[int] = mapped_column(Integer, default=0)
    initial_state: Mapped[dict] = mapped_column(JSON, default=dict)
    thresholds: Mapped[dict] = mapped_column(JSON, default=dict)
    qc_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_local)

    observations: Mapped[List['Observation']] = relationship(
        back_populates='dataset', order_by='Observation.step',
        cascade='all, delete-orphan')

    @property
    def peak_obs(self) -> Optional[float]:
        vals = [o.q_obs for o in self.observations if o.q_obs is not None]
        return max(vals) if vals else None


class Observation(Base):
    """时段观测。``p``/``em``/``q_obs`` 为质控后的可用值，原始值见 ``raw``。"""
    __tablename__ = 'observations'
    __table_args__ = (UniqueConstraint('dataset_id', 'step', name='uq_obs_dataset_step'),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id', ondelete='CASCADE'),
                                            index=True)
    step: Mapped[int] = mapped_column(Integer)
    time: Mapped[datetime] = mapped_column(DateTime)
    p: Mapped[float] = mapped_column(Float, default=0.0)
    em: Mapped[float] = mapped_column(Float, default=0.0)
    q_obs: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p_stations: Mapped[dict] = mapped_column(JSON, default=dict)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    flags: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default='ok')

    dataset: Mapped['Dataset'] = relationship(back_populates='observations')


class ParamSet(Base):
    """参数方案（M4）：同名方案按版本递增，保留完整历史。"""
    __tablename__ = 'param_sets'
    __table_args__ = (UniqueConstraint('name', 'version', name='uq_param_name_version'),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    params: Mapped[dict] = mapped_column(JSON)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    source: Mapped[str] = mapped_column(String(64), default='manual')
    notes: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_local)


class Scenario(Base):
    """集合预报情景（O3），绑定到基准场次对应的数据集。"""
    __tablename__ = 'scenarios'
    __table_args__ = (UniqueConstraint('dataset_id', 'code', name='uq_scenario_dataset_code'),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id', ondelete='CASCADE'),
                                            index=True)
    code: Mapped[str] = mapped_column(String(32))
    base_event: Mapped[str] = mapped_column(String(32), default='')
    scale: Mapped[float] = mapped_column(Float)
    shift: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default='')


class ForecastRun(Base):
    """一次预报（M2），同时承载 M5 回放所需的输入快照与版本信息。"""
    __tablename__ = 'forecast_runs'

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id'), index=True)
    dataset_code: Mapped[str] = mapped_column(String(64), index=True)
    param_set_id: Mapped[int] = mapped_column(ForeignKey('param_sets.id'), index=True)
    scheme_name: Mapped[str] = mapped_column(String(128), default='')
    scheme_version: Mapped[int] = mapped_column(Integer, default=1)
    kind: Mapped[str] = mapped_column(String(16), default='deterministic')  # deterministic/ensemble
    mode: Mapped[str] = mapped_column(String(16), default='manual')         # manual/scheduled
    status: Mapped[str] = mapped_column(String(16), default='success')
    correction_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    correction_window: Mapped[int] = mapped_column(Integer, default=0)
    ensemble_members: Mapped[int] = mapped_column(Integer, default=0)
    # UC2 产品签发：pending（待签发）→ issued（已签发，产品生成）→ published（已发布）
    issue_status: Mapped[str] = mapped_column(String(16), default='pending')
    issued_by: Mapped[str] = mapped_column(String(64), default='')
    issued_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    issue_note: Mapped[str] = mapped_column(Text, default='')
    product_no: Mapped[str] = mapped_column(String(64), default='')
    published_by: Mapped[str] = mapped_column(String(64), default='')
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    input_hash: Mapped[str] = mapped_column(String(64), default='')
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    lead_metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    operator: Mapped[str] = mapped_column(String(64), default='operator')
    note: Mapped[str] = mapped_column(Text, default='')
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_local, index=True)
    finished_at: Mapped[datetime] = mapped_column(DateTime, default=now_local)

    steps: Mapped[List['RunStep']] = relationship(
        back_populates='run', order_by='RunStep.step', cascade='all, delete-orphan')
    alerts: Mapped[List['Alert']] = relationship(
        back_populates='run', cascade='all, delete-orphan')


class RunStep(Base):
    """预报过程线单时段结果。``q_corr`` 为校正后流量，未启用时等于 ``q_sim``。"""
    __tablename__ = 'run_steps'
    __table_args__ = (UniqueConstraint('run_id', 'step', name='uq_step_run_step'),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey('forecast_runs.id', ondelete='CASCADE'),
                                        index=True)
    step: Mapped[int] = mapped_column(Integer)
    time: Mapped[datetime] = mapped_column(DateTime)
    p: Mapped[float] = mapped_column(Float, default=0.0)
    em: Mapped[float] = mapped_column(Float, default=0.0)
    q_sim: Mapped[float] = mapped_column(Float, default=0.0)
    q_corr: Mapped[float] = mapped_column(Float, default=0.0)
    q_obs: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    q_lower: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    q_upper: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    run: Mapped['ForecastRun'] = relationship(back_populates='steps')


class Alert(Base):
    """预警记录（O2）：超警自动判别 + 通知投递结果。"""
    __tablename__ = 'alerts'

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey('forecast_runs.id', ondelete='CASCADE'),
                                        index=True)
    dataset_code: Mapped[str] = mapped_column(String(64), default='')
    level: Mapped[str] = mapped_column(String(16))
    peak: Mapped[float] = mapped_column(Float)
    warn_q: Mapped[float] = mapped_column(Float)
    guar_q: Mapped[float] = mapped_column(Float)
    p_guar: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    message: Mapped[str] = mapped_column(Text, default='')
    channel: Mapped[str] = mapped_column(String(32), default='console')
    delivery: Mapped[str] = mapped_column(String(32), default='logged')
    # UC2：内部预警在签发前仅入库留痕，签发并发布后才标记为已发布并对外推送
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_local, index=True)
    acked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ack_by: Mapped[str] = mapped_column(String(64), default='')

    run: Mapped['ForecastRun'] = relationship(back_populates='alerts')


class QcAlert(Base):
    """UC5 数据质量巡检告警：缺测/负值/越界/乱序自动通知值班人员。"""
    __tablename__ = 'qc_alerts'

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id', ondelete='CASCADE'),
                                            index=True)
    dataset_code: Mapped[str] = mapped_column(String(64), default='', index=True)
    issues_total: Mapped[int] = mapped_column(Integer, default=0)
    flagged_steps: Mapped[int] = mapped_column(Integer, default=0)
    by_type: Mapped[dict] = mapped_column(JSON, default=dict)
    signature: Mapped[str] = mapped_column(String(64), default='', index=True)
    message: Mapped[str] = mapped_column(Text, default='')
    channel: Mapped[str] = mapped_column(String(32), default='console')
    delivery: Mapped[str] = mapped_column(String(32), default='logged')
    source: Mapped[str] = mapped_column(String(16), default='ingest')  # ingest/scheduled/manual
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_local, index=True)
    acked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ack_by: Mapped[str] = mapped_column(String(64), default='')


class AuditLog(Base):
    """操作留痕（M5）：所有写操作均落一条记录，可追溯到具体对象。"""
    __tablename__ = 'audit_logs'

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now_local, index=True)
    actor: Mapped[str] = mapped_column(String(64), default='system')
    action: Mapped[str] = mapped_column(String(64), index=True)
    object_type: Mapped[str] = mapped_column(String(32), index=True)
    object_id: Mapped[str] = mapped_column(String(64), default='', index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
