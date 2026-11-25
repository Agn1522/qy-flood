"""M4 方案管理：参数集版本化、增删与激活切换。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services.audit import log_action
from app.services.util import jsonable
from core.adapter import params_from_dict, params_to_dict
from db.models import ForecastRun, ParamSet


class SchemeInUse(ValueError):
    """方案已被预报引用，禁止删除。"""


def list_schemes(db: Session) -> List[ParamSet]:
    return list(db.scalars(select(ParamSet).order_by(ParamSet.name, ParamSet.version)))


def get_scheme(db: Session, scheme_id: int) -> ParamSet:
    obj = db.get(ParamSet, scheme_id)
    if obj is None:
        raise LookupError(f'方案 {scheme_id} 不存在')
    return obj


def get_active(db: Session) -> Optional[ParamSet]:
    return db.scalar(select(ParamSet).where(ParamSet.is_active.is_(True))
                     .order_by(ParamSet.id.desc()))


def get_by_name(db: Session, name: str) -> Optional[ParamSet]:
    return db.scalar(select(ParamSet).where(ParamSet.name == name)
                     .order_by(ParamSet.version.desc()))


def create_scheme(db: Session, name: str, params: Dict[str, Any], notes: str = '',
                  source: str = 'manual', actor: str = 'operator',
                  activate: bool = False) -> ParamSet:
    name = name.strip()
    if not name:
        raise ValueError('方案名称不能为空')
    checked = params_from_dict({k: float(v) for k, v in params.items()})
    max_ver = db.scalar(select(func.max(ParamSet.version)).where(ParamSet.name == name)) or 0
    has_active = get_active(db) is not None
    obj = ParamSet(
        name=name, version=int(max_ver) + 1,
        params=jsonable(params_to_dict(checked)),
        notes=notes, source=source,
        is_active=activate or not has_active,
    )
    if obj.is_active:
        _deactivate_all(db)
        obj.is_active = True
    db.add(obj)
    db.flush()
    log_action(db, actor, 'scheme.create', 'scheme', str(obj.id),
               {'name': name, 'version': obj.version, 'params': obj.params,
                'active': obj.is_active}, commit=False)
    return obj


def update_scheme(db: Session, scheme_id: int, params: Dict[str, Any] | None = None,
                  notes: str | None = None, actor: str = 'operator') -> ParamSet:
    """修改方案：参数变化时生成新版本；仅改备注则原地更新。"""
    old = get_scheme(db, scheme_id)
    if params is None:
        if notes is not None:
            old.notes = notes
            log_action(db, actor, 'scheme.update', 'scheme', str(old.id),
                       {'notes': notes}, commit=False)
        return old

    checked = params_from_dict({k: float(v) for k, v in params.items()})
    max_ver = db.scalar(select(func.max(ParamSet.version)).where(ParamSet.name == old.name)) or 0
    obj = ParamSet(
        name=old.name, version=int(max_ver) + 1,
        params=jsonable(params_to_dict(checked)),
        notes=old.notes if notes is None else notes,
        source='revision', is_active=old.is_active,
    )
    if old.is_active:
        _deactivate_all(db)
        obj.is_active = True
    db.add(obj)
    db.flush()
    log_action(db, actor, 'scheme.update', 'scheme', str(obj.id),
               {'name': obj.name, 'from_version': old.version, 'to_version': obj.version,
                'params': obj.params}, commit=False)
    return obj


def activate_scheme(db: Session, scheme_id: int, actor: str = 'operator') -> ParamSet:
    obj = get_scheme(db, scheme_id)
    _deactivate_all(db)
    obj.is_active = True
    db.flush()
    log_action(db, actor, 'scheme.activate', 'scheme', str(obj.id),
               {'name': obj.name, 'version': obj.version}, commit=False)
    return obj


def delete_scheme(db: Session, scheme_id: int, actor: str = 'operator') -> None:
    obj = get_scheme(db, scheme_id)
    used = db.scalar(select(ForecastRun.id).where(ForecastRun.param_set_id == scheme_id).limit(1))
    if used is not None:
        raise SchemeInUse(f'方案 {obj.name} v{obj.version} 已被预报运行引用，不能删除')
    db.delete(obj)
    log_action(db, actor, 'scheme.delete', 'scheme', str(scheme_id),
               {'name': obj.name, 'version': obj.version}, commit=False)


def _deactivate_all(db: Session) -> None:
    for row in db.scalars(select(ParamSet).where(ParamSet.is_active.is_(True))):
        row.is_active = False
