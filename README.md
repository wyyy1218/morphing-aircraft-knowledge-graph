# 变构飞行器领域知识图谱抽取系统

面向变构飞行器设计与控制文献的领域知识图谱自动抽取、质控与浏览系统。  
*Domain knowledge graph extraction and Neo4j browser for morphing aircraft design and control literature.*

## 功能概览

- 九份领域 PDF 的页级解析、文本清洗、句子切分与领域词典构建
- 实体与关系抽取、归一化、三元组过滤及金标准评测
- 导出 Neo4j 批量导入 CSV，并提供 FastAPI + Vue 图谱浏览与证据追溯

## 环境要求

- Python 3.10+
- Neo4j 5.x（导入与后端 API，默认 `bolt://localhost:7687`）
- Node.js 20+（仅运行前端时需要）

## 快速开始

在项目根目录（本文件所在目录）安装 Python 依赖：

```bash
pip install -r requirements.txt
```

若已克隆仓库且仅需查看最终图谱或启动 Web 应用，可直接使用随仓库提供的 `data/` 与 `outputs/entities_final.csv`、`outputs/relations_final.csv`，无需重新跑完整流水线。

前端（可选）：

```bash
cd app/frontend_vue
npm install
```

## 完整流水线

预处理、抽取、质控、Neo4j 导出与一致性检查的命令顺序见 [docs/run_order.md](docs/run_order.md)。

核心步骤示例：

```bash
python src/pipeline/extract_pdf_text.py
python src/pipeline/extract_d002_enhanced.py
python src/pipeline/clean_text.py
python src/pipeline/split_sentences.py
python src/pipeline/build_dictionary.py
python src/pipeline/extract_entities.py
python src/pipeline/extract_relations.py
python src/pipeline/normalize_entities.py
python src/pipeline/filter_triples.py
python src/pipeline/evaluate_extraction.py
python src/graph/export_neo4j_csv.py
python src/quality/write_final_graph_statistics.py
python src/quality/check_final_consistency.py
```

质控与关系回补脚本为可选步骤，详见 `docs/run_order.md`。

## 目录结构

| 路径 | 说明 |
|------|------|
| `config/` | 语料、实体/关系类型与抽取规则配置 |
| `data/` | 页级/句级语料与领域词典（原始 PDF 需自备，见下） |
| `annotation/` | 金标准 `entity_gold.csv`、`relation_gold.csv` |
| `src/pipeline/` | 预处理与抽取主线 |
| `src/quality/` | 质控、回补与统计脚本 |
| `src/graph/` | Neo4j CSV 导出与导入 |
| `app/backend_fastapi/` | 图谱查询 API |
| `app/frontend_vue/` | 图谱浏览前端 |
| `outputs/` | 抽取结果与 Neo4j 导入文件 |
| `docs/` | 运行顺序、字段说明与源码索引 |

## 数据说明

- `data/raw_pdf/`：九份原始 PDF 不在仓库中（控制体积）。文件名见 `config/corpus_config.yaml`；复现页级解析时需自行放入该目录。若仅复现抽取与评测，可使用已有的 `data/raw_text/`、`data/clean_text/`、`data/sentences/`。
- `models/LTP-small/`：可选中文 NLP 模型目录占位；当前抽取主线使用词典、规则与 jieba，未强制依赖 LTP。

## 关键输出

| 文件 | 说明 |
|------|------|
| `outputs/entities_final.csv` | 最终实体表 |
| `outputs/relations_final.csv` | 最终关系表 |
| `outputs/neo4j_nodes.csv` / `neo4j_relationships.csv` | Neo4j 批量导入 |
| `outputs/evaluation_ablation_strict.csv` | 金标准 strict 消融评测 |
| `outputs/final_graph_statistics.md` | 图谱统计摘要 |

当前最终图谱规模：**750** 个实体、**1864** 条关系（21 类关系类型）。导出文件行数：`entities_final.csv`: 750，`relations_final.csv`: 1864，`neo4j_nodes.csv`: 750，`neo4j_relationships.csv`: 1864。

## Web 应用

配置 Neo4j 连接（勿将密码写入仓库）：

```bash
set NEO4J_URI=bolt://localhost:7687
set NEO4J_USER=neo4j
set NEO4J_PASSWORD=你的密码
```

后端：

```bash
cd app/backend_fastapi
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Windows 也可执行 `.\run_backend.ps1`。健康检查：`GET http://127.0.0.1:8000/health`。

前端：

```bash
cd app/frontend_vue
npm run dev
```

默认开发地址：`http://127.0.0.1:5173`。主要 API：`/stats`、`/entity/search`、`/entity/{name}/neighbors`、`/path`、`/evidence`。

## 注意事项

- 关系类型为 **21 类**；证据绑定在抽取与归一阶段完成，不单独增加文档级关系边类型。
- D002 扫描页需先运行 `extract_d002_enhanced.py`，再运行 `clean_text.py`（清洗默认读取 `pdf_pages_enhanced.csv`）。
- 候选表与质控日志仅用于过程说明；权威结果为 `entities_final.csv` 与 `relations_final.csv` 各一份。

## 文档

- [docs/run_order.md](docs/run_order.md) — 流水线命令顺序
- [docs/source_code_file_description.md](docs/source_code_file_description.md) — 各脚本输入输出
- [docs/data_field_dictionary.md](docs/data_field_dictionary.md) — CSV 字段说明
- [annotation/annotation_guideline.md](annotation/annotation_guideline.md) — 金标准标注规范

## 许可

本项目采用 [MIT License](LICENSE)。语料 PDF 版权归原作者所有，本仓库仅提供处理脚本与抽取结果，不包含原始 PDF 文件。
