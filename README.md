# 岩土工程勘察数据管理系统

岩土工程师、钻探技师和试验员共同管理勘察钻孔数据，记录岩土样品试验结果，核验地层分层后按勘察规范编制报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 项目登记 | `project_register` | 勘察项目 | 项目编号、项目名称、工程地点 |
| 钻孔记录 | `borehole_record` | 钻孔档案 | 钻孔编号、所属项目、钻孔深度 |
| 地层划分 | `stratum_layer` | 地层记录 | 所属钻孔、层序编号、层底深度 |
| 土样采集 | `soil_sample` | 土样档案 | 样品编号、取样钻孔、取样深度 |
| 室内试验 | `lab_test` | 试验记录 | 试验编号、样品编号、试验项目 |
| 原位测试 | `in_situ_test` | 测试记录 | 测试编号、测试钻孔、测试类型 |
| 岩样鉴定 | `rock_sample` | 岩样档案 | 岩样编号、取样钻孔、岩石名称 |
| 水文观测 | `groundwater_obs` | 水文记录 | 钻孔编号、初见水位、稳定水位 |
| 钻探日志 | `drilling_log` | 钻探记录 | 钻孔编号、钻进回次、进尺深度 |
| 测绘布点 | `survey_point` | 测点档案 | 测点编号、所属项目、坐标X |
| 剖面图编绘 | `profile_section` | 剖面资料 | 剖面编号、所属项目、剖面起点 |
| 承载力分析 | `bearing_capacity` | 分析结果 | 分析对象、持力层深度、承载力特征值 |
| 物探测试 | `seismic_survey` | 物探数据 | 测线编号、测试方法、测线长度 |
| 参数统计 | `parameter_stat` | 统计成果 | 统计范围、参数名称、样本数量 |
| 勘察报告 | `survey_report` | 报告编制 | 报告编号、所属项目、报告章节 |
| 质量审查 | `quality_check` | 审查记录 | 审查对象、审查类型、审查标准 |
| 仪器标定 | `equipment_calib` | 标定记录 | 仪器名称、仪器编号、标定日期 |
| 数据归档 | `data_archive` | 归档档案 | 归档对象、归档类型、数据量 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 测试凭据与承载力分析

原位测试与承载力分析之间的凭据关联走专用接口，通用资源路由只负责文本筛选：

- 深度区间统一为**左闭右开 `[下限, 上限)`**，右端点不命中，临界深度不会被相邻区间反复选中。
- 检索同时限定所属项目、测试钻孔和测试类型：同孔号的跨项目记录、同深度的不同试法记录都不会冒充凭据。
- 承载力分析的「提交结果」必须先在凭据面板检索并勾选可用测试；提交后冻结当时采用的记录，之后按原分析编号回取仍是当时依据，不受后续补录和筛选变化影响。
- 操作员「复核本页候选」只对当前回执里的记录生效；之后补录的记录在新回执中显示「新增」，不会被追溯成已复核。
- 同项目、同孔号、同试法、同深度的补录会让原记录失去凭据资格（记录 `被替代编号`），提交拦截信息会给出具体深度、试法和重新查询条件。

专用接口（详见 `backend/app/routers/evidence.py`）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/in_situ_test/evidence/search` | 按项目、孔号、试法和半开深度区间检索，回执含右端点排除清单 |
| POST | `/api/bearing_capacity/{id}/evidence/query` | 分析页发起检索，生成索引回执（含实际引用范围） |
| POST | `/api/bearing_capacity/{id}/evidence/review` | 操作员复核本页候选 |
| GET | `/api/bearing_capacity/{id}/evidence` | 回取凭据；受理前为最新回执，受理后为冻结快照 |

## 测试

```bash
cd backend
.venv/bin/python -m unittest discover -s tests -v
```

领域测试覆盖半开区间、跨项目/异试法排除、补录回执状态、冲突拦截与提交冻结全流程。

