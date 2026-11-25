"""M4 方案管理接口：版本化 CRUD 与激活切换。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.schemas import SchemeCreate, SchemeUpdate
from app.serializers import scheme_dict
from app.services import schemes as svc
from db.session import get_db

router = APIRouter(prefix='/api/schemes', tags=['M4 方案管理'])


@router.get('', summary='方案列表（含历史版本）')
def list_schemes(db: Session = Depends(get_db)):
    rows = svc.list_schemes(db)
    active = svc.get_active(db)
    return {'items': [scheme_dict(s) for s in rows], 'total': len(rows),
            'active_id': active.id if active else None}


@router.post('', summary='新建方案', status_code=201)
def create_scheme(payload: SchemeCreate, db: Session = Depends(get_db)):
    try:
        obj = svc.create_scheme(db, payload.name, payload.params, notes=payload.notes,
                                actor='operator', activate=payload.activate)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return scheme_dict(obj)


@router.get('/{scheme_id}', summary='方案详情')
def get_scheme(scheme_id: int, db: Session = Depends(get_db)):
    try:
        obj = svc.get_scheme(db, scheme_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return scheme_dict(obj)


@router.put('/{scheme_id}', summary='修改方案（参数变化自动生成新版本）')
def update_scheme(scheme_id: int, payload: SchemeUpdate, db: Session = Depends(get_db)):
    try:
        obj = svc.update_scheme(db, scheme_id, params=payload.params, notes=payload.notes)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return scheme_dict(obj)


@router.post('/{scheme_id}/activate', summary='切换当前方案')
def activate_scheme(scheme_id: int, db: Session = Depends(get_db)):
    try:
        obj = svc.activate_scheme(db, scheme_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    return scheme_dict(obj)


@router.delete('/{scheme_id}', summary='删除方案（被引用时禁止）')
def delete_scheme(scheme_id: int, db: Session = Depends(get_db)):
    try:
        svc.delete_scheme(db, scheme_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except svc.SchemeInUse as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    return {'deleted': scheme_id}
