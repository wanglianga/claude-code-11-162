# 宏基建设 · 差旅借款与报销系统（虚构教学演示）

建设企业差旅借款与报销全栈应用：**React + TypeScript** 四角色界面（员工 / 直属经理 / 财务复核 / 出纳，另含管理员），
**FastAPI** 处理申请与结算，**SQLite** 以**整数分**记账，内置虚构公司政策、10 名人员与本地收付款模拟。
不访问真实税务、银行或 OCR 服务。

> 核心业务立场：员工出差前领了借款、回来上传票据，**并不意味着公司还要再付一遍票据金额**；
> 私人延住不能因为和公务写在同一张票上就全额报销。系统把「原票总额、公务范围、私人负担、财务认定、借款到账、结算净额」全部作为独立事实保留并可从台账复算。

---

## 一、本实现选择的结算组织协议：**净额结清（net-offset）**

题目允许两种协议，本项目**只实现净额方式**（`app/policy.py` 中 `settlement_protocol = "net_offset"`）：

- 一份报销单的全部费用行经财务逐行核定到终态（approved / rejected / denied）后，生成**唯一一张结算单**；
- 设核定可报合计 **E**、该行程**已实际到账**借款余额 **L**：
  - `offset = min(E, L)`（合规费用抵已到账借款，写轧差分录）；
  - 若 **E > L**：只生成**一笔 `E−L` 的净额付款**指令，出纳执行后到账；
  - 若 **L > E**：建立 **`L−E` 员工应还差额**，不发负数付款；员工还款经出纳查询渠道确认到账后才清偿；
  - `E = L`：无资金划转。
- 借款申请、借款批准、放款、逐行核定、退回补证、真实还款、事后追偿、最终关单**全部不删除、可审计**。

### 标准演算案例（种子数据，台账可复算）

同一已到账借款 **500 元**（林晓，`LN-2026-1101-500`，2026-11-09 到账）：

| 事实 | 金额 | 时间 | 说明 |
| --- | ---: | --- | --- |
| 旅店原票 `HOTEL-XA-FOLIO-088`（4 晚 × 200） | 800.00 | 11-15 登记 | 结构化逐晚明细；第 4 晚 `scope_hint=private_extension` |
| 费用行 A（酒店）员工拆分 | 公务 600 / 私人 200 | — | 经理批准公务仅 3 晚 |
| **A 财务核准（第 0 日）** | **认定 600.00** | 2026-11-16 09:30 | 原票 800 与个人负担 200 均保留，未按上传总额认定 |
| 费用行 B（出租车票，票面缺日期） | 200.00 | 11-16 10:05 被退回 | 缺服务期间依据 → 补证（网约车行程单），**沿用原行/原票** |
| **B 补证后核准（第 3 日）** | **认定 200.00** | 2026-11-19 14:00 | `return_count=1` |
| 结算：E=800，L=500，offset=500 | 轧差 500 | 11-19 14:05 | 借 应付员工 500 / 贷 借款应收 500 |
| **净额付款（第 3 日一笔）** | **付 300.00** | 2026-11-19 15:10 到账 | `PAY-2026-1101-NET` |

净流向员工 = 借款 +500（早前）+ 净额 +300 = **800**，对应其 800 公务费用（另自担私人延住 200）。
对照题目给出的「先付方式」：第 0 日付 A 600、第 3 日付 B 200、员工还 500，共 **3 笔**转账且三日内借款未清暴露更大；
两种方式员工净流向均为 300（相对借款+报销的总口径），但净额方式转账次数最少、无「同时持借款和报销款」的未清暴露。前端「工作台」与「演示剧本中心」均展示该从事实算出的台账。

### 其余必演场景（均有种子基线 + 可一键真实执行的剧本动作）

1. **私人延住**：上述 800→600/私 200；缺期间依据的 B 行走补证。
2. **别人代付**：孙鹏渭南工作餐 350 元由同事**吴迪**代付（`payer_type=third_party, payer_name=吴迪`），财务据实认定，报销款仍付报销人并保留代付事实（`RB-2026-1202-WN`，借款 300 → 净额 50）。
3. **经理更换**：何静直属经理周建国 → 李海涛（`org_changes` 留痕），更换后李海涛批准其咸阳待办行程 `TRIP-2026-1206-XY`；周建国本人的巡检行程 `TRIP-2026-1207-GR` 自批被接口 **403 `self_approval_blocked`**。
4. **两单争同票**：`HOTEL-XA-FOLIO-088` 已被 `RB-2026-1101-XA` 有效占用（数据库部分唯一索引 + 服务层判定双保险），另一单认领返回 **409 `receipt_occupied`** 并指出原单；退回补证不新建票。
5. **还款回执丢失**：何静 `RB-2026-1203-BJ` E=260 < L=400 → 应还差额 140；还款单 `PAY-REP-BJ03` 回执 `BANK-RCPT-20261205-7781` 渠道查询为 **unknown**（种子预置一次查询），借款未清仍为 140；在途时重复发起被 **409 `repayment_in_flight`**；出纳对**原单**再次查询 → 模拟渠道补录到账，余额归零、结算 completed、方可关单。
6. **已付费用被后证据否认**：郑凯铜川已关单案例 `RB-2026-1120-TC`（借款 600、净额付 200），协查证据否认酒店 500 行 → 财务开**追偿调整** `ADJ-*` 并追加「借 RECOVERY_RECV / 贷 TRAVEL_EXPENSE」冲回分录；关单闸门拦截；员工偿还 500 到账后重新关单；**原两笔真实转账与全部分录原样保留**。
7. **电子文件改名**：相同文件内容哈希、不同文件名重复登记 → 命中去重返回同一票据，仅追加文件名别名（前端「票据库」与剧本 `file-rename` 可验）。

### 关单闸门

`POST /api/finance/reports/{id}/close` 仅在以下全部满足时成功（`serializers.closure_status` 实时计算 blockers）：

- 至少一条费用行，且无 draft/submitted/returned 行；
- 已生成结算单：净额付款已 succeeded（如有）、应还差额已全额到账（如有）；
- 该报销单下所有追偿调整均 `repaid`。

---

## 二、技术栈与目录

- **前端**：React 18 + TypeScript（strict）+ React Router 6 + Vite 5；无重型 UI 库，自定义设计系统（`src/styles.css`）。
- **后端**：FastAPI + Pydantic v2 + 标准库 `sqlite3`（每请求连接、WAL、外键开）；密码 PBKDF2-HMAC-SHA256；随机令牌会话。
- **金额**：所有金额列与 API 字段为 `*_cents: INTEGER`（人民币分）；前端元输入经 `yuanToCents` 精确换算，展示用 `fmtMoney`。
- **台账**：`ledger_entries` 复式分录（每组事件借贷平衡，启动/验证均校验试算平衡）；余额全部由分录与收付款单实时汇总，不存冗余余额。
- **本地模拟**：`payment_orders.sim_script`（normal / unknown_then_ok / unknown_always / fail）驱动虚构渠道；无任何外部网络调用。

```
/workspace/162
├── Dockerfile                  # 多阶段：node 构建前端 → python-slim 跑 FastAPI 并托管 dist
├── docker-compose.yml           # 一键启动 + 持久化卷 /data + healthcheck
├── .dockerignore / .gitignore
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── scripts/verify_e2e.py   # 129 项端到端断言（TestClient + 全新临时库 + 真实种子）
│   └── app/
│       ├── main.py              # 路由、异常处理、CORS、 lifespan 建库播种、SPA 托管
│       ├── db.py                # SQLite schema（含票据占用部分唯一索引）
│       ├── money.py security.py timeutil.py errors.py deps.py scope.py
│       ├── ledger.py audit.py serializers.py schemas.py
│       ├── services.py          # 全部领域规则与状态机（净额结算协议核心）
│       ├── policy.py           # 虚构公司/政策/账号/结构化票据样例
│       ├── seed.py              # 标准演示数据（历史时间戳，第0日/第3日可复算）
│       ├── demo_actions.py       # 七大剧本一键动作（真实调用领域服务）
│       └── routers/             # auth meta trips receipts reports loans finance cashier admin ledger
└── frontend/
    ├── package.json vite.config.ts tsconfig.json index.html
    └── src/ (main.tsx App.tsx api.ts auth.tsx hooks.ts types.ts styles.css
             components/ui.tsx  pages/ 12 个页面)
```

---

## 三、本地启动

### 方式 A：Docker Compose 一键启动（推荐交付方式）

```bash
cd /workspace/162
docker compose up --build
# 浏览器打开 http://localhost:8000
# 首次启动自动建表并播种；SQLite 数据持久化在卷 hj-travel-data:/data/app.db
```

> 本交付环境容器内**没有 docker CLI/守护进程**，因此 Docker 镜像未在该环境实际构建；
> Dockerfile/Compose 按标准多阶段构建编写，依赖源已在文件内固定为 npmmirror / 清华 pip 镜像。
> 应用本身已在本机用预装运行时完整验证（见第五节）。

### 方式 B：本地开发（后端 + 前端热更新）

运行时按题目约定使用预装版本：Python `/opt/python-3.12/bin/python3`（3.12.10）、Node `/opt/node-22/bin/node`（22.14.0）、npm 10.9.2；
pip/npm 镜像已配置为清华源 / npmmirror。

**终端 1 — 后端（端口 8000，首次启动自动建库并播种到 `backend/data/app.db`）：**

```bash
cd /workspace/162/backend
/opt/python-3.12/bin/python3 -m venv .venv
.venv/bin/pip install -r requirements.txt          # 已配置清华镜像
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- API 健康检查：<http://127.0.0.1:8000/api/health>
- Swagger UI（OpenAPI 3.x，44 个路径）：<http://127.0.0.1:8000/docs>
- ReDoc：<http://127.0.0.1:8000/redoc>

**终端 2 — 前端（Vite 端口 5173，`/api` 代理到 8000）：**

```bash
cd /workspace/162/frontend
/opt/node-22/bin/npm install                       # 已配置 npmmirror
/opt/node-22/bin/npm run dev
# 打开 http://localhost:5173
```

### 方式 C：单进程生产模式（构建前端由 FastAPI 托管，与 Docker 内一致）

```bash
cd /workspace/162/frontend && /opt/node-22/bin/npm run build
rm -rf ../backend/static && cp -r dist ../backend/static
cd ../backend && .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# 直接打开 http://localhost:8000 即为完整应用（客户端路由回退已配置）
```

重置演示数据：以 `admin` 登录后在「管理后台」点「一键重置演示数据库」，或
`curl -X POST http://127.0.0.1:8000/api/demo/reset -H "Authorization: Bearer <admin_token>"`。

---

## 四、测试账号（密码统一为 `demo1234`）

| 用户名 | 姓名 | 角色 | 用途 / 推荐路径 |
| --- | --- | --- | --- |
| `admin` | 秦观澜 | 管理员 | 经理更换、重置数据、关单、全部视图 |
| `zhou` | 周建国 | 直属经理（工程一部） | 审批林晓/何静行程；**尝试自批本人巡检单应被 403** |
| `li` | 李海涛 | 直属经理（工程二部） | 审批孙鹏/郑凯；经理更换后审批何静咸阳行程 |
| `chen` | 陈静 | 财务复核 | 借款审批、逐行核定/退回/驳回、结算、事后否认、关单 |
| `wang` | 王秀兰 | 出纳 | 执行放款/净额付款、查询未知渠道、确认还款到账（不能改金额） |
| `lin` | 林晓 | 员工（工程一部） | **主案例**：800 旅店认 600、B 行补证、净额 300、争票/改名 |
| `sun` | 孙鹏 | 员工（工程二部） | 别人代付（吴迪）案例 |
| `he` | 何静 | 员工（工程一部） | 应还差额 140、回执丢失→查询到账、经理更换对象 |
| `zheng` | 郑凯 | 员工（工程二部） | 已付费用被否认 → 追偿 500 → 还款 → 重新关单 |
| `wu` | 吴迪 | 员工（工程一部安全员） | 代付人，可登录查看本人数据 |

登录页提供账号快捷填充 chips；也可 `GET /api/meta/accounts` 查看。

---

## 五、验证方式与**实际执行结果**

### 1. 后端端到端断言（实际执行，129 项全部通过）

```bash
cd /workspace/162/backend
.venv/bin/python scripts/verify_e2e.py
# 结果：================ 验证结果：129 通过 / 0 失败 ================
#       ALL E2E CHECKS PASSED（退出码 0）
```

脚本用 `fastapi.testclient.TestClient` 启动真实应用 + 全新临时 SQLite（`/tmp/hj_travel_verify.db`）+ 真实种子，
覆盖 11 组、129 条断言，包括：

- 10 个账号登录、错误密码 401；
- 主案例全部数字与时间戳（800/600/200、第0日 11-16、第3日 11-19、净额 300 一笔 15:10）；
- 角色隔离：员工仅本人数据（越权 404）、员工/出纳不能进财务队列（403）、出纳不能核定金额（403）、财务不能执行付款（403）、经理自批 403 `self_approval_blocked`、经理可见范围；
- 台账试算平衡、何静未知还款下 `LOAN_RECV:he=14000`、林晓/孙鹏/郑凯账户轧平、费用累计 221000；
- 回执丢失链：在途重复还款 409 → 关单 409 → 原单查询到账 → 余额 0 → 关单；
- 争票 409 `receipt_occupied` 且错误信息指出原单；改名同哈希返回同一票据与别名；
- 全新单据完整链路（行程未批不能借款 → 批准 → 借款批准/到账分离 → 两行拆分校验 → 提交 → 退回补证（原行 return_count=1、receipt_id 不变）→ 核定 → 结算数学 → 付款前关单 409 → 执行 → 关单）；
- 对外未知付款：执行置 unknown → 再次执行 409 `payment_unknown` → 两次查询到账；
- 经理更换 + 新经理审批 + 员工无权组织变更 403；
- 事后否认链：追偿 500 → 关单拦截 → 还款 → 查询到账 → 重新关单 → 原两笔转账金额/状态不变 → 追偿账户归零且台账平衡；
- 重置端点后 7 个演示动作全部 `result.ok=true`；审计日志含全部关键动作。

### 2. 前端构建（实际执行，TypeScript strict + Vite 通过）

```bash
cd /workspace/162/frontend
/opt/node-22/bin/npm run build
# tsc -p tsconfig.json --noEmit 无错误；vite build ✓ 50 modules transformed
# dist/index.html + assets/index-*.css (14.4 kB) + index-*.js (268 kB / gzip 84 kB)
```

### 3. 单进程集成冒烟（实际执行）

将 `frontend/dist` 复制到 `backend/static` 后用 uvicorn 启动，实测：

- `GET /` → 200 `text/html`（React 入口）；
- `GET /reports/999`（客户端路由深链）→ 200 `text/html`（SPA 回退）；
- `GET /assets/index-*.js` → 200 `text/javascript`；
- `GET /api/health` → `{"ok":true,...}`；`GET /docs` → 200；`GET /openapi.json` → 44 paths；
- 登录（lin/chen 等）与业务 API 经同源 8000 端口正常返回。

### 4. 数据层冒烟

种子初始化后 `trial_balance` 借贷各 622,000 分完全平衡；6 张行程 / 6 张票据 / 4 张报销单 / 6 行费用 / 4 笔借款 / 8 张付款单 / 34 条分录。

> 未执行项（如实说明）：本容器无 Docker CLI/守护进程，未实际 `docker compose build`；无无头浏览器，未做浏览器自动化点击。
> 前端正确性由 `tsc --strict` 与生产构建保证，后端行为由 129 条 HTTP 级断言覆盖；建议评审者按第四节账号在浏览器中走一遍「演示剧本中心」。

---

## 六、权限与合规约束的落地位置

| 约束 | 实现 |
| --- | --- |
| 员工只能看本人票与行程 | `scope.visible_owner_ids` + 各列表/详情依赖；员工访问他人单 → 404 |
| 经理不能批准本人费用/行程 | `services.approve_trip/reject_trip` 首条规则 `employee_id == actor.id → 403 self_approval_blocked`；前端详情页对本人单显示拦截提示且不渲染批准按钮 |
| 出纳不能直接改可报金额 | 核定端点仅 `finance/admin`；出纳角色访问 `/api/finance/*` → 403；付款单金额/账户创建后不可编辑 |
| 一张票有效占用不得重复认领 | `expense_lines` 部分唯一索引 `ux_lines_receipt_active` + `serializers.find_occupancy` 服务层判定 + `add_line` 捕获 IntegrityError → 409 |
| 退回补证保原身份 | `supplement_line` 只更新原行（status returned→submitted、return_count+1），不新建 line/receipt |
| 改名不生成新票 | `register_receipt` 先按 `content_sha256` 再按 (receipt_no, issuer) 去重，仅追加 `file_aliases` |
| 不能把上传总额当应收 | 核定金额校验 `0 ≤ recognized ≤ paid_cents`；主案例 800 票只认 600；财务必须显式录入认定额 |
| 还款未到账不算清偿 | 还款单 succeeded 才写台账并更新余额；unknown/pending 不计；在途单阻止重复发起；未知只能 query 原单 |
| 付款未知保原操作并查询、不能换号多付 | `execute_payment` 对 unknown → 409；`query_payment` 推进模拟渠道；付款单账户标签不可变 |
| 事后否认不删真实转账 | `deny_line_after_settlement` 只新增 adjustment + 冲回分录 + 行状态 denied；原 payment/ledger 保留；追偿结清 + 闸门通过才准关单 |
| 费用、借款、现金都结清才准关单 | `closure_status` 汇总行终态、净额付款、应还到账、追偿；`close_report` 不满足 → 409 close_blocked |
| 不猜真实税法/不接真实服务 | 政策第 11 条声明虚构；金额仅分；支付/银行/票据/公司/人员全虚构；无外部网络调用 |

## 七、主要 API（完整见 `/docs`）

- `POST /api/auth/login`、`GET /api/auth/me`
- `GET /api/meta/{policy,accounts,sample-receipts,scenarios}`、`GET /api/meta/health`、`GET /api/health`
- 行程：`GET/POST /api/trips`、`GET /api/trips/{id}`、`POST /api/trips/{id}/approve|reject`
- 票据：`GET/POST /api/receipts`、`GET /api/receipts/{id}`
- 报销：`GET/POST /api/reports`、`GET /api/reports/{id}`、`POST /api/reports/{id}/lines`、`PUT/DELETE /api/lines/{id}`、`POST /api/reports/{id}/submit`、`POST /api/lines/{id}/supplement`
- 借款/还款：`GET/POST /api/loans`、`GET /api/loans/{id}`、`POST /api/repayments`
- 财务：`GET /api/finance/queue`、`POST /api/finance/loans/{id}/approve|reject`、`POST /api/finance/lines/{id}/approve|return|reject|deny`、`POST /api/finance/reports/{id}/settle|close`
- 出纳：`GET /api/cashier/payments`、`GET /api/cashier/payments/{id}`、`POST /api/cashier/payments/{id}/execute|query`
- 管理/演示：`GET /api/users`、`GET /api/org-changes`、`POST /api/admin/org-change`、`POST /api/demo/reset`、`POST /api/demo/action`
- 台账：`GET /api/ledger/entries`、`GET /api/ledger/balances`、`GET /api/ledger/audit`

---

*本项目为课程/评测用途的虚构系统：宏基建工集团有限公司、所有人员、票据、银行账户与支付渠道均为模拟，不构成任何税务、会计或银行实务建议。*
