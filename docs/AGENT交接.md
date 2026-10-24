# Agent 工作交接文档

> 云端部署准备（2026-10-24）：用户选择“云服务器，仍要读本地天平”。新增 Compose、前后端 Dockerfile、Nginx HTTP 引导/HTTPS 模板、Certbot 续期、备份和随机私密配置生成器，默认 MySQL 26.10，单 backend 进程，仅对外80/443，数据/图片/天平设置/证书持久卷。新增 Windows 主动 HTTPS 采集端 `app.utils.balance_agent`，云端 `BALANCE_TRANSPORT=agent` 与独立设备密钥，本地开发仍默认 local；云端收不到浏览器所在电脑 COM3，必须运行采集端。原有称重页面接口保持一致，设备只在请求称重时打开；网络延迟、过期、离线、旧会话、互斥、断线释放均有检查，往返周期计入读数年龄。后端26/前端35项回归及构建通过，真实 HTTP 模拟串口联调、YAML解析与配置生成检查通过。**当前无可用 Docker 命令，也未提供服务器/域名，未实际构建镜像或上线/签证书/验真实天平。** 下一步按《线上部署说明.md》在服务器验收，不要把配置完成说成部署完成。私密 deploy/.env、balance-agent.json 不提交。

> 登录页外观调整（2026-10-24）：使用用户提供的 `docs/wallhaven-j58oz5.jpg` 分子壁纸，前端独立资源为 `src/assets/login-background.jpg`；桌面左侧浅色半透明卡片、窄屏居中，保持两种登录。仅登录模式隐藏活体/localhost 提示，首页核验与管理员录入仍保留说明。35 项前端回归及构建通过；浏览器预览因 Computer Use 无法可靠识别当前网址被安全检查中止，未完成实际浏览器视觉验收。

> 人脸登录与首页验证（2026-10-24）：已实现 YuNet + SFace，登录页可密码/刷脸登录，密码登录须在首页验证当前账号一次，刷脸登录直接已验证。移除出入库人脸占位步骤，前端路由和库存 POST 后端都校验 JWT 模板版本；刷新保留、验证不延长原有效期、删除/重录失效。用户管理新增管理员三样本录入/删除（首次管理员可密码登录后录入），只存 128 维特征，无人脸原图。已安装 OpenCV headless 4.13.0.92 / NumPy 2.2.6、下载校验模型、创建本机新表 user_face；无需修改已有 user 列。后端18/前端35项及构建通过，公开样例真实模型+HTTP+隔离库联调通过；真人摄像头、误识/拒识率仍待实测。**不含活体检测，不能声称能防照片/视频冒用。** 用法见《人脸识别使用说明.md》。旧文档中 LBPH、保存人脸图、user_face待建等以此为准。

> 出入库操作人筛选（2026-10-24）：顶部新增「操作人」输入框，支持姓名/账号/学号工号模糊查询，可与其他条件组合，回车查询、翻页保留、重置清空。GET `/stock/records` 和 `/stock/records/export` 新增 `operator_keyword`（最多 50 字），与已有 `operator_id` 精确筛选兼容，查询与导出共用条件，Excel 摘要记录操作人条件；按字面处理 `%/_`，禁用人员历史记录仍可查。无需开放管理员用户列表或迁移数据库。后端 15 项、前端 24 项回归及构建通过，未写入业务库。

> 天平设置调整（2026-10-24）：入口改为「系统管理 → 天平设置」，仅管理员可改；配置原子持久化至后端 `data/balance_settings.json`（Git 忽略），所有账号共用，默认 COM3/9600、自动称重开启。GET/PUT `/balance/settings`，POST `/balance/connect` 不再接收业务页参数，只使用系统配置。出入库称重页自动连接，仅显示重量、状态及必要操作；设置页可离线保存、测试并查看原报文，取消旧版按账号浏览器存储。后端 15 项/前端 22 项回归通过，实机仍待天平取回；本调整优先于下方旧描述。

> 最新进度（2026-10-24）：步骤 10 RS232 转 USB 天平代码完成，入库/出库前后分别接自动读取、稳定判定、g 换算、4 位小数、锁定与人工兜底。后台线程复用串口句柄，避免每次读数重新配置；新增项目内 Windows SetCommState 兼容子类，仅在 GetCommState 核对参数成功后跳过指定配置异常，不改系统驱动或第三方库。已安装 pyserial 3.5，无数据库迁移。模拟串口、API 权限、Windows 分支及前端交互测试通过，构建通过。只检测到 COM4/COM5 蓝牙串口，未打开未知设备；真实 USB 天平、首次之后报错与称重准确度仍待实测。操作见《天平读取使用说明.md》。旧快照中的「天平未开始」以此为准；下一步先接天平验收。

> 最新修补（2026-10-24）：标签识别增加摄像头预览/拍照/设备选择，保留本地上传；拍照后由用户点击「识别此图片」。纯人工输入改为立即展开可编辑表单，可匹配已有或由入库管理员新建品种，不再受初始化/取消请求阻塞。旧请求有版本隔离，关闭/卸载会释放摄像头；重新识别使用新 UUID。前端新增 `npm test`，11 项编译组件交互回归（模拟摄像头）和构建通过。真实设备、浏览器及收费模型仍待实测。操作见《标签识别使用说明.md》。

> 最新进度（2026-10-24）：步骤 9 标签识别代码完成，新增 `ocr_record` 表和固定线程持久化队列（默认同时 5、等待 20，单进程）；入库/出库已接上传、轮询、原图、人工纠错、CAS 核对、人工规格/纯度、匹配/新建品种。隔离并发/权限/确认测试和前端构建通过，本机表已创建，无已有业务数据修改。**实际密钥未配置、未调用收费 API；内置浏览器无法访问本机页面，浏览器交互与真实标签测试未完成。** 操作和接口详见《标签识别使用说明.md》。以下旧交接快照中的“识别未实现”“待建 ocr_record”等以此为准。

> 识别需求更新（2026-10-24）：实际标签无 CAS/规格/纯度；步骤 9 改为只识别名称，模型另给待人工确认的 CAS 建议（不确定留空），纯度/规格人工填写且可留空。确认页必须提供「人工纠错」按钮，修改名称后 CAS 建议作废并重新核对。不得凭名称自动合并品种或覆盖旧资料。本次仅更新需求，识别功能和按钮仍未实现。详见数据库设计 5.5。

> 最新补充（2026-10-24）：出入库记录已支持勾选后导出指定日志，支持跨页选择，单次最多 1000 条；新增 `POST /api/v1/stock/records/export`（`record_ids` 请求体）。原 GET 全量筛选导出保留，页面按钮明确范围并二次确认。隔离接口回归解包 xlsx 验证通过，前端构建通过；复选框跨页交互待浏览器实测。无需数据库迁移。详见开发记录。

> 接手补充（2026-10-22）：用户管理已完成，入口「系统管理 → 用户管理」，提供分页/筛选、新增、编辑、启用禁用、重置密码。相关接口均仅管理员可用，无需数据库迁移。隔离接口回归与前端构建通过，未写入本机业务测试数据；浏览器交互与 MySQL 并发锁测试仍待补。初始化逻辑已修复为已有管理员即跳过创建，改名不会重建默认管理员。详情见《开发记录》的「用户管理」小节。以下为原始交接快照，原文中的“用户管理未开始/临时测试脚本已删除”等说明已由此次补充更新；现在保留 `backend/tests/test_user_management.py` 回归测试。下一步为浏览器联调和步骤 9。

> 更新时间：2026-10-22 16:00（Asia/Shanghai）
> 当前分支：`main`；代码基线提交：`d55447d feat: P0 库存改带瓶毛重、损耗/残余调账与库存重算`（本交接文档单独提交）
> 交接范围：本科毕业设计「化学品智能管理系统」，从 Claude 接手后完成的 5a/5b、数据库 v3.x、出入库后端、记录导出、8d 前端与 P0 修复。

---

## 一、一句话现状

后端已经具备登录、分类 / 化学品 CRUD、瓶管理、入库 / 出库事务、损耗/残余调账、库存对账重算、记录查询与 Excel 导出；前端 4 个主流程页面 + 系统管理页已完成；**OCR、天平、人脸尚未接入**，当前走人工输入。下一步建议先补用户管理，再做步骤 9（DeepSeek-flash 标签识别）。

---

## 二、项目与技术栈

| 项 | 内容 |
|---|---|
| 项目 | 化学品智能管理系统（本科毕业设计） |
| 后端 | FastAPI + SQLAlchemy 2.x（同步）+ MySQL + PyMySQL + JWT + passlib/bcrypt |
| 前端 | Vue 3 + Vite 7 + Element Plus + Pinia + Vue Router + Axios |
| 后续 | DeepSeek-flash 标签识别、RS232 天平、OpenCV 人脸 |
| 架构 | 前后端分离；后端分层 `api / services / crud / models / schemas`；不要微服务、Redis、消息队列、复杂 DDD |
| 关键约束 | 同步 SQLAlchemy，路由用普通 `def`；业务前缀 `/api/v1`；新模型必须在 `app/models/__init__.py` 导入；`.env` 禁止入库 |

---

## 三、本机环境

| 项 | 值 |
|---|---|
| 项目路径 | `C:\Users\Lenovo\PycharmProjects\PythonProject4` |
| Python | `.venv\Scripts\python.exe`，Python 3.13.5；系统 PATH 没有 python |
| MySQL | 服务名 `MySQL267`，账号 `root`，库 `chem_manage`，密码只在 `backend/.env` |
| Node | v20.20.2（Vite 7 需 ≥ 20.19） |
| openpyxl | 3.1.5，已安装到 `.venv`，`requirements.txt` 已列出 |
| Git | 仓库根目录，主分支 `main`；本机无全局身份，仓库内为 `Lenovo <lenovo@localhost>`；**没有远程仓库** |
| 当前服务 | 后端 8000、前端 5173 均未运行，端口空闲 |

### DSH 环境特有坑

- 在本会话的沙箱里跑 `npm run build` 时，esbuild 会因系统临时目录权限报 `Access is denied`。解决方式：把 `TEMP/TMP` 指到工作区内目录，并用 `danger-full-access` 执行：

```powershell
$tmp = Join-Path (Get-Location) '.tmp-esbuild'
New-Item -ItemType Directory -Force $tmp | Out-Null
$env:TEMP = $tmp; $env:TMP = $tmp
npm run build
```

- 普通 Windows 终端不会有这个问题，不需要改项目配置。
- PowerShell 的 `curl` 是 `Invoke-WebRequest` 别名，测本地接口要用 `curl.exe` 并加 `--noproxy '*'`。

---

## 四、当前进度

| 步骤 | 内容 | 状态 |
|---|---|---|
| 1 | 后端骨架 + 数据库连接 + `/health` | ✅ |
| 2 | 登录 + JWT | ✅ |
| 3 | 前端骨架 + 登录页 + MainLayout | ✅ |
| 4 | 分类 + 化学品 CRUD（后端） | ✅ |
| 5a | 分类管理页 | ✅ 2026-10-21 |
| 5b | 化学品信息管理页 | ✅ 2026-10-21 |
| 6 | user 增加 `user_no` / `updated_at` | ✅ |
| 7 | 数据库 v3.0 落地（瓶表、出入库记录、种子数据） | ✅ 2026-10-21 |
| 8a | 瓶查询 + 入库接口 | ✅ 2026-10-21 |
| 8b | 出库接口 | ✅ 2026-10-21 |
| 8c | 记录查询 + Excel 导出 | ✅ 2026-10-21 |
| 8d | 前端台账 / 入库 / 出库 / 出入库管理 | ✅ 2026-10-21（构建通过，浏览器端到端未走） |
| P0 | 带瓶库存口径、损耗/残余、对账重算 | ✅ 2026-10-22 |
| 9 | DeepSeek-flash 标签识别 | ⏳ 未开始（前置：用户管理） |
| 10 | 天平接入 | ⏳ 未开始 |
| 11 | 人脸数据 + 注册 | ⏳ 未开始 |
| 12 | 人脸识别登录 | ⏳ 未开始 |
| — | 用户管理 CRUD | ⏳ 未开始，建议下一步 |

---

## 五、最近一次关键变更（P0，2026-10-22）

这一版把库存口径从「净量」改成了「**带瓶毛重（含瓶）**」，必须理解，否则会看错数据。

### 5.1 口径

- `chemical.stock` = 所有 `status='in_stock'` 的瓶 `current_weight` 之和（**带瓶**）。
- `chemical.min_stock` 也是**带瓶**口径。
- `stock_record.quantity`：入库 = 入库带瓶毛重；出库 = 出库前后带瓶差值。
- `tare_weight` 选填，**只用于参考净量和判断用完**，不参与库存。
- 前端台账 / 入库 / 出库 / 记录 / 化学品页全部标注「带瓶」或「参考净量」。

### 5.2 出库公式

```
Q = weight_before - weight_after
L = 瓶记录 current_weight - weight_before     （未登记损耗，可为负）
R = 置 empty 时的 weight_after                （空瓶残余核销）
after_stock = before_stock - Q - L - R
```

- `stock_record` 已有 `loss_weight`、`residual_weight` 两列。
- 如果 `after_stock < 0`，接口返回 400，提示先按瓶重算库存。
- 参考净量 `weight_after - tare_weight ≤ 0.5 g` 时瓶置 `empty`，同时核销残余。

### 5.3 空瓶与条码

- **空瓶不复用**：`POST /stock/in` 遇到已存在的 `bottle_no` 直接 400。
- 条码一物一码、不重复，示例 `1123456790406`；`bottle_no` 仍是全局唯一索引。
- P0-4/P0-5 按上述假设关闭，**没有** `batch_no` / `current_batch_no` 字段。

### 5.4 迁移

当前库已执行过：

```bash
cd backend
..\.venv\Scripts\python.exe -m app.utils.migrate_p0
```

脚本幂等：缺列才加 `loss_weight` / `residual_weight`，然后按在库瓶重算库存。换机器或旧库升级时先跑一次。

---

## 六、数据库现状

| 表 | 行数 | 说明 |
|---|---:|---|
| `user` | 1 | 只有 admin（密码 `admin123`） |
| `chemical_category` | 5 | 无机酸 / 无机碱 / 有机溶剂 / 盐类 / 指示剂 |
| `chemical` | 6 | 盐酸、硫酸、氢氧化钠、无水乙醇、氯化钠、酚酞 |
| `chemical_bottle` | 0 | 测试数据已清理 |
| `stock_record` | 0 | 测试数据已清理 |

- 已建 5 张表；设计共 7 张，待建 `ocr_record`、`user_face`。
- 所有品种 `stock = 0`，所以列表会显示低库存，这是正常的，做一次入库即可。
- 当前 `stock_record` 列：`quantity`、`loss_weight`、`residual_weight`、`weight_before`、`weight_after`、`before_stock`、`after_stock`。
- `chemical_bottle` 没有批次字段；`status` 为 `in_stock / empty / scrapped`。

> 如果以后导入过旧版本数据（净量口径），执行一次 `recalc_stock`，把库存改成带瓶毛重；旧记录本身不会重算。

---

## 七、接口清单

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/health` | 否 | 健康检查 |
| POST | `/api/v1/auth/login` | 否 | 登录 |
| GET | `/api/v1/users/me` | Bearer | 当前用户 |
| GET | `/api/v1/categories` | Bearer | 分类列表 |
| POST/PUT/DELETE | `/api/v1/categories...` | admin | 分类增删改 |
| GET | `/api/v1/chemicals` | Bearer | 品种分页：`keyword/category_id/low_stock` |
| GET | `/api/v1/chemicals/{id}` | Bearer | 品种详情 |
| POST/PUT/DELETE | `/api/v1/chemicals...` | admin | 品种增删改（软删除） |
| GET | `/api/v1/chemicals/{id}/bottles` | Bearer | 瓶列表，`status` 可选 |
| GET | `/api/v1/chemicals/{id}/stock-check` | Bearer | 缓存 vs 按瓶汇总 + 差异 |
| POST | `/api/v1/chemicals/{id}/recalc-stock` | admin | 单品种重算 |
| POST | `/api/v1/chemicals/recalc-stock` | admin | 全量重算 |
| GET | `/api/v1/bottles/{bottle_no}` | Bearer | 按瓶号查瓶 |
| POST | `/api/v1/stock/in` | admin | 入库（带瓶毛重） |
| POST | `/api/v1/stock/out` | Bearer | 出库（前后带瓶毛重） |
| GET | `/api/v1/stock/records` | Bearer | 记录分页 + 筛选 |
| GET | `/api/v1/stock/records/export` | Bearer | 导出 xlsx（18 列） |

接口文档：http://127.0.0.1:8000/docs （Authorize 只粘贴 token，不加 `Bearer `）。

---

## 八、前端页面与路由

| 路由 | 页面 | 权限 | 状态 |
|---|---|---|---|
| `/login` | 登录 | 公开 | ✅ |
| `/dashboard` | 首页 | 登录 | ✅ |
| `/ledger` | 台账查看 | 登录 | ✅ 展开行看瓶 + 对账差异 + 重算按钮 |
| `/inbound` | 化学品入库 | admin | ✅ 6 步向导，人工输入版 |
| `/outbound` | 化学品出库 | 登录 | ✅ 7 步向导，人工输入版 |
| `/records` | 出入库管理 | 登录 | ✅ 筛选、分页、Excel 导出 |
| `/system/chemicals` | 化学品信息 | admin | ✅ |
| `/system/categories` | 分类管理 | admin | ✅ |

菜单顺序：首页 → 台账查看 → 化学品入库 → 化学品出库 → 出入库管理 → 系统管理。

- 人脸 / OCR / 天平在向导里是占位或人工输入；页面有明确提示。
- 台账、入库、出库、记录都按「带瓶」标注。
- 导出使用 `responseType: 'blob'`，`request.js` 对 blob 返回完整响应，`utils/download.js` 解析 `Content-Disposition` 文件名。

---

## 九、关键文件索引

### 后端

| 文件 | 说明 |
|---|---|
| `backend/app/main.py` | 入口、CORS、`/health`、lifespan |
| `backend/app/core/{config,database,security}.py` | 配置、数据库、JWT/密码 |
| `backend/app/models/{user,chemical_category,chemical,chemical_bottle,stock_record}.py` | 5 张表 |
| `backend/app/schemas/{user,auth,chemical_category,chemical,bottle,stock}.py` | 请求/响应 |
| `backend/app/crud/{user,chemical_category,chemical,chemical_bottle,stock_record}.py` | 数据访问 |
| `backend/app/services/{auth_service,chemical_service,stock_service}.py` | 业务逻辑 |
| `backend/app/api/v1/endpoints/` | auth/users/categories/chemicals/bottles/stock |
| `backend/app/utils/{init_db,seed_data,migrate_p0,recalc_stock}.py` | 初始化、种子、迁移、重算 |

### 前端

| 文件 | 说明 |
|---|---|
| `frontend/src/api/{auth,category,chemical,bottle,stock}.js` | 接口封装 |
| `frontend/src/utils/{request,format,download}.js` | Axios、格式化、下载 |
| `frontend/src/router/index.js` | 路由 + 登录/管理员守卫 |
| `frontend/src/layout/MainLayout.vue` | 菜单（含系统管理分组）、面包屑 |
| `frontend/src/views/{login,dashboard,ledger,inbound,outbound,records,category,chemical}/` | 页面 |

### 文档

| 文件 | 说明 |
|---|---|
| `docs/开发记录.md` | 进度、环境、踩坑、接口、数据库摘要（**主文档**） |
| `docs/数据库设计.md` | v3.1 数据库设计（论文用） |
| `docs/设计问题与改进建议.md` | P0/P1/P2 缺陷、决策记录 |
| `docs/前端界面设计.docx` | 用户给的前端需求（4 个主页面） |
| `docs/CLAUDE.md` | 协作规则与架构约束 |

---

## 十、常用命令

```bash
# 后端
cd backend
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload

# 初始化（建表 + admin + 种子，均幂等）
..\.venv\Scripts\python.exe -m app.utils.init_db
..\.venv\Scripts\python.exe -m app.utils.seed_data

# 旧库升级到 v3.1（加 loss/residual + 按瓶重算）
..\.venv\Scripts\python.exe -m app.utils.migrate_p0

# 只重算库存
..\.venv\Scripts\python.exe -m app.utils.recalc_stock

# 前端
cd frontend
npm install
npm run dev
npm run build

# 版本控制
git status --short
git add -A
git commit -m "feat: 说明"
```

- 后端健康检查：http://127.0.0.1:8000/health
- 前端：http://localhost:5173，`admin / admin123`

---

## 十一、测试与验证现状

| 范围 | 结果 |
|---|---|
| 8a 入库 / 瓶查询 | 24 项临时接口用例通过 |
| 8b 出库 | 29 项通过 |
| 8c 记录 / 导出 | 28 项通过 |
| P0（带瓶、损耗、残余、对账） | 42 项通过 |
| 前端构建 | `vite build` 通过，1709 个模块 |
| 浏览器端到端 | **8d 四页未完整走通**（桌面锁屏）；5b 分类下拉也未在自动化里点通 |

测试脚本都是临时的，跑完已删除；项目里**没有** pytest / vitest 测试套件。测试数据也已清理。

### 需要手动补的验证

1. 登录 → 台账展开瓶 → 入库一单（带瓶毛重 + 瓶号）→ 台账出现新瓶。
2. 出库一单（前后毛重），检查记录页出现入库 + 出库，损耗 / 残余列正确。
3. 记录页导出 Excel，18 列表头与数据正确。
4. 5b 化学品新增 / 编辑，分类下拉能正常展开和保存。
5. 学生账号（补用户管理后）登录，确认能出库、不能入库。

---

## 十二、已知问题 / 待办

### 高优先级

1. **用户管理缺失**：只有 admin。学生出库需要学生账号，建议下一步先做用户 CRUD（列表 / 新增 / 修改 / 启用禁用 / 重置密码，仅 admin；删除用禁用代替）。
2. **DeepSeek 未接入**：
   - `config.py` 和 `.env.example` 仍是 `BAIDU_OCR_API_KEY` / `BAIDU_OCR_SECRET_KEY`，需要改成 `DEEPSEEK_API_KEY` / `DEEPSEEK_MODEL`；
   - 需确认 `deepseek-flash` 是否支持图片输入；
   - `ocr_record` 表还没建。
3. **天平未接入**：入库 / 出库毛重都是人工输入，页面已注明兜底。
4. **人脸未接入**：两个向导第一步显示「暂未启用」，直接下一步。

### 中优先级

- 学生是否能查看 / 导出全部记录，需求未明确（设计问题 P1-3）。
- 最低库存现在也是带瓶口径，种子数据的 100/200 是按净量设的，演示时可能要调。
- 皮重选填：不填时只有毛重接近 0 才会判定用完；建议入库时填。
- 5b 分类下拉 / 8d 四页仍待浏览器手动确认。
- 学生记录可见范围、报废页面、损耗率报表未做。

### 低优先级 / 论文增强

- 损耗率统计报表（`loss_weight` 已入库，直接做聚合即可）。
- 同款批量入库。
- 扫码枪输入框自动聚焦 / 回车提交（当前是普通输入框）。
- 操作审计、数据库备份、导出上限、时区统一。
- 详见 `docs/设计问题与改进建议.md`。

---

## 十三、下一步建议（按顺序）

1. **用户管理**（后端 + 页面）：
   - `GET/POST/PUT /api/v1/users`、`PUT /users/{id}/status`、`PUT /users/{id}/password`
   - 页面放「系统管理 ▸ 用户管理」，仅 admin
   - 自测：新增学生 → 登录 → 出库 201 / 入库 403
2. **手动走一遍 8d 四页**，修页面问题。
3. **步骤 9 DeepSeek-flash**：
   - 改配置键名；加 `httpx`；`ocr_record` 表；图片上传目录；
   - 后端调用 → `raw_result` / `parsed_result` → 前端人工确认 → 入库；
   - 失败必须能切纯人工输入。
4. **步骤 10 天平**：RS232 转 USB，Web Serial 或后端串口，保留人工输入。
5. **步骤 11–12 人脸**：`user_face`、OpenCV 注册 / 识别，替换两个向导的人脸占位。

---

## 十四、交接检查清单

- [ ] 读 `docs/开发记录.md`、`docs/数据库设计.md`、`docs/设计问题与改进建议.md`
- [ ] `git status --short` 应为空；代码基线提交 `d55447d`
- [ ] `MySQL267` 运行；`.env` 存在且未被 git 跟踪
- [ ] `python -m app.utils.migrate_p0` 已执行（`stock_record` 有 loss/residual 列）
- [ ] `GET /health` 正常；admin 能登录
- [ ] 数据库计数：分类 5、品种 6、瓶 0、记录 0、用户 1
- [ ] 前端 `npm run build` 通过（DSH 沙箱注意 TEMP）
- [ ] 不要 `DROP` 表；改结构先备份 / 写幂等迁移
- [ ] 新模型记得在 `app/models/__init__.py` 导入
- [ ] 新路由记得在 `app/api/v1/router.py` 注册
- [ ] 提交前确认 `.env` 未被跟踪

---

## 十五、重要决策与坑

| 问题 | 结论 |
|---|---|
| 库存口径 | 按**带瓶毛重**，台账明确标注「带瓶」；皮重只作参考 |
| 空瓶复用 | **不复用**，瓶号已存在即拒绝 |
| 条码 | 一物一码、不重复，示例 `1123456790406`；`bottle_no` 唯一 |
| 出库损耗 | `loss_weight` 调账，可为负；`residual_weight` 核销空瓶残余 |
| 并发 | 统一「品种 → 瓶」加锁顺序；瓶号唯一索引兜底 |
| Decimal 返回 | Pydantic v2 会序列化成字符串，响应模型用 `float` |
| 删除品种 | 软删除；有在库瓶时禁止删除 |
| 分类删除 | 分类下有化学品（含软删除）时禁止 |
| 前端导出 | blob 请求返回完整响应，解析 `Content-Disposition` |
| 启动时建表 | `create_all` 不会改已有表；结构变更走迁移脚本 |
| Vite 代理 | 目标用 `127.0.0.1:8000`，不要用 `localhost`（IPv6 问题） |
| Node | Vite 7 需要 Node ≥ 20.19 |

---

## 十六、文档索引

- [开发记录.md](开发记录.md) —— 进度、接口、踩坑、数据库摘要
- [数据库设计.md](数据库设计.md) —— v3.1 完整表结构、E-R、业务规则、SQL
- [设计问题与改进建议.md](设计问题与改进建议.md) —— P0/P1/P2 与决策记录
- [CLAUDE.md](CLAUDE.md) —— 协作规则与架构约束
- [前端界面设计.docx](前端界面设计.docx) —— 用户给的 4 个主页面需求

---

**交接结论**：项目已经能完整演示「分类 / 品种维护 → 入库 → 台账看瓶 → 出库 → 记录 / 导出」，库存口径和 P0 数据正确性已处理。下一步优先补用户管理，然后接 DeepSeek OCR；不要把旧的「净量库存」「空瓶复用」口径带回来。
