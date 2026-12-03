# 第 5 周 MVP 需求与接口契约（DeskMind）

## 本周只做 3 个核心闭环
1. 模型配置热切换（仅 admin）：支持在后台页面切换 `mock` / 本地 `Ollama` / 云端 OpenAI 兼容 API，保存即生效，无需重启服务。
2. 知识库文档入库：支持上传 `.pdf` / `.md` / `.txt`（≤ 5MB），自动提取纯文本、按 350 字（重叠 50 字）切片并原子写入 PostgreSQL（`kb_documents` + `kb_chunks`，预留 `pgvector` 1024 维向量列）。
3. 防幻觉流式问答：通过 SSE（`POST /api/v1/chat/stream`）先推送 Top-3 原文引用 `citations`，再逐字流式输出回答。

## 不在本周范围内（防需求蔓延）
- 暂不做 OCR 扫描件识别、多模态图片问答与复杂异步任务队列（留到第 6 周）。