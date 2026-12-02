# 架构说明

## 总览

```text
浏览器
  │ HTTP 127.0.0.1:8765
  ▼
src/app.py
  ├─ /api/ask
  ├─ /api/alignment
  ├─ /api/literature
  ├─ /api/workspace
  └─ /api/settings/model
        │
        ├─ search.py / knowledge.py
        ├─ model_providers.py
        ├─ literature.py
        └─ workspace_store.py
              ├─ data/knowledge-base.sqlite3（只读）
              └─ data/workspace.sqlite3（可写）
```

## 模块职责

| 模块 | 职责 |
|---|---|
| `src/app.py` | HTTP 服务、路由、问答编排、对齐接口和启动入口 |
| `src/ask.py` | 命令行问答和本地检索调用 |
| `src/search.py` | 中文分词、同义词扩展、BM25 风格排序 |
| `src/knowledge.py` | 案例预设、概念映射、覆盖任务和证据结构 |
| `src/knowledge_config.json` | 案例、映射、覆盖任务和论文链接配置 |
| `src/model_providers.py` | DeepSeek、OpenAI、Claude、Gemini 和兼容接口 |
| `src/external_search.py` | 本地无命中时查询 OpenAlex、Crossref 和 arXiv 的外部文献 |
| `src/literature.py` | Europe PMC、Crossref、OpenAlex、arXiv 和 Zenodo 采集 |
| `src/method_docs.py` | 白名单方法文档采集、正文提取和 robots.txt 检查 |
| `src/method_docs_config.json` | 方法文档白名单、种子页面和抓取限制 |
| `src/workspace_store.py` | 项目、聊天、附件、候选条目、对齐记录、方法文档和版本 |
| `src/client/app*.js` | 浏览器交互脚本，由 Python 服务直接提供 |
| `src/client/app-bulk-import.js` | 原始数据批量生成候选条目的前端流程 |
| `tools/import_archive_data.py` | 合并历史文献证据、知识点和 OpenAlex 原始论文 |
| `frontend/` | React 模板、Tailwind 主题和 shadcn/ui 组件 |
| `dist/` | 构建后的 `index.html` 和 `styles.css` |

## 数据流

### 普通问答

1. 浏览器提交 `POST /api/ask`
2. `app.py` 读取当前聊天的有限前文，判断问题应普通作答、检索本地知识，还是查询外部文献
3. 科研追问可参考已有方法、概念和条目编号生成本轮检索线索，`search.py` 在匹配案例中检索
4. 未配置模型时直接展示本地结果。配置模型后，将当前问题、有限前文和本轮命中的证据分别交给模型
5. 校验引用是否属于本轮来源。浏览器显示结论、本次检索和可点击的引用，表格与代码块独立排版

明确查找公开论文时优先走外部检索，可带发表年份范围，即使已有本地命中也会执行。OpenAlex 和 Crossref 接收日期过滤，应用统一校验返回年份。按 DOI 去重时优先保留有摘要的记录，本地模式可以直接显示公开来源清单

### 文件问答

1. 当前对话或项目有可提取文本的文件时，浏览器允许为本轮选择一份文件，在 `POST /api/ask` 提交 `file_id`
2. 服务端验证文件归属，从预览文本选择最多三段摘录。本地模式直接展示摘录，连接模型时仅将问题、选中文件名和摘录交给当前模型
3. 回答引用 `FILE-1` 并链接到摘录和文件预览。文件问答生成的回答不会被纳入后续普通模型上下文
4. Markdown 导出可以保留本轮的文件摘录和文献证据
5. 摘录可直接选入下一轮。追问可参考先前针对同一文件的至多两个问题，文件范围仍需在输入框确认

### 知识覆盖图

1. `GET /api/coverage` 根据案例配置的任务目标统计条目数，并返回对应条目编号
2. 点击覆盖图上的任务，知识库按这些编号筛选并显示支撑条目
3. 项目概览可直接打开相应任务。覆盖率表示条目数相对于预设目标的进度

### 跨学科对齐

1. 浏览器提交 `POST /api/alignment`
2. `app.py` 读取源案例和目标案例条目
3. `model_providers.py` 请求模型生成严格 JSON
4. 过滤模型中不存在的条目编号
5. 保存到 `alignments` 表，状态为「待确认」
6. 用户采纳、驳回或人工修订后保存最终结果

### 文献采集

1. 浏览器提交采集或批量扩展请求
2. `literature.py` 请求公开来源
3. 统一转换为文章或数据集记录
4. 去重后写入 `data/workspace.sqlite3`
5. 可从论文生成候选条目，审核后合并进知识库覆盖层
6. 文献列表通过 `limit` 和 `offset` 分页加载

### 外部文献 fallback

1. 本地知识库没有命中时，`external_search.py` 让模型生成英文检索查询
2. 并发查询 OpenAlex、Crossref 和 arXiv
3. 按 DOI 和标题去重，按关键词和引用数排序
4. 把最多 6 篇外部文献交给模型组织回答
5. 外部文献使用 `EXT-n` 引用并显示来源链接
6. 外部结果不会自动进入本地知识库

### 历史归档导入

1. `tools/import_archive_data.py` 只读取归档中的 SQLite 数据，不执行归档中的脚本
2. 通过 DOI、标题和条目编号去重
3. 把审核后的证据和条目写进知识库
4. 把 OpenAlex 论文写入本地文献库
5. 归档压缩包和导入备份不进入 Git

### 方法文档采集

1. 浏览器提交白名单来源和案例
2. `method_docs.py` 读取配置中的种子页面
3. 检查 robots.txt、域名、路径前缀和访问间隔
4. 抓取 HTML，提取标题、正文和允许范围内的链接
5. 保存到 `method_documents` 表，并把新增、更新和错误写入 `method_doc_runs`
6. 可从文档或批量入库页面生成候选条目，审核后合并进知识库覆盖层

## 数据库

| 文件 | 用途 |
|---|---|
| `data/knowledge-base.sqlite3` | 只读示例知识库，包含案例、条目和覆盖配置所需数据 |
| `data/workspace.sqlite3` | 可写工作台，包含项目、聊天、文件、候选、对齐、方法文档、OpenAlex 论文、采集记录和版本 |

`data/workspace.sqlite3` 首次启动时自动创建，已被 Git 忽略

服务启动时会用 SQLite 备份 API 把工作台复制到 `data/.backups/`，默认保留最近 10 份

## 前端构建

`src/client/*.js` 是直接运行的普通脚本，不参与 Node 构建

只有修改 `frontend/` 时才需要执行：

```bash
cd frontend
npm ci
npm run build
```

构建输出写入 `dist/index.html` 和 `dist/styles.css`

## 平台入口

| 平台 | 启动 | 测试 |
|---|---|---|
| Windows | `Start.cmd` | `Test.cmd` |
| macOS | `Start.command` | `Test.command` |
