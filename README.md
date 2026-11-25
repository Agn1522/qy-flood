# 青河流域洪水预报系统（二期）

> 软件工程课程大作业 · 二期交付  
> 一期成果：三水源新安江模型率定与检验；二期在此之上补齐 **数据质控、预报流水线、结果管理、方案版本化、全流程留痕**，并完成 **实时校正、预警推送、集合预报、Web 工作台** 四项选做。

系统以 **FastAPI + SQLAlchemy + SQLite** 实现，模型内核沿用一期 `code/xaj`（原样复制，不改算法），由 `core/adapter.py` 适配成服务接口。前端为无构建依赖的单页工作台（原生 HTML/CSS/JS + 自绘 SVG 过程线），离线可用。

---

## 1. 快速开始

### 方式一：Docker Compose（一条命令）

```bash
docker compose up --build
```

启动后访问 <http://localhost:8000>。首次启动自动建表，并铺设：

- 3 个黄金数据集：`event2`（率定场，洪峰 853.1）、`event4`（检验场，洪峰 403.0）、`event1_qc_demo`（含 2 处缺测的质控样例）；
- 2 套参数方案：`一期率定方案`（当前激活，来源一期差分进化率定）、`数据包初值方案`；
- 15 个集合预报情景（S01–S15，绑定 event2）。

数据持久化在命名卷 `qy-data`，删除容器不丢数据。

### 方式二：本机运行

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # Linux/macOS
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

打开 <http://127.0.0.1:8000>，API 文档见 <http://127.0.0.1:8000/docs>。

> 本机开发环境未安装 Docker，因此本次交付的运行时验证采用 `uvicorn` 本机启动 + `pytest` 全量测试；`Dockerfile` / `docker-compose.yml` 与 CI 中的镜像构建任务为静态交付，可在具备 Docker 的机器上直接执行。

### 运行测试

```bash
python -m pytest -q
# 39 passed
```

测试使用临时 SQLite 库，每个用例独立建库并自动铺设黄金数据，不污染 `data/app.db`。

---

## 2. 演示路径（5 分钟）

| 步骤 | 操作 | 预期结果 |
|---|---|---|
| 1 | 「起报与结果」选择 `event4`，不勾选校正，一键起报 | 洪峰 396.6 m³/s，等级「正常」，DC 0.991 |
| 2 | 选择 `event2`，勾选「启用实时校正」，同化窗口 8，一键起报 | 洪峰约 919.8，等级「超保证」；校正卡片显示 RMSE 降幅约 9.6%、状态更新系数 0.839 |
| 3 | 同页点「集合预报」（event2） | 15 情景并行，P10–P90 置信带；中位洪峰 926.2，超警概率 80%，超保概率 53% |
| 4 | 「预警中心」确认预警 | 预警状态变为「已确认」，留痕写入审计日志 |
| 5 | 在预报表勾选两场，点「对比所选」 | 多条过程线叠加实测流量与警戒/保证线 |
| 6 | 任一预报点「回放」 | 显示输入指纹、参数版本、审计轨迹；校验结论「通过」 |
| 7 | 「预报方案」新建/改参数 | 同名方案自动生成 v2，可一键切换激活 |
| 8 | 「数据质控」打开 `event1_qc_demo` | 列出 2 处缺测（空值 / -999）及插值处置，原始值保留 |
| 9 | 页头「立即执行定时起报」 | 以 `mode=scheduled` 生成一条 event2 预报 |

---

## 3. 需求覆盖

| 编号 | 要求 | 实现 | 验证 |
|---|---|---|---|
| **M1** | 数据入库与质控：数据包入库，缺测/异常标记 | CSV 上传或黄金数据一键导入；缺测（空值/-999）、负值、越界、乱序四类检查；缺测/负值线性插值并留痕，原始值保存于 `raw` | `tests/test_m1_ingest.py` |
| **M2** | 预报流水线：一键/定时起报，调用模型，产出过程线 | `POST /api/forecasts`；APScheduler 每日 06:00；可「立即执行」；每段结果落 `run_steps` | `tests/test_m2_m3.py` |
| **M3** | 结果管理：列表查询、过程线对比、叠加实测 | 列表/详情/过程线接口；`/compare` 多场叠加实测与阈值；Web 自绘 SVG | `test_m2_m3.py`、浏览器验收 |
| **M4** | 方案管理：参数集版本化、增删与切换 | 同名方案版本递增；修改参数自动生成新版本；激活切换；被引用禁止删除；参数范围校验 | `tests/test_m4_schemes.py` |
| **M5** | 留痕：每次预报可回放（输入快照+版本+操作记录） | 运行快照含 40 段输入、参数版本、阈值、引擎信息与 SHA-256 指纹；回放重算校验哈希与洪峰；审计日志覆盖所有写操作 | `tests/test_m5_replay.py` |
| **O1** | 实时校正：用实测流量滚动修正状态 | 同化窗口内累计实测/模拟比值，起报时刻按比例更新三水源出流状态；记录更新系数与前后精度对比 | `tests/test_o1_o2.py` |
| **O2** | 预警推送：超警自动判别 + 消息通知 | 按警戒 500 / 保证 900 m³/s 判别；集合预报按超保概率定级；控制台日志 + 可选 Webhook；确认闭环 | `test_o1_o2.py` |
| **O3** | 集合预报：多情景并行 + 置信区间 | 15 个降雨缩放/时移情景线程池并行；输出 P10/P50/P90 区间、成员洪峰、超警/超保概率 | `tests/test_o3_ensemble.py` |
| **O4** | Web 界面：预报工作台 | 单页工作台：概览、数据质控、方案、起报与结果、预警；无外部 CDN 依赖 | `tests/test_o4_web.py`、浏览器验收 |

---

## 4. 架构

```
┌──────────────────────────── Web 工作台（web/） ────────────────────────────┐
│  原生 HTML/CSS/JS · 自绘 SVG 过程线 · 无构建依赖                            │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │ REST / JSON
┌───────────────────────────────▼────────────────────────────────────────────┐
│ FastAPI（app/）                                                             │
│  routers: datasets · schemes · forecasts · alerts · scenarios · system     │
│  services: ingest · forecast · ensemble · replay · alerts · scheduler       │
│            bootstrap · schemes · audit                                      │
└──────────────┬───────────────────────────────┬─────────────────────────────┘
               │ SQLAlchemy 2.x                │ 适配层调用
┌──────────────▼──────────────┐   ┌────────────▼─────────────────────────────┐
│ SQLite（data/app.db）       │   │ core/adapter.py                          │
│ datasets / observations     │   │ 参数校验 · 状态初始化 · 逐时段驱动 ·      │
│ param_sets / scenarios      │   │ 实时校正 · 集合统计 · 指标标准化          │
│ forecast_runs / run_steps   │   └────────────┬─────────────────────────────┘
│ alerts / audit_logs         │                │ 原样复用
└─────────────────────────────┘   ┌────────────▼─────────────────────────────┐
                                  │ core/xaj（一期内核）                      │
                                  │ engine · parameters · metrics · data      │
                                  │ ensemble                                  │
                                  └──────────────────────────────────────────┘
```

### 数据库表

| 表 | 用途 |
|---|---|
| `datasets` | 场次元信息、初始状态、阈值、质控摘要 |
| `observations` | 时段观测（修补值 + 原始值 + 问题清单） |
| `param_sets` | 参数方案，`(name, version)` 唯一，`is_active` 标记当前方案 |
| `scenarios` | 集合情景，绑定基准场次数据集 |
| `forecast_runs` | 预报运行，含快照、输入指纹、指标、模式、操作人 |
| `run_steps` | 逐时段 P/EM/预报/校正/实测/区间 |
| `alerts` | 预警等级、洪峰、概率、投递与确认状态 |
| `audit_logs` | 操作留痕（谁、何时、对什么、做了什么） |

---

## 5. API 摘要

完整规范见 [docs/openapi.json](docs/openapi.json) 或运行后的 `/docs`。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/system/info` | 系统概览（计数、当前方案、阈值、调度器） |
| GET/POST | `/api/datasets` | 数据集列表 / 上传 CSV 入库 |
| POST | `/api/datasets/ingest-golden` | 导入黄金数据集 |
| GET | `/api/datasets/{id}` | 详情（`flagged_only=true` 只看问题时段） |
| DELETE | `/api/datasets/{id}` | 删除（有预报引用时 409） |
| GET/POST | `/api/schemes` | 方案列表 / 新建 |
| PUT | `/api/schemes/{id}` | 修改参数（生成新版本） |
| POST | `/api/schemes/{id}/activate` | 切换当前方案 |
| DELETE | `/api/schemes/{id}` | 删除（被引用时 409） |
| GET/POST | `/api/forecasts` | 预报列表 / 一键起报 |
| POST | `/api/forecasts/ensemble` | 集合预报 |
| GET | `/api/forecasts/compare?ids=` | 多场过程线对比（含实测） |
| GET | `/api/forecasts/{id}` | 预报详情与逐段结果 |
| GET/POST | `/api/forecasts/{id}/replay` | 回放校验（GET 不额外留痕，POST 留痕） |
| GET | `/api/alerts` | 预警列表 |
| POST | `/api/alerts/{id}/ack` | 确认预警 |
| GET | `/api/scenarios?dataset_id=` | 数据集的集合情景 |
| GET | `/api/audit-logs` | 审计日志 |
| GET | `/api/system/scheduler` | 调度器状态与下次执行时间 |
| POST | `/api/system/scheduler/run-now` | 立即执行一次定时起报 |

---

## 6. 配置项

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `QY_DATABASE_URL` | `sqlite:///<repo>/data/app.db` | 数据库连接串 |
| `QY_FIXTURES_DIR` | `<repo>/fixtures/golden` | 黄金数据目录 |
| `QY_AUTO_SEED` | `1` | 首次启动铺设黄金数据与方案 |
| `QY_SCHEDULER_ENABLED` | `1` | 是否启用定时起报 |
| `QY_SCHEDULER_HOUR` / `QY_SCHEDULER_MINUTE` | `6` / `0` | 每日起报时刻（Asia/Shanghai） |
| `QY_AUTO_DATASET` | `event2` | 定时起报使用的数据集 |
| `QY_AUTO_SCHEME` | `一期率定方案` | 无激活方案时的兜底方案 |
| `QY_AUTO_CORRECTION_WINDOW` | `8` | 定时起报的同化窗口（段） |
| `QY_WEBHOOK_URL` | 空 | 预警 Webhook 地址；为空仅写控制台 |

---

## 7. 目录结构

```
qy-flood/
├── app/
│   ├── main.py                 # 应用入口、生命周期、静态挂载
│   ├── config.py               # 环境变量配置
│   ├── schemas.py              # Pydantic 请求模型
│   ├── serializers.py          # ORM → API 字典
│   ├── routers/                # datasets/schemes/forecasts/alerts/scenarios/system
│   └── services/               # ingest/forecast/ensemble/replay/alerts/scheduler/bootstrap/audit
├── core/
│   ├── adapter.py              # 二期适配层（校验、驱动、校正、集合统计）
│   └── xaj/                    # 一期内核（原样复制）
├── db/                         # SQLAlchemy 模型与会话
├── web/                        # 单页工作台（index.html / app.js / style.css）
├── fixtures/
│   ├── golden/                 # 黄金数据集（event2/event4/质控样例 + 索引 + 阈值 + 情景 + 率定参数）
│   └── expected/               # 基线期望值
├── tests/                      # pytest（39 项）
├── docs/                       # SRS、OpenAPI、运维手册、测试报告
├── Dockerfile · docker-compose.yml · .dockerignore
├── .github/workflows/ci.yml
├── requirements.txt · pytest.ini
└── README.md
```

---

## 8. 关键设计说明

- **一期内核零改动**：`core/xaj` 仅复制所需模块（engine/parameters/metrics/data/ensemble），`calibration.py` 等率定脚本仍保留在一期仓库，避免引入 scipy 运行依赖。
- **校正为何只在起报时刻更新一次**：逐时段按比例缩放线性水库状态会在模型存在结构性偏差时不断累积（实测中曾使洪峰从 926 降到 334），因此改为在滚动同化窗口末段估计一次比例因子，起报时固化状态；event2 上 RMSE 降低 9.6%，且不会破坏后续过程线。
- **快照可复核**：快照保存输入序列、参数版本、阈值与引擎参数，回放时重算并比对 SHA-256 指纹与洪峰，能够发现输入被篡改。
- **预警与集合联动**：单场按洪峰定级；集合按「至少一半情景超警」触发，并以超保概率决定「超警戒 / 超保证」，避免单情景极值误导。
- **离线可用**：前端不依赖 ECharts/CDN，过程线由自绘 SVG 生成，容器内无需外网。

---

## 9. 已知限制

- 系统定位为教学演示，未接入用户认证与权限体系；生产部署需在反向代理层补充鉴权。
- 单流域、单出口断面；多流域扩展需为数据集增加流域维度。
- 实时校正采用同化窗口末段平均比值，窗口过长会在涨洪段引入偏差，建议 6–8 段（36–48 h）。
- Docker 镜像构建未在本机执行（环境无 Docker），已提供 CI 构建任务与健康检查。
