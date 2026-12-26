"""M2/M3/M5 预报接口：起报、列表、过程线、对比与回放。"""
from __future__ import annotations

from typing import List

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.schemas import (EnsembleCreate, ForecastCreate, IssueRequest,
                         PublishRequest, ReplayRequest)
from app.serializers import run_brief, run_detail, step_dict
from app.services import ensemble as ensemble_svc
from app.services import error_analysis as ea_svc
from app.services import forecast as fc
from app.services import issue as issue_svc
from app.services.replay import replay_run
from db.models import Dataset, ForecastRun
from db.session import get_db

router = APIRouter(prefix='/api/forecasts', tags=['M2/M3/M5 预报流水线'])


@router.get('', summary='预报列表（M3）')
def list_forecasts(dataset_code: str | None = Query(default=None),
                   kind: str | None = Query(default=None),
                   limit: int = Query(default=50, ge=1, le=200),
                   offset: int = Query(default=0, ge=0),
                   db: Session = Depends(get_db)):
    runs = fc.list_runs(db, dataset_code=dataset_code, kind=kind, limit=limit, offset=offset)
    return {'items': [run_brief(r) for r in runs], 'total': len(runs)}


@router.post('', summary='一键起报（M2）', status_code=201)
def create_forecast(payload: ForecastCreate, db: Session = Depends(get_db)):
    try:
        run = fc.create_forecast(
            db, payload.dataset_id, scheme_id=payload.scheme_id,
            correction_enabled=payload.correction_enabled,
            correction_window=payload.correction_window,
            mode=payload.mode, operator=payload.operator, note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return run_detail(run)


@router.post('/ensemble', summary='集合预报（O3）', status_code=201)
def create_ensemble(payload: EnsembleCreate, db: Session = Depends(get_db)):
    try:
        run = ensemble_svc.create_ensemble(
            db, payload.dataset_id, scheme_id=payload.scheme_id,
            scenario_codes=payload.scenario_codes,
            correction_enabled=payload.correction_enabled,
            correction_window=payload.correction_window,
            max_workers=payload.max_workers,
            operator=payload.operator, note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return run_detail(run)


@router.get('/compare', summary='多场预报过程线对比（M3）')
def compare_forecasts(ids: str = Query(..., description='逗号分隔的预报 ID'),
                      db: Session = Depends(get_db)):
    try:
        run_ids = [int(x) for x in ids.split(',') if x.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail='ids 必须是逗号分隔的整数') from exc
    if not run_ids:
        raise HTTPException(status_code=422, detail='至少选择一个预报')
    runs: List[ForecastRun] = []
    for rid in run_ids:
        try:
            runs.append(fc.get_run(db, rid))
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    if len({r.dataset_id for r in runs}) > 1:
        raise HTTPException(status_code=422, detail='只能对比同一数据集下的预报')

    ds = db.get(Dataset, runs[0].dataset_id)
    observed = [
        {'step': s.step, 'time': s.time.strftime('%Y-%m-%d %H:%M'), 'q_obs': s.q_obs}
        for s in runs[0].steps
    ]
    series = []
    for r in runs:
        label = f'#{r.id} {r.scheme_name} v{r.scheme_version}'
        if r.kind == 'ensemble':
            label += '（集合中位）'
        if r.correction_enabled:
            label += f' · 校正{r.correction_window}段'
        series.append({
            'id': r.id, 'label': label, 'kind': r.kind, 'mode': r.mode,
            'correction_enabled': r.correction_enabled,
            'peak': (r.metrics or {}).get('peak'),
            'level': (r.metrics or {}).get('level'),
            'DC': (r.metrics or {}).get('DC'),
            'steps': [step_dict(s) for s in r.steps],
        })
    return {
        'dataset': {'id': ds.id, 'code': ds.code, 'name': ds.name},
        'thresholds': ds.thresholds,
        'observed': observed,
        'runs': series,
    }


@router.get('/{run_id}', summary='预报详情（M3）')
def get_forecast(run_id: int, db: Session = Depends(get_db)):
    try:
        run = fc.get_run(db, run_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return run_detail(run)


@router.get('/{run_id}/steps', summary='预报过程线')
def get_steps(run_id: int, db: Session = Depends(get_db)):
    try:
        run = fc.get_run(db, run_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {'run_id': run.id, 'items': [step_dict(s) for s in run.steps]}


@router.get('/{run_id}/replay', summary='回放校验（M5）')
def replay(run_id: int, actor: str = Query(default='operator'),
           db: Session = Depends(get_db)):
    try:
        return replay_run(db, run_id, actor=actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post('/{run_id}/replay', summary='回放校验并留痕（M5）')
def replay_post(run_id: int, payload: ReplayRequest, db: Session = Depends(get_db)):
    try:
        return replay_run(db, run_id, actor=payload.actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post('/{run_id}/issue', summary='复核签发预报产品（UC2 值班长签发）')
def issue_forecast(run_id: int, payload: IssueRequest, db: Session = Depends(get_db)):
    try:
        run = issue_svc.issue_run(db, run_id, actor=payload.actor, note=payload.note)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except issue_svc.IssueStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return run_detail(run)


@router.post('/{run_id}/publish', summary='发布预报产品（UC2 未签发不可发布）')
def publish_forecast(run_id: int, payload: PublishRequest, db: Session = Depends(get_db)):
    try:
        run = issue_svc.publish_run(db, run_id, actor=payload.actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except issue_svc.IssueStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return run_detail(run)


@router.get('/{run_id}/product', summary='查看预报产品（UC2 结果+签发人+时间）')
def get_product(run_id: int, db: Session = Depends(get_db)):
    try:
        return issue_svc.build_product(db, run_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except issue_svc.IssueStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get('/{run_id}/error-analysis', summary='复盘误差分析，可导出 CSV（UC3）')
def error_analysis(run_id: int, format: str = Query(default='json', pattern='^(json|csv)$'),
                   db: Session = Depends(get_db)):
    try:
        if format == 'csv':
            content = ea_svc.export_csv(db, run_id)
            return Response(
                content=content, media_type='text/csv; charset=utf-8',
                headers={'Content-Disposition':
                         f'attachment; filename="error_analysis_run{run_id}.csv"'},
            )
        return ea_svc.analyze_run(db, run_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
