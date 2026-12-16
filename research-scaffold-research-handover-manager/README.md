# Research Scaffold — Research Handover Manager

**科研支架——科研交接管理管家**

A local research workbench that connects evidence review with traceable research handovers. / 面向本机的科研工作台，将证据核查结果沉淀为可追溯的科研交接记录。

[中文](#中文说明) · [English](#english)

## 中文说明

### 科研交接版 2.0

**[下载工作台 ZIP](packages/科研支架_科研交接版2.0.zip)** · [浏览源码与使用说明](workbench/) · [版本清单](MANIFEST.json)

本版新增发送前选材、首轮后台任务、逐条引文检查、按事实比较双模型意见、PDF 报告和人工编辑写回。解压后使用启动脚本，核对左下角“科研交接版 2.0”。原参赛包和历史证据保留在下方。更新时请先关闭旧服务并备份 var 文件夹。

[Download the 2.0 workbench](packages/科研支架_科研交接版2.0.zip) · [Source and verification](workbench/). The original competition artifacts below are unchanged.

### 项目定位

帮助接手项目的研究者理解研究目标、当前进展、已有证据及下一步行动，并辅助复验异常结果：区分假设、设计与数据操作方面的疑点，证据不足时明确补证需求。材料整理、归档和基础分析服务于这一交接与复验流程。

文档分析版支持目录、ZIP、表格和研究文档导入、首轮简报、单模型或双模型审阅、只读证据回查，以及 Word、Markdown、JSON 报告导出。核查发现经人工审阅后可写回交接记录，供后续研究者继续使用。

### 参赛归档文件

五份原文件均保留原名及原始字节，按用途归档。压缩包保留完整内容，下载解压后使用。

| 分类 | 文件 | 用途 |
| --- | --- | --- |
| 程序包 | [文档分析版 ZIP](packages/科研支架_文档分析版%20(1).zip) | 工作台源码、启动器、离线 HTML、使用说明与验证资料 |
| 公开案例 | [NOAA 导入包](examples/NOAA_公开科研交接案例_导入包.zip) | 两站 GHCN-Daily 数据、字段说明、任务、论文及来源记录 |
| 项目正文 | [最终匿名正文 PDF](docs/科研支架_最终版_匿名正文.pdf) | 系统与案例介绍 |
| 复核资料 | [最终正文与复核资料 ZIP](evidence/科研支架_最终版_正文与复核资料.zip) | 正文、公开案例、匿名化运行记录和独立复核脚本 |
| 原始运行 | [复验 JSON](evidence/复验-25855b7f680a.json) | 单独提供的原始复验记录；与包内匿名化记录分别保留 |

文件大小与 SHA-256 见 [MANIFEST.json](MANIFEST.json)。程序包内随附的旧版介绍 PDF 与单独的最终正文并存；阅读最终稿请使用上表的最终匿名正文。

### 参赛原版快速开始

1. 下载程序包 ZIP，完整解压至可写目录。
2. 安装 Python 3.10 或更新版本，推荐 3.11 / 3.12。
3. 在解压后的“科研支架_文档分析版”目录，Windows 双击 `启动工作台.cmd`；macOS 双击 `启动工作台.command`；Linux 可运行 `sh 启动工作台.command`。
4. 首次启动需要联网安装依赖，启动器会创建专用运行环境。浏览器打开本机地址，通常为端口 8765，以启动窗口显示为准。
5. 在工作台导入 NOAA 案例 ZIP，或导入自己的研究材料。详细配置见程序包中的 `开始使用.md`。

也可从解压目录执行：

```sh
python runtime/launcher.py
```

直接打开 `通用项目离线版.html` 可进行浏览器本地文件核查。完整 AI 文档分析、服务端模型连接和跨会话保存使用工作台。AI 功能需自行配置兼容模型接口及密钥，本地模拟流程不需要模型密钥。不要将个人密钥或私人研究材料提交到仓库。

### 独立复核与验证范围

解压“最终正文与复核资料”ZIP，进入其顶层目录执行：

```sh
python 复核/复核.py
```

该脚本只用 Python 标准库，比较两站 2021—2023 年 PRCP、TMAX、TMIN 的原始 `.dly` 与 CSV，检查数值、标记和原件位置。此次整理实际复跑结果：**6,570 条记录、0 个字段差异、288 条 `MFLAG=T`**。`T` 是测量标记，`VALUE` 为整数；微量降水不能简单解释为无降水。

工作台应用测试在安装依赖后，从程序包的解压目录执行：

```sh
cd runtime
python -m unittest discover -s ../验证资料/tests -v
```

此次归档复跑了独立案例复核，未重新运行完整应用测试或真实模型评测。冻结评分和模型输出按原件保留。模型疑点需与后续独立复核的纠正一起阅读；意见一致、引文可定位均不能替代科学验证。模型通常只接收所选局部摘录。当前工作台为本机使用设计，无多用户鉴权。

### 许可

原创代码与文档采用 [MIT License](LICENSE)。第三方数据、论文和依赖保留各自的许可及引用要求，详见 [第三方资料说明](THIRD_PARTY_NOTICES.md)。MIT 不会重新授权参考论文等第三方材料。

## English

### Purpose and workflow

Research Scaffold helps an incoming researcher understand a project's goals, progress, evidence, and next steps. It also supports re-verification of unexpected findings: review assumptions and design alongside possible data or operational errors, and state what evidence is missing. Organization and basic analysis support this workflow.

The document-analysis edition imports folders, ZIP archives, tables, and research documents; prepares initial briefs; supports single-model, two-model, and local mock review; locates evidence with read-only tools; and exports Word, Markdown, and JSON reports. Human-reviewed findings can become future handover records.

### Package guide

- `packages/`: complete runnable document-analysis release, including source code, launchers, offline HTML, guide, and validation materials.
- `examples/`: importable public NOAA/GHCN-Daily case with original sources, derived CSV, documentation, reference paper, and provenance.
- `docs/`: final anonymous project report.
- `evidence/`: complete final report/verification bundle and the separately supplied original review JSON.
- [MANIFEST.json](MANIFEST.json): sizes and SHA-256 checksums for all five original inputs.

Original filenames and bytes are preserved. Download and extract the ZIP archives to use their complete contents. The older report bundled with the workbench is retained; use `docs/` for the final report. Original and anonymized run records remain separate artifacts.

### Run locally

Download the workbench ZIP from `packages/` and extract it. Install Python 3.10+ (3.11 / 3.12 recommended). In its extracted top-level directory, open the platform launcher or run:

```sh
python runtime/launcher.py
```

First launch creates a dedicated environment and downloads dependencies. Follow the printed local URL, normally port 8765. Import the NOAA ZIP from `examples/` to explore the public case. See the bundled `开始使用.md` guide for configuration.

The standalone HTML supports local browser file checks. Use the full workbench for server-side AI analysis and persistent projects. Configure your own compatible model endpoints and credentials for AI features, or use local mock mode. Keep personal API keys and private materials out of Git.

### Reproduce the audit

Extract the final verification bundle from `evidence/`, enter its top-level directory, and run:

```sh
python 复核/复核.py
```

This standard-library-only script checks the two stations' 2021–2023 PRCP/TMAX/TMIN records against the original `.dly` files, including numeric values, flags, and source positions. The audit rerun during this organization checked **6,570 records, 0 field mismatches, and 288 `MFLAG=T` flags**. `T` belongs to the measurement flag; `VALUE` is numeric. Trace precipitation is not equivalent to ordinary zero precipitation.

Application tests are included in the workbench; after installing dependencies, run the unittest command above from its `runtime` directory. This organization did not rerun the full application suite or a live-model evaluation. Archived scores and model outputs remain historical evidence. Model agreement and located quotations do not establish scientific correctness. Models receive selected excerpts; human review and independent checks remain necessary. This local workbench has no multi-user authentication.

### License and sources

Original project code and documentation use the [MIT License](LICENSE). Third-party datasets, publications, and dependencies retain their own terms and attribution requirements. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Inclusion does not imply endorsement by NOAA or any source organization.
