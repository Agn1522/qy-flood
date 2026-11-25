"""O3 集合预报情景接口。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.serializers import scenario_dict
from app.services.ensemble import list_scenarios
from db.models import Dataset
from db.session import get_db

router = APIRouter(prefix='/api/scenarios', tags=['O3 集合预报'])


@router.get('', summary='情景列表（按数据集）')
def get_scenarios(dataset_id: int = Query(...), db: Session = Depends(get_db)):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail=f'数据集 {dataset_id} 不存在')
    rows = list_scenarios(db, dataset_id)
    return {'dataset': {'id': ds.id, 'code': ds.code}, 'items': [scenario_dict(s) for s in rows],
            'total': len(rows)}
