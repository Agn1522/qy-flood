"""首次启动铺设黄金数据集与参数方案，保证开箱即用。"""
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.services.audit import log_action
from app.services.ingest import ingest_file
from app.services.loader import list_golden_events, load_params_file, load_scenarios
from app.services.schemes import activate_scheme, create_scheme
from core.xaj.parameters import INITIAL
from db.models import Dataset, ParamSet, Scenario

logger = logging.getLogger('qy.bootstrap')


def seed_if_empty(db: Session) -> dict:
    """幂等初始化：仅在库为空时写入，返回本次新建的对象计数。"""
    created = {'schemes': 0, 'datasets': 0, 'scenarios': 0}
    if not config.AUTO_SEED:
        return created

    if (db.scalar(select(func.count(ParamSet.id))) or 0) == 0:
        create_scheme(db, '数据包初值方案', INITIAL,
                      notes='数据包 params_initial.csv 初值，仅作对照',
                      source='data_package', actor='system', activate=False)
        calibrated = create_scheme(db, '一期率定方案', load_params_file(),
                                   notes='一期差分进化率定结果（event1-3 率定，event4 检验）',
                                   source='phase1_calibration', actor='system',
                                   activate=False)
        activate_scheme(db, calibrated.id, actor='system')
        created['schemes'] = 2

    if (db.scalar(select(func.count(Dataset.id))) or 0) == 0:
        for item in list_golden_events():
            ingest_file(db, item['file'], code=item['code'], name=item['name'],
                        notes='黄金数据集（一期数据包拷贝）', actor='system', commit=False)
            created['datasets'] += 1

    if (db.scalar(select(func.count(Scenario.id))) or 0) == 0:
        datasets = {d.code: d for d in db.scalars(select(Dataset))}
        for sc in load_scenarios():
            ds = datasets.get(sc['base_event'])
            if ds is None:
                continue
            db.add(Scenario(dataset_id=ds.id, code=sc['code'],
                            base_event=sc['base_event'], scale=sc['scale'],
                            shift=sc['shift'], note=sc['note']))
            created['scenarios'] += 1

    if any(created.values()):
        log_action(db, 'system', 'system.bootstrap', 'system', 'startup', created,
                   commit=False)
        logger.info('初始化完成: %s', created)
    db.commit()
    return created
