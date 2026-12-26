"""API 请求模型。"""
from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class SchemeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    params: Dict[str, float]
    notes: str = ''
    activate: bool = False


class SchemeUpdate(BaseModel):
    params: Optional[Dict[str, float]] = None
    notes: Optional[str] = None


class ForecastCreate(BaseModel):
    dataset_id: int
    scheme_id: Optional[int] = None
    correction_enabled: bool = False
    correction_window: int = Field(default=8, ge=0, le=200)
    note: str = ''
    operator: str = 'operator'
    mode: str = Field(default='manual', pattern='^(manual|api)$')


class EnsembleCreate(BaseModel):
    dataset_id: int
    scheme_id: Optional[int] = None
    scenario_codes: Optional[List[str]] = None
    correction_enabled: bool = False
    correction_window: int = Field(default=8, ge=0, le=200)
    max_workers: int = Field(default=8, ge=1, le=16)
    note: str = ''
    operator: str = 'operator'


class GoldenIngest(BaseModel):
    codes: Optional[List[str]] = None
    operator: str = 'operator'


class AckRequest(BaseModel):
    actor: str = 'operator'


class ReplayRequest(BaseModel):
    actor: str = 'operator'


class IssueRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=64, description='签发人（值班长）')
    note: str = ''


class PublishRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=64, default='值班长')
