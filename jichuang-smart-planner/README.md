# Jichuang — Intelligent Startup Planner

**即创智能规划师 · 灵感有了下一步**

A local project-validation workbench for student entrepreneurs: turn an idea into a reviewed plan, execution tasks, user research, and an evidence-based retrospective.

面向大学生个人创业与小规模服务尝试，把想法整理、方案确认、任务执行、问卷、海报和复盘放进同一套本地工作台。

## 中文

### 三种模式

| 模式 | 使用方式 | 说明 |
| --- | --- | --- |
| 离线 | 下载并打开 [即创-离线工作台.html](即创-离线工作台.html) | 单文件，无需安装依赖；规则模板，不冒充真实模型 |
| DeepSeek 网页辅助 | 加载 [extension/](extension/) 浏览器扩展 | 用户登录、检查并手动发送提示词；读取回答后确认导入 |
| 可选 API | 在工作台设置兼容接口、模型与个人密钥 | 真实请求会向所选服务发送任务资料，可能产生费用 |

请下载文件到本地使用。GitHub 文件预览页不会直接运行工作台。完整的修复版下载见 [安全整理版 ZIP](packages/即创-三模式工作台_安全整理版.zip)。

### 一轮完整流程

1. 填写项目想法、目标客户、技能、预算、可用时间和目标。
2. 生成规划并核实经营事项；每周期最多三次修改，确认后锁定。
3. 生成产品说明、建议价格、服务范围和执行任务。
4. 编辑问卷，导出独立 HTML 填写页，导入受访者交回的 JSON 答卷。
5. 编辑海报文案与联系方式，选择三种主题、两种画幅，导出 PNG。
6. 记录触达、咨询、付费、收入、支出及原话反馈，复盘后开启新周期，保留旧版本。

示例 PRE QuickFix 的业务和数据为演示构造，不代表真实收入或用户成效。问卷当前采用文件发放与答卷回传；本版不提供云端回收、账户、实时多人协作或跨设备自动同步。

### 浏览器扩展

在桌面 Chrome / Edge 的扩展管理页开启开发者模式，选择“加载已解压的扩展程序”，选中本项目 `extension` 目录。点击扩展图标打开工作台。扩展尚未上架商店。

网页模式只辅助填入提示词和读取可见回答，用户自行登录、发送并确认导入。页面结构变化时可手动复制完整 JSON。独立 HTML 与扩展的存储空间不同，迁移请使用项目 JSON 备份。

### 开发与验证

源码位于 `src/`，构建产物为 `extension/` 和单文件 HTML。使用支持所选 pnpm 版本的 Node.js；本次在 Node.js 24.22.3 环境执行构建与测试。

```sh
pnpm install --frozen-lockfile
pnpm run build
pnpm test
pnpm audit --registry=https://registry.npmjs.org
```

2026-12-07 本次整理：`node build.mjs` 成功，`node tests/run.mjs` **24 项检查通过**，依赖审计返回 **No known vulnerabilities found**。原包历史结果为 21 项，不等同于本次检查。完整浏览器交互、DeepSeek 当前网页兼容性、真实 API 及手机分享仍未验证。

### 安全与隐私

- 本次检查未发现用户 API Key、访问令牌、个人邮箱、手机号、身份证号或私有主目录路径；这不是对未来输入资料的保证。
- 密钥仅存页面内存，不放入项目存储或备份；刷新、导入备份或切换项目后清空。密钥绑定 API 域名，更换服务需清除旧密钥并重新填写。
- 项目与答卷保存在浏览器 localStorage，不是加密保险库。导出的备份含项目及受访者反馈，分享前需自行审阅。
- API 模式及手动发送网页提示词会把所需资料交给对应服务。本地前端不提供服务端密钥隔离。
- 审阅范围、修补记录、依赖漏洞及限制见 [SECURITY_REVIEW.md](SECURITY_REVIEW.md)。

### 文件导航与许可

| 路径 | 内容 |
| --- | --- |
| `src/`、`tests/` | 可编辑源码与自动检查 |
| `extension/`、`即创-离线工作台.html` | 已重建的可用产物 |
| `packages/` | 修复后的完整下载包 |
| `originals/` | 原始 ZIP，保留作历史对照；含已知旧版风险，不推荐用于运行 |
| `docs/` | 原始中文说明和历史自检记录，描述原包版本 |
| `MANIFEST.json` | 文件字节数及 SHA-256 校验值 |

原创代码和文档适用 [MIT License](LICENSE)。Zod、esbuild 等第三方组件保留其许可，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## English

### What it does

Jichuang helps student entrepreneurs validate a small service or business idea. Its workflow connects a project profile, structured planning, up to three revisions per cycle, confirmation and locking, product/task generation, surveys, posters, operating records, and a retrospective. Historical cycles remain available.

Three modes share this workflow: an explicitly labeled offline rules engine, a user-controlled DeepSeek web assistant, and optional compatible Chat Completions APIs. Offline output is not presented as model inference. Demonstration figures are fictional, not evidence of business outcomes.

### Use it

Download the [updated ZIP](packages/即创-三模式工作台_安全整理版.zip), extract it, and open `即创-离线工作台.html`. GitHub's source preview does not run the app. For web assistance, load `extension/` as an unpacked desktop Chrome/Edge extension and open it from the toolbar. Log in and send messages yourself; review returned JSON before importing it. Manual copy/paste remains available.

Surveys are independent HTML files; respondents download JSON answers and return them manually. Posters are rendered locally to PNG. This edition has no hosted survey collection, accounts, real-time collaboration, or automatic cross-device synchronization. The standalone HTML and extension use separate browser storage; transfer projects through JSON backups.

### Develop and verify

Use the commands in the Chinese section. `pnpm-lock.yaml` pins the tested dependencies. On 2026-12-07, `node build.mjs` succeeded, `node tests/run.mjs` passed **24 checks**, and the official npm registry audit reported **no known vulnerabilities**. The original archive's 21 checks are historical results. Live UI, current DeepSeek DOM compatibility, real API calls, and mobile sharing were not verified.

### Security and licensing

No user credentials or personal identity/contact details were found in the inspected distribution. API keys remain in page memory, are bound to an API origin, and are cleared on backup import or project switching. Project data and responses use unencrypted browser localStorage; exported backups contain project information and feedback. API/web use sends the relevant context to the selected provider. Frontend-only key handling is not server-side isolation.

See [SECURITY_REVIEW.md](SECURITY_REVIEW.md) for findings, fixes, limitations, and the known issues retained only in the historical original ZIP. Original project code/documentation use [MIT](LICENSE); third-party licenses are preserved in [licenses/](licenses/) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
