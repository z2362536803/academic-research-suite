# 编程式 Connector 调用与本地 PDF 核验细节

## 1. 核心编程式接口（`<EGO_SKILLS_DIR>\ego-zotero-connector\scripts\connector.mjs`）

> `<EGO_SKILLS_DIR>` 由 `$env:ARS_EGO_SKILLS_DIR` 指定（未设置时 Windows 约定为 `D:\ego-skills`）。

在 `ego-browser` 回合中动态拼接文件 URL 导入：

```js
import path from 'node:path';
import { pathToFileURL } from 'node:url';
const egoDir = process.env.ARS_EGO_SKILLS_DIR || (process.platform === 'win32' ? 'D:\\ego-skills' : path.join(process.env.HOME || '', 'ego-skills'));
const okAbs = process.platform === 'win32' ? /^[A-Za-z]:[\\/]/.test(egoDir) : path.isAbsolute(egoDir);
if (!okAbs) throw new Error('ARS_EGO_SKILLS_DIR must be a drive-letter/root absolute path');
const {
  assessConnectorReadiness,
  connectorAction,
  diffCreatedItemKeys,
} = await import(pathToFileURL(path.join(egoDir, 'ego-zotero-connector', 'scripts', 'connector.mjs')).href);
```

### 导出函数与操作枚举

1. **`connectorAction(optionsPage, articlePage, options)`**
   - `operation: "inspect"`（只读）：返回已安装 Connector 版本、当前激活页面识别到的 `translators`（按检测顺序排列）、当前目标库/分类（支持传 `targetName` 精确匹配 `matchingTargets`）、现有 `sessionID` 与候选翻译标题。要求本地 Desktop 处于可响应状态。
   - `operation: "save"`（写入）：需显式传入 `expectedConnectorVersion`（须与 `inspect` 实际版本一致）、`expectedTranslatorID`（单篇论文 translator，拒绝仅 `webpage` 或未经选择的 `multiple`）及 `expectedTarget`。**注意：调用 `save` 属于异步派发（`saveDispatched: true`），可能已实际写入条目；禁止通过重复调用 `save` 来轮询状态**。
   - `operation: "updateSession"`（会话目标/标签更新）：针对已有匹配 `sessionID` 更新 `target` 与 `tags`；仅在发生明确的终端附件失败并核实库内状态后，才可附带 `resaveAttachments: true` 触发一次附件重存。
2. **`assessConnectorReadiness(inspectResult, pageContext)`**（只读预检）
   - 返回 `{ ready, recommendedTranslator, skipReason, detectedTranslatorsCount, writableTarget }`，其中 `writableTarget` 要求 `selectedTarget.editable` 与 `selectedTarget.filesEditable` 均为 `true`。
   - 当存在拦截/验证码/需登录（`challengeDetected` / `blocked` / `loginRequired`）、已有未结 `sessionID`、目标不可写、或仅检测到 `webpage` / `multiple` / 无有效 translator 时，返回 `ready: false` 与明确 `skipReason`。此时**不得创建临时条目**，应直接在同一已打开文章页走 `ego-literature-download` 直接下载 PDF。
3. **`diffCreatedItemKeys(beforeKeys, afterItems, { excludeKeys: [parentKey] })`**
   - 用于既有 `parentKey` 保护场景（capture-for-parent）：保存前先对目标分类或精准 DOI/标题查询记录局部 `beforeKeys`（**禁止全库翻页扫描**）；保存后在同一作用域重查并计算新生成的临时父条目 `tempKeys`（自动去重并忽略 `attachment`/`note`/`annotation`）。
   - 若生成了临时条目且需合并到原 `parentKey`，须通过受支持的本地协调命令核验 PDF、转移附件至 `parentKey` 并安全移入本地回收站（绝不删除或覆盖原 `parentKey`）。

---

## 2. 不可行路径与版本行为提醒（勿浪费回合试错）

- **工具栏图标不可用**：`ego lite` 不暴露浏览器扩展工具栏入口，且 Connector 清单无 `action.default_popup`，调用 `chrome.action.openPopup()` 必然报错失败。
- **快捷键 `Ctrl+Shift+S` 不可用**：CDP 下发的按键事件不会触发 Chromium 扩展快捷键，无法启动保存会话。
- **页面注入浮层不可用于改分类**：文章页内注入的 `dialog "保存到 Zotero"` 仅作可见观测；修改目标分类与标签必须使用 `updateSession`。
- **DOM 重置清空 `sessionDetails`**：Connector 会在页面 DOM 重新初始化时清空 `sessionDetails`，因此页面会话为空**并不证明条目未保存**；决策前必须先查询本地 Zotero 实际条目。

---

## 3. 本地 PDF 深度核验（`scripts/inspect_pdf.py`）

由独立虚拟环境 `<EGO_SKILLS_DIR>\ego-zotero-connector\.venv\Scripts\python.exe`（macOS/Linux 为 `<EGO_SKILLS_DIR>/ego-zotero-connector/.venv/bin/python`）执行（内置 `pypdf`；若使用 `--render` 输出首帧 PNG 供视觉检查，还需虚拟环境已安装 `pymupdf`）：

```powershell
& "<EGO_SKILLS_DIR>\ego-zotero-connector\.venv\Scripts\python.exe" -X utf8 "<EGO_SKILLS_DIR>\ego-zotero-connector\scripts\inspect_pdf.py" '<pdf_path>' --title "Expected Title" --doi '10.xxxx/example' --out '<out_json>'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

- 脚本校验 `%PDF-` 文件头、可解析性、非零页数、SHA-256，并在前 3 页提取文本比对 `title`（NFKC + 字母数字归一化）与 `doi`（容忍连字符前后断行空格）。
- 返回 `file_status == "valid"` 且 `identity_status == "text_match"` 才返回退出码 `0`；若遇扫描件、`unresolved` 或仅参考文献出现 DOI，须配合 `--render` 人工/视觉复核首页后再确认入库成功。
- 严禁把临时核验 JSON 或 PDF 原文提交到插件仓库 Git。
