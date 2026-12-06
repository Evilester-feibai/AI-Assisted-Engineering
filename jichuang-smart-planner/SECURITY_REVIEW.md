# Security review / 安全检查

Date / 日期：2026-12-07

## Scope / 范围

Checked the original ZIP's full 24-entry inventory, editable sources, compiled extension, standalone HTML, manifest permissions, and bundled documentation. Checked API requests, key handling, browser storage, backup imports/exports, HTML interpolation, survey export escaping, web-page integration, and dependency advisories. The reference competition PDF was read locally only and is excluded from this repository and all release archives.

检查原 ZIP 的全部 24 个条目，以及源码、构建产物、扩展权限、存储、备份和外发行为。参考 PDF 仅本地阅读，未纳入仓库或发布包。

## Findings and fixes / 发现与修复

1. **No embedded user secrets found / 未发现内置用户秘密。** Pattern scans and source inspection found no user API key, access token, private key, personal mailbox, mobile number, identity number, or user-home path. Public provider/documentation URLs and synthetic test fixtures are not user credentials. Third-party copyright notices retain their authors' public attribution.
2. **Cross-provider key reuse / 跨服务密钥沿用风险：已修复。** Previously, importing a backup could replace the API endpoint without clearing the current in-memory key. A later user-triggered API request could send that key to the imported endpoint. The updated app clears keys on backup import/project replacement, binds each key to its API origin, rejects cross-origin reuse, and requires re-entry when changing providers. This is a potential exposure path, not evidence of an actual past leak.
3. **Zod dependency advisory：已更新。** The installed original dependency Zod 3.25.76 was flagged for resource-exhaustion risk under [GHSA-mrhx-c7xc-m3w5](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5). Updated to 4.6.7, adapted record validation, rebuilt both deliverables, and reran tests.
4. **esbuild dependency advisory：已更新。** The old range resolved to esbuild 0.27.7, flagged under [GHSA-g7r4-m6w7-qqqr](https://github.com/advisories/GHSA-g7r4-m6w7-qqqr) for file reading via the Windows development server. This project only uses the bundler/test builder and does not start that server. Updated to 0.28.2 and pinned versions in the lockfile.
5. **Third-party notices / 许可补齐。** Bundled JS contains Zod; license notices are retained under `licenses/`. Original package notices were incomplete, so the updated distribution includes these notices.

## Verification / 验证

Performed in this chat, rather than inferred from the historical self-check:

```text
Original package: node tests/run.mjs -> 21 checks passed
Updated source:   node build.mjs -> Built standalone HTML and Manifest V3 extension.
Updated source:   node tests/run.mjs -> 24 checks passed
Updated source:   pnpm audit --registry=https://registry.npmjs.org -> No known vulnerabilities found
```

Added checks cover API-key origin/port binding, rejection of URL credentials/query parameters/remote HTTP, and dropping extra key fields during backup parsing. Existing checks cover output/task matching, script escaping, state gates, backup restoration, extension permissions and a mocked browser bridge.

新增检查覆盖密钥域名/端口绑定、接口 URL 限制和备份额外密钥字段剔除。已有测试覆盖脚本转义、状态约束、任务匹配和模拟扩展消息。已重新构建单文件 HTML 与扩展，避免只修源码。

## Remaining boundaries / 保留边界

- No penetration test, exhaustive secret detector, live browser/DeepSeek integration, or real API call was performed. A clean scan/audit does not prove absence of all vulnerabilities.
- localStorage and exported project/answer files are not encrypted. They can contain user-entered personal information; do not publish your runtime backups.
- API calls and manually sent web prompts disclose the selected task context to the chosen provider. Review the endpoint and content before sending. Keys entered into this frontend cannot be isolated from a compromised local page/device.
- The extension has fixed DeepSeek access plus optional API-host permissions; optional `https://*/*` declarations are not an automatic grant to every host. Runtime requests are made for the selected API origin.
- The historical ZIP under `originals/` is byte-for-byte archival material and retains the old dependency/key-handling risks above. Use the expanded current files or the updated ZIP under `packages/`.

原始 ZIP 仅作历史核对，不作为推荐运行入口。此次未观察到已经发生的用户信息泄露。
