# DeskMind — 企业私有化 AI 知识库与智能工单中台

一套支持**纯内网离线 / 私有化一键部署**的企业级全栈中台，整合多角色 RBAC 权限、PostgreSQL (`pgvector`) 混合检索知识库、可热切换大模型 SSE 流式问答、4 态工单流转与人工接管审核。

- **在线 HTTPS 演示**：`https://brwcqpz.cn`
- **管理员体验账号**：`admin` / `admin123`（全功能：模型热切换、删工单/文档、安全审计日志）
- **一线客服体验账号**：`agent` / `agent123`（RBAC 权限隔离演示）

## 核心技术栈
- **前端**：Vue 3 + TypeScript + Pinia + Vue Router + Element Plus + Nginx 反向代理
- **后端**：Python 3.12 + FastAPI + SQLAlchemy 2.0（异步 ORM）+ Pydantic v2
- **数据与缓存**：PostgreSQL 16（`pgvector` 1024 维向量扩展）+ Redis 7（登录防爆破限流 `429`）
- **工程与运维**：Docker Compose 4 容器编排 + Let's Encrypt 自动续期 HTTPS + 每日定时 `pg_dump` 备份 + Playwright E2E 自动化测试

## 核心功能亮点
1. **安全与 RBAC 双保险**：bcrypt 密码哈希 + JWT 鉴权 + Redis 60 秒 5 次防爆破限流 + 前后端双层角色拦截（`403`）+ 全链路操作审计日志。
2. **异步知识库与防幻觉 RAG**：支持 `.pdf / .docx / .md / .txt` 后台异步解析切片与 1024 维向量入库，基于 `pgvector` 余弦距离 + 关键词混合检索，SSE 流式回答并强制附带原文引用来源。
3. **大模型接口热切换**：后台一键切换免 Key 演示模式、本地 Ollama 离线模型或 DeepSeek / 通义千问等 OpenAI 兼容 API，无需重启服务。
4. **智能工单闭环**：AI 问答一键转人工工单、4 态严格状态机、知识库驱动 AI 自动草拟回复、人工一键接管审核与企微/钉钉 Webhook 异步告警。

## 一键 Docker Compose 私有化部署
1. 准备一台已安装 Docker 与 Docker Compose 的 Linux 服务器。
2. 在部署目录新建 `.env` 并修改强密码与随机密钥：
   ```env
   POSTGRES_USER=postgres
   POSTGRES_PASSWORD=请替换为强密码
   POSTGRES_DB=deskmind
   JWT_SECRET=请替换为64位随机字符串