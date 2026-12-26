# 青河流域洪水预报系统（二期）

> 软件工程课程大作业 · 二期交付  
> 一期成果：三水源新安江模型率定与检验；二期在此之上补齐 **数据质控、预报流水线、结果管理、方案版本化、全流程留痕**，完成 **实时校正、预警推送、集合预报、Web 工作台** 四项选做，并覆盖 **UC1–UC5 五个核心用例**，跑通「数据进 → 预报出 → 产品签发 → 发布」全流程。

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
- 15 个集合预报情景（S01–S15，绑定 event2）；
- 1 条数据质量巡检告警：`event1_qc_demo` 入库时即发现 2 处缺测并自动告警值班人员。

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

> 本机开发环境未安装 Docker，运行时验证采用 `uvicorn` 本机启动 + `pytest` 全量测试；`Dockerfile`、`docker-compose.yml` 与 GitHub Actions 的 `docker` 任务（镜像构建 + 容器冒烟）已于 2026-12-26 实际运行通过。

### 运行测试

```bash
python -m pytest -q
# 51 passed
```

测试使用临时 SQLite 库，每个用例独立建库并自动铺设黄金数据，不污染 `data/app.db`。

---

## 2. 演示路径（5 分钟）

| 步骤 | 操作 | 预期结果 |
|---|---|---|
| 1 | 「起报与结果」选择 `event4`，不勾选校正，一键起报 | 洪峰 396.6 m³/s，等级「正常」，DC 0.991；状态为「待签发」 |
| 2 | 该行点「签发」，签发人填 `值班长` | 状态变为「已签发」，生成产品编号 `QY-日期-序号`；此时仍未对外发布 |
| 3 | 点「发布」 | 状态变为「已发布」；预警（若有）对外推送并留痕；「产品」可查看结果 + 签发人 + 时间 |
| 4 | 选择 `event2`，勾选「启用实时校正」，同化窗口 8，一键起报 | 洪峰 919.8，等级「超保证」；校正卡片显示 RMSE 降幅 9.6%、状态更新系数 0.839；预警在签发发布前仅内部留痕 |
| 5 | 同页点「集合预报」（event2） | 15 情景并行，P10–P90 置信带；中位洪峰 926.2，超警概率 80%，超保概率 53% |
| 6 | 选中任一预报，点「导出误差分析」 | 下载逐时段误差分析 CSV（实测、预报、误差、绝对/相对误差） |
| 7 | 在预报表勾选两场，点「对比所选」 | 多条过程线叠加实测流量与警戒/保证线；结果可复现 |
| 8 | 任一预报点「回放」 | 显示输入指纹、参数版本、审计轨迹（含 `forecast.issue` / `forecast.publish`）；校验结论「通过」 |
| 9 | 「预报方案」修改参数或激活历史版本 | 改参自动生成新版本；激活旧版本即回滚到历史参数 |
| 10 | 「数据质控」打开 `event1_qc_demo` | 列出 2 处缺测（空值 / -999）及插值处置，原始值保留 |
| 11 | 「预警中心」 | 洪水预警显示「待签发发布 / 已发布」与确认按钮；下方展示数据质量巡检告警（`event1_qc_demo`），可确认 |
| 12 | 「数据质控」点「立即质控巡检」 | 扫描 3 个数据集；同一批问题不重复告警（幂等） |

---

## 3. 需求覆盖

### 3.1 核心用例（UC1–UC5）

| 编号 | 用例 | 主成功场景 | 验收要点 | 本系统实现 | 验证 |
|---|---|---|---|---|---|
| **UC1** | 制作洪水预报（预报员） | 选方案 → 载入最新状态与雨情 → 计算 → 查看过程线 | 3 min 内出结果 | 一键起报 `POST /api/forecasts`；初始状态取 `events_index.csv`；40 段计算为毫秒级；自绘 SVG 过程线 | `tests/test_m2_m3.py` |
| **UC2** | 签发预报产品（值班长） | 复核 → 签发 → 生成产品 → 推送并留痕 | 未签发不可发布 | `POST /api/forecasts/{id}/issue`、`/publish`、`GET /product`；状态 `pending → issued → published`；未签发调用发布/产品接口返回 409；产品 = 结果 + 签发人 + 时间 + 产品编号；预警仅发布后对外推送 | `tests/test_uc2_issue.py` |
| **UC3** | 历史场次复盘（预报员） | 选场次 → 重算/对比 → 导出误差分析 | 结果可复现 | 回放重算并校验 SHA-256 与洪峰；多场过程线对比；`GET /api/forecasts/{id}/error-analysis?format=json\|csv` 导出逐时段误差分析 | `tests/test_m5_replay.py`、`test_uc3_error_analysis.py` |
| **UC4** | 管理模型与参数（管理员） | 注册版本 → 绑定参数集 → 切换 | 随时可回滚 | 方案 = 模型版本 + 16 参数集；改参自动生成新版本；激活切换全局唯一；旧版本保留、重新激活即回滚；参数范围校验 | `tests/test_m4_schemes.py` |
| **UC5** | 数据质量巡检（系统自动） | 定时质控 → 缺测/异常 → 告警值班群 | 异常 5 min 内告警 | 入库即时四类检查并立即告警（秒级，满足 5 min 内）；APScheduler 每 5 分钟定时巡检；控制台 + 可选 Webhook；同批问题按 signature 去重；告警可确认闭环 | `tests/test_m1_ingest.py`、`test_uc5_qc_patrol.py` |

### 3.2 必做与选做

| 编号 | 要求 | 实现 | 验证 |
|---|---|---|---|
| **M1** | 数据入库与质控：数据包入库，缺测/异常标记 | CSV 上传或黄金数据一键导入；缺测（空值/-999）、负值、越界、乱序四类检查；缺测/负值线性插值并留痕，原始值保存于 `raw`；入库即触发 UC5 质量告警 | `tests/test_m1_ingest.py` |
| **M2** | 预报流水线：一键/定时起报，调用模型，产出过程线 | `POST /api/forecasts`；APScheduler 每日 06:00；可「立即执行」；每段结果落 `run_steps`；起报后状态为待签发 | `tests/test_m2_m3.py` |
| **M3** | 结果管理：列表查询、过程线对比、叠加实测 | 列表/详情/过程线接口；`/compare` 多场叠加实测与阈值；误差分析导出；Web 自绘 SVG | `test_m2_m3.py`、`test_uc3_error_analysis.py`、浏览器验收 |
| **M4** | 方案管理：参数集版本化、增删与切换 | 同名方案版本递增；修改参数自动生成新版本；激活切换；被引用禁止删除；参数范围校验 | `tests/test_m4_schemes.py` |
| **M5** | 留痕：每次预报可回放（输入快照+版本+操作记录） | 运行快照含 40 段输入、参数版本、阈值、引擎信息与 SHA-256 指纹；回放重算校验哈希与洪峰；审计日志覆盖所有写操作（含签发/发布/告警发布/质控巡检/确认） | `tests/test_m5_replay.py`、`test_uc2_issue.py` |
| **O1** | 实时校正：用实测流量滚动修正状态 | 同化窗口内累计实测/模拟比值，起报时刻按比例更新三水源出流状态；记录更新系数与前后精度对比 | `tests/test_o1_o2.py` |
| **O2** | 预警推送：超警自动判别 + 消息通知 | 按警戒 500 / 保证 900 m³/s 判别；集合预报按超保概率定级；控制台日志 + 可选 Webhook（签发发布后对外推送）；确认闭环 | `test_o1_o2.py`、`test_uc2_issue.py` |
| **O3** | 集合预报：多情景并行 + 置信区间 | 15 个降雨缩放/时移情景线程池并行；输出 P10/P50/P90 区间、成员洪峰、超警/超保概率 | `tests/test_o3_ensemble.py` |
| **O4** | Web 界面：预报工作台 | 单页工作台：概览、数据质控、方案、起报与结果、预警；含签发/发布/产品弹窗、误差导出、质控巡检告警；无外部 CDN 依赖 | `tests/test_o4_web.py`、浏览器验收 |

---

## 4. 架构

```
┌──────────────────────────── Web 工作台（web/） ────────────────────────────┐
│  原生 HTML/CSS/JS · 自绘 SVG 过程线 · 无构建依赖                            │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │ REST / JSON
┌───────────────────────────────▼────────────────────────────────────────────┐
│ FastAPI（app/）                                                             │
│  routers: datasets · schemes · forecasts · alerts · qc_alerts · scenarios · system │
│  services: ingest · forecast · ensemble · replay · alerts · qc · issue ·    │
│            error_analysis · scheduler · bootstrap · schemes · audit          │
└──────────────┬───────────────────────────────┬─────────────────────────────┘
               │ SQLAlchemy 2.x                │ 适配层调用
┌──────────────▼──────────────┐   ┌────────────▼─────────────────────────────┐
│ SQLite（data/app.db）       │   │ core/adapter.py                          │
│ datasets / observations     │   │ 参数校验 · 状态初始化 · 逐时段驱动 ·      │
│ param_sets / scenarios      │   │ 实时校正 · 集合统计 · 指标标准化          │
│ forecast_runs / run_steps   │   └────────────┬─────────────────────────────┘
│ alerts / qc_alerts / audit_logs │           │ 原样复用
└─────────────────────────────┘   ┌────────────▼─────────────────────────────┐
                                  │ core/xaj（一期内核）                      │
                                  │ engine · parameters · metrics · data      │
                                  │ ensemble                                  │
                                  └───────────────────────────────────────────┘
```

### 数据库表

| 表 | 用途 |
|---|---|
| `datasets` | 场次元信息、初始状态、阈值、质控摘要 |
| `observations` | 时段观测（修补值 + 原始值 + 问题清单） |
| `param_sets` | 参数方案，`(name, version)` 唯一，`is_active` 标记当前方案 |
| `scenarios` | 集合情景，绑定基准场次数据集 |
| `forecast_runs` | 预报运行，含快照、输入指纹、指标、签发/发布状态与签发人/时间 |
| `run_steps` | 逐时段 P/EM/预报/校正/实测/区间 |
| `alerts` | 洪水预警：等级、洪峰、概率、投递与发布状态、确认状态 |
| `qc_alerts` | 数据质量巡检告警：问题统计、来源、通知通道、确认状态 |
| `audit_logs` | 操作留痕（谁、何时、对什么、做了什么） |

---

## 5. API 摘要

完整规范见 [docs/openapi.json](docs/openapi.json) 或运行后的 `/docs`。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/system/info` | 系统概览（计数、当前方案、阈值、调度器） |
| GET/POST | `/api/datasets` | 数据集列表 / 上传 CSV 入库（入库即质控并触发告警） |
| POST | `/api/datasets/ingest-golden` | 导入黄金数据集 |
| GET | `/api/datasets/{id}` | 详情（`flagged_only=true` 只看问题时段） |
| DELETE | `/api/datasets/{id}` | 删除（有预报引用时 409） |
| GET/POST | `/api/schemes` | 方案列表 / 新建 |
| PUT | `/api/schemes/{id}` | 修改参数（生成新版本） |
| POST | `/api/schemes/{id}/activate` | 切换当前方案（激活旧版本即回滚） |
| DELETE | `/api/schemes/{id}` | 删除（被引用时 409） |
| GET/POST | `/api/forecasts` | 预报列表 / 一键起报 |
| POST | `/api/forecasts/ensemble` | 集合预报 |
| GET | `/api/forecasts/compare?ids=` | 多场过程线对比（含实测） |
| GET | `/api/forecasts/{id}` | 预报详情与逐段结果 |
| GET/POST | `/api/forecasts/{id}/replay` | 回放校验（GET 不额外留痕，POST 留痕） |
| POST | `/api/forecasts/{id}/issue` | UC2 复核签发（签发人、时间、产品编号） |
| POST | `/api/forecasts/{id}/publish` | UC2 发布（未签发返回 409；发布预警并留痕） |
| GET | `/api/forecasts/{id}/product` | UC2 查看预报产品（未签发返回 409） |
| GET | `/api/forecasts/{id}/error-analysis` | UC3 误差分析（`format=json\|csv`，CSV 带 BOM 可直接用 Excel 打开） |
| GET | `/api/alerts` | 洪水预警列表 |
| POST | `/api/alerts/{id}/ack` | 确认预警 |
| GET | `/api/qc-alerts` | UC5 数据质量告警列表 |
| POST | `/api/qc-alerts/{id}/ack` | 确认数据质量告警 |
| GET | `/api/scenarios?dataset_id=` | 数据集的集合情景 |
| GET | `/api/audit-logs` | 审计日志 |
| GET | `/api/system/scheduler` | 调度器状态与下次执行时间（含质控巡检 `qc_patrol`） |
| POST | `/api/system/scheduler/run-now` | 立即执行一次定时起报 |
| GET | `/api/system/qc-patrol` | UC5 质控巡检状态 |
| POST | `/api/system/qc-patrol/run-now` | 立即执行一次质控巡检 |

---

## 6. 配置项

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `QY_DATABASE_URL` | `sqlite:///<repo>/data/app.db` | 数据库连接串 |
| `QY_FIXTURES_DIR` | `<repo>/fixtures/golden` | 黄金数据目录 |
| `QY_AUTO_SEED` | `1` | 首次启动铺设黄金数据与方案 |
| `QY_SCHEDULER_ENABLED` | `1` | 是否启用定时起报与质控巡检 |
| `QY_SCHEDULER_HOUR` / `QY_SCHEDULER_MINUTE` | `6` / `0` | 每日起报时刻（Asia/Shanghai） |
| `QY_AUTO_DATASET` | `event2` | 定时起报使用的数据集 |
| `QY_AUTO_SCHEME` | `一期率定方案` | 无激活方案时的兜底方案 |
| `QY_AUTO_CORRECTION_WINDOW` | `8` | 定时起报的同化窗口（段） |
| `QY_QC_PATROL_ENABLED` | `1` | 是否启用定时质控巡检（UC5） |
| `QY_QC_PATROL_MINUTES` | `5` | 质控巡检间隔（分钟） |
| `QY_WEBHOOK_URL` | 空 | 预警/质控告警 Webhook 地址；为空仅写控制台 |

---

## 7. 目录结构

```
qy-flood/
├── app/
│   ├── main.py                 # 应用入口、生命周期、静态挂载
│   ├── config.py               # 环境变量配置
│   ├── schemas.py              # Pydantic 请求模型
│   ├── serializers.py          # ORM → API 字典
│   ├── routers/                # datasets/schemes/forecasts/alerts/qc_alerts/scenarios/system
│   └── services/               # ingest/forecast/ensemble/replay/alerts/qc/issue/error_analysis/scheduler/bootstrap/schemes/audit
├── core/
│   ├── adapter.py              # 二期适配层（校验、驱动、校正、集合统计）
│   └── xaj/                    # 一期内核（原样复制）
├── db/                         # SQLAlchemy 模型与会话
├── web/                        # 单页工作台（index.html / app.js / style.css）
├── fixtures/
│   ├── golden/                 # 黄金数据集（event2/event4/质控样例 + 索引 + 阈值 + 情景 + 率定参数）
│   └── expected/               # 基线期望值
├── tests/                      # pytest（51 项）
├── docs/                       # 总结报告、SRS、OpenAPI、运维手册、测试报告
├── Dockerfile · docker-compose.yml · .dockerignore
├── .github/workflows/ci.yml
├── requirements.txt · pytest.ini
└── README.md
```

---

## 8. 关键设计说明

- **一期内核零改动**：`core/xaj` 仅复制所需模块（engine/parameters/metrics/data/ensemble），`calibration.py` 等率定脚本仍保留在一期仓库，避免引入 scipy 运行依赖；适配层与 `engine.simulate` 最大差 0.0。
- **签发才能发布（UC2）**：预报运行有 `pending / issued / published` 三态。起报即生成预警记录但 `published=false`，仅内部留痕；值班长复核签发后生成产品编号与产品（结果 + 签发人 + 时间），发布时才推送 Webhook 并写入 `alert.publish`、`forecast.publish` 审计。未签发调用发布/产品接口一律返回 409 并记录 `forecast.publish.rejected`。
- **数据质量巡检（UC5）**：入库质控完成后立即检查并告警（秒级，满足“异常 5 min 内告警”）；APScheduler 每 5 分钟巡检全部数据集；同一数据集同一批问题按 signature 去重，避免重复打扰；告警支持确认闭环并留痕。
- **误差分析导出（UC3）**：`/error-analysis` 输出逐时段实测、预报、误差、绝对误差、相对误差与汇总指标（RMSE/MAE/均值偏差/最大误差/峰现），CSV 带 UTF-8 BOM 便于 Excel 直接打开。
- **校正为何只在起报时刻更新一次**：逐时段按比例缩放线性水库状态会在模型存在结构性偏差时不断累积（实测中曾使洪峰从 926 降到 334），因此改为在滚动同化窗口末段估计一次比例因子，起报时固化状态；event2 上 RMSE 降低 9.6%，且不会破坏后续过程线。
- **快照可复核**：快照保存输入序列、参数版本、阈值与引擎参数，回放时重算并比对 SHA-256 指纹与洪峰，能够发现输入被篡改。
- **预警与集合联动**：单场按洪峰定级；集合按「至少一半情景超警」触发，并以超保概率决定「超警戒 / 超保证」，避免单情景极值误导。
- **离线可用**：前端不依赖 ECharts/CDN，过程线由自绘 SVG 生成，容器内无需外网。

---

## 9. 已知限制

- 系统定位为教学演示，未接入用户认证与权限体系；签发人由操作者填写并留痕，生产部署需在反向代理层补充鉴权与身份校验。
- 单流域、单出口断面；多流域扩展需为数据集增加流域维度。
- 实时校正采用同化窗口末段平均比值，窗口过长会在涨洪段引入偏差，建议 6–8 段（36–48 h）。
- 数据质量巡检与入库告警共用控制台 / Webhook 通道，未接入短信网关或企业 IM。
- 本机开发环境无 Docker，镜像构建与容器冒烟由 GitHub Actions 的 `docker` 任务实际执行通过，未在本机重复执行。
