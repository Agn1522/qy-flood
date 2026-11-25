"""M1 数据集接口：入库、质控查看、删除。"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.schemas import GoldenIngest
from app.serializers import dataset_dict, observation_dict
from app.services import ingest as ingest_svc
from app.services.loader import DatasetExists, list_golden_events
from db.models import Dataset, ForecastRun
from db.session import get_db

router = APIRouter(prefix='/api/datasets', tags=['M1 数据入库与质控'])


@router.get('', summary='数据集列表')
def list_datasets(db: Session = Depends(get_db)):
    rows = list(db.scalars(select(Dataset).order_by(Dataset.id)))
    return {'items': [dataset_dict(d) for d in rows], 'total': len(rows)}


@router.post('/ingest-golden', summary='导入黄金数据集（演示数据）', status_code=201)
def ingest_golden(payload: GoldenIngest, db: Session = Depends(get_db)):
    wanted = set(payload.codes or [])
    created, skipped = [], []
    for item in list_golden_events():
        if wanted and item['code'] not in wanted:
            continue
        if db.scalar(select(Dataset.id).where(Dataset.code == item['code'])):
            skipped.append(item['code'])
            continue
        ds = ingest_svc.ingest_file(db, item['file'], code=item['code'],
                                    name=item['name'], notes='黄金数据集（演示导入）',
                                    actor=payload.operator)
        created.append(dataset_dict(ds))
    return {'created': created, 'skipped': skipped}


@router.post('', summary='上传 CSV 入库', status_code=201)
async def upload_dataset(
    file: UploadFile = File(...),
    code: str = Form(default=''),
    name: str = Form(default=''),
    actor: str = Form(default='operator'),
    db: Session = Depends(get_db),
):
    if not (file.filename or '').lower().endswith('.csv'):
        raise HTTPException(status_code=422, detail='仅支持 CSV 文件')
    content = await file.read()
    if not content:
        raise HTTPException(status_code=422, detail='文件为空')
    try:
        ds = ingest_svc.ingest_bytes(
            db, content, file.filename,
            code=code.strip() or None,
            name=name.strip() or None,
            actor=actor,
        )
    except DatasetExists as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return dataset_dict(ds)


@router.get('/{dataset_id}', summary='数据集详情（含观测与质控标记）')
def get_dataset(dataset_id: int, include_observations: bool = Query(default=True),
                flagged_only: bool = Query(default=False),
                db: Session = Depends(get_db)):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f'数据集 {dataset_id} 不存在')
    return dataset_dict(ds, include_obs=include_observations, only_flagged=flagged_only)


@router.get('/{dataset_id}/observations', summary='观测序列与质控问题')
def list_observations(dataset_id: int, flagged_only: bool = Query(default=False),
                      db: Session = Depends(get_db)):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f'数据集 {dataset_id} 不存在')
    obs = [o for o in ds.observations if (o.flags or not flagged_only)]
    return {'dataset': dataset_dict(ds), 'items': [observation_dict(o) for o in obs]}


@router.delete('/{dataset_id}', summary='删除数据集（有预报引用时禁止）')
def delete_dataset(dataset_id: int, db: Session = Depends(get_db)):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f'数据集 {dataset_id} 不存在')
    used = db.scalar(select(ForecastRun.id).where(ForecastRun.dataset_id == dataset_id).limit(1))
    if used is not None:
        raise HTTPException(status_code=409, detail='数据集已被预报引用，禁止删除')
    db.delete(ds)
    db.commit()
    return {'deleted': dataset_id}
