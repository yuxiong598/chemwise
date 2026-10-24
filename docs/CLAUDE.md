# CLAUDE.md

本科毕业设计「化学品智能管理系统」。详细进度、环境、踩坑记录见 `docs/开发记录.md`，每完成一个步骤请同步更新该文档；设计缺陷与改进建议见 `docs/设计问题与改进建议.md`。

## 协作规则（必须遵守）

1. 每次只完成一个小目标；
2. 先给计划和文件清单，用户确认后再写代码（用户说"按之前习惯来"时可直接实现并自测）；
3. 代码完整可运行，中文注释；
4. 输出格式：文件路径 + 完整代码 + 安装/运行命令 + 验证步骤；
5. 不一次性生成整个项目；
6. 不重写用户没让改的文件；
7. 回复使用中文。

## 架构约束

- 前后端分离；后端单体分层：`app/api`（路由）/ `services` / `crud` / `models` / `schemas`
- 不要微服务、Redis、消息队列、复杂 DDD
- 同步 SQLAlchemy 2.x，路由用普通 `def`，不混用 async（仅 `main.py` 的 lifespan 例外）
- 业务接口前缀 `/api/v1`，新路由在 `app/api/v1/endpoints/` 下编写并在 `app/api/v1/router.py` 注册
- 新模型需在 `app/models/__init__.py` 中导入，`create_all` 才能建表
- DeepSeek 密钥只放 `backend/.env`（`DEEPSEEK_API_KEY`，模型 `deepseek-flash`）；识别结果必须前端人工确认后才能入库
- 标签识别只提取名称；CAS 是待人工核对的建议，规格/纯度人工填写且可空。`ocr_record` 保存原始/解析/确认结果；固定线程 + 数据库等待队列仅支持单 Uvicorn 进程，不增加 `--workers`。使用说明见 `docs/标签识别使用说明.md`。
- 天平用 pyserial 3.5，单后端进程单设备；后台线程持有句柄，页面取缓存，不逐次开关串口。Windows 配置失败的项目内兼容补丁仅在实际 8N1/波特率核对成功后继续。库存要毛重，NT 默认拒绝，允许人工确认未去皮；入库/出库前后分别采集，带单位换算 g，无单位默认 kg 可选。保留手工输入、锁定、过期拦截与会话隔离，详见 `docs/天平读取使用说明.md`；尚待 USB 实机验收。
- 天平参数统一在「系统管理 → 天平设置」由管理员保存到后端 `data/balance_settings.json`（Git 忽略），所有账号共用；默认 COM3/9600。业务称重组件自动连接，不显示参数、不读写账号 localStorage；POST `/balance/connect` 仅使用后端系统配置。设置页可离线保存、主动测试；修改从下次连接生效。
- 用户线上方案为云服务器 + Windows 本地天平：Docker/Nginx/HTTPS 文件与步骤见 `compose.yaml`、`deploy/`、`docs/线上部署说明.md`。云端 `BALANCE_TRANSPORT=agent`，本机开发 local；采集端 `app.utils.balance_agent --config ...` 仅 HTTPS 出站，用独立设备密钥，不启动本地 Web 服务或接收用户JWT。保留单 backend 实例/worker，只有 web 发布80/443。部署配置不等于已上线，真实容器/证书/硬件尚待服务器验收；私密 deploy/.env 与 balance-agent.json 禁止入库。
- 人脸采用本地 YuNet + SFace，管理员在用户管理录入三样本，只保存特征/版本于 `user_face`，不存原图。密码登录必须在首页验当前账号一次，刷脸登录免重复；库存写入必须使用 `require_face_verified`/`require_verified_admin`，不能靠前端布尔值。JWT 绑定模板版本，删除/重录失效，首页验证不续期。模型与依赖已安装，权重 Git 忽略，部署执行 `app.utils.download_face_models`。不含活体检测，真人效果未实测，详见 `docs/人脸识别使用说明.md`。
- 库存按**瓶**管理：`chemical_bottle` 用瓶身企业条码标识（一物一码、空瓶不复用），**库存按带瓶毛重（含瓶）**，出库量 = 取用前后毛重差；皮重只作参考净量；`weight_record` 已取消，不要再建
- 出库必须记录 `loss_weight` / `residual_weight` 并参与库存计算；库存异常用 `/chemicals/{id}/recalc-stock` 重算
- 版本控制用 git，每完成一步提交一次；`backend/.env` 禁止入库

## 环境要点

- Python：统一用 `.venv\Scripts\python.exe`（系统 PATH 无 python）；后端命令在 `backend/` 目录下执行
- MySQL：服务名 `MySQL267`，账号 `root`，库 `chem_manage`；凭据只在 `backend/.env`
- Node：前端用 Vite 7，需 Node ≥ 20.19
- Git：仓库在项目根目录，主分支 `main`，提交信息用中文；本机无全局身份，仓库内为 `Lenovo <lenovo@localhost>`
- 必须锁定 `bcrypt==4.0.1`（passlib 1.7.4 不兼容新版）
- Vite 代理目标用 `http://127.0.0.1:8000`（不是 localhost）
- Shell 有 HTTP_PROXY 环境变量，curl 测本地服务加 `--noproxy '*'`

## 常用命令

```bash
# 后端
cd backend && ../.venv/Scripts/python.exe -m uvicorn app.main:app --reload
# 手动建表 + 初始化 admin（admin / admin123）
cd backend && ../.venv/Scripts/python.exe -m app.utils.init_db
# 种子数据：5 个分类 + 6 个品种（幂等，可重复执行）
cd backend && ../.venv/Scripts/python.exe -m app.utils.seed_data
# P0 迁移（加 loss/residual 列并重算带瓶库存，幂等）
cd backend && ../.venv/Scripts/python.exe -m app.utils.migrate_p0
# 按在库瓶重算库存
cd backend && ../.venv/Scripts/python.exe -m app.utils.recalc_stock
# 前端
cd frontend && npm run dev
# 版本控制
git status --short
git add -A && git commit -m "feat: 说明"
```
