# CLAUDE.md

本科毕业设计「化学品智能管理系统」。详细进度、环境、踩坑记录见 `docs/开发记录.md`，每完成一个步骤请同步更新该文档。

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
- 百度 OCR 密钥只放 `backend/.env`；OCR 结果必须前端人工确认后才能入库

## 环境要点

- Python：统一用 `.venv\Scripts\python.exe`（系统 PATH 无 python）；后端命令在 `backend/` 目录下执行
- MySQL：服务名 `MySQL267`，账号 `root`，库 `chem_manage`；凭据只在 `backend/.env`
- Node：前端用 Vite 7，需 Node ≥ 20.19
- 必须锁定 `bcrypt==4.0.1`（passlib 1.7.4 不兼容新版）
- Vite 代理目标用 `http://127.0.0.1:8000`（不是 localhost）
- Shell 有 HTTP_PROXY 环境变量，curl 测本地服务加 `--noproxy '*'`

## 常用命令

```bash
# 后端
cd backend && ../.venv/Scripts/python.exe -m uvicorn app.main:app --reload
# 手动建表 + 初始化 admin（admin / admin123）
cd backend && ../.venv/Scripts/python.exe -m app.utils.init_db
# 前端
cd frontend && npm run dev
```
