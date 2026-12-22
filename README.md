# 装修工程造价工作台

把图纸自动算量、清单自动套价两个系统串起来的统一入口，同时管理本地项目文件夹的资料和缺项。

## 组成

| 文件 | 作用 |
|---|---|
| `index.html` | 工作台网页，单个 HTML 文件，可直接用浏览器打开 |
| `scan_project.py` | 项目文件夹扫描脚本，只用 Python 3 标准库 |
| `rules.json` | 分类和缺项规则，改这个文件即可，不用改脚本 |
| `wrangler.jsonc` | Cloudflare Workers 部署配置（静态站点 + D1 绑定） |
| `src/worker.js` | 云同步 API：`GET/PUT /api/state` |
| `schema.sql` | D1 状态表结构，首次部署时执行一次 |
| `docs/WorkBuddy提示词.md` | 交给本地 agent 的操作提示词 |
| `docs/manifest-example.json` | 文件清单的格式示例 |

## 工作台版块

今日任务、项目概况、图纸与算量、成本分析、询价与材料、签证与变更、投标与报价、每周复盘、项目文件。

核心约定：
- 每个单价都有来源（合同 / 类似 / 新增）和依据，入账前必须人工确认。
- 已被待签或已签签证引用的单价不能撤回。
- 偏差只提示，不自动修改基准价。
- 网页不直接修改任何文件。

## 使用

1. 打开部署后的网址（支持云同步），或直接双击 `index.html`（仅本机存储）。页面里是示例数据。
2. 扫描项目文件夹（macOS 用 `python3`，Windows 用 `python`）：

   ```bash
   python3 scan_project.py "/path/to/项目文件夹" --rules rules.json --out "/path/to/项目文件夹/manifest.json"
   ```

3. 在工作台「项目文件」版块点「导入文件清单」，选择生成的 `manifest.json`。
4. 在「整理建议」里勾选认可的几条，复制整理指令，保存为 `confirmed.json`，先预演再执行：

   ```bash
   python3 scan_project.py "/path/to/项目文件夹" --apply confirmed.json --dry-run
   python3 scan_project.py "/path/to/项目文件夹" --apply confirmed.json
   ```

脚本默认只读。只有 `--apply` 才会移动文件，并且只移动 `confirmed.json` 里列出的文件，不覆盖同名文件，拒绝项目文件夹之外的路径，每次移动记录到 `整理记录.csv`。

## 云同步（Cloudflare D1）

默认数据只存在当前浏览器。要让手机和电脑看到同一份数据，需要先配置 D1，再在两端填同一个同步码。

### 首次配置（一次性）

1. 在 Cloudflare 控制台创建 D1 数据库：Workers & Pages → D1 → Create database，名称填 `decoration-costing-workbench`。
2. 把创建后显示的 **Database ID** 复制到 `wrangler.jsonc`，替换 `REPLACE_WITH_YOUR_D1_DATABASE_ID`。
3. 初始化表结构（只需执行一次）：

   ```bash
   npx wrangler d1 execute decoration-costing-workbench --file=./schema.sql --remote
   ```

4. 提交并推送到 GitHub，Cloudflare Workers Builds 会自动重新部署。
5. 验证 API：浏览器打开 `https://你的域名/api/state?code=testcode&ping=1`，返回 `{"ok":true,...}` 即正常。

### 日常使用

1. 在「项目概况 → 云同步码」填一个 4–64 位字母、数字、下划线或连字符组成的码，例如 `wb-8fk2p9qa`。**离开输入框后**自动读取云端；留空则退回仅本机存储。
2. 手机打开同一个网址，填**同一个同步码**，即可看到同一份数据。
3. 每次改动会先写本机 localStorage，再防抖上传到 D1；页面底部显示同步状态。
4. 如果两端同时改了数据，底部会出现「用云端」和「覆盖云端」两个按钮，由你决定，不会静默覆盖。

注意事项：
- 同步码相当于共享密钥，不要填太简单；知道码的人可以读写这份数据。
- 本地双击 `index.html` 用 `file://` 打开时无法调用 `/api/state`，不会同步；必须用部署后的网址。
- 云端不可用时页面仍可正常使用，只是状态显示「云端未连接（仅本机）」。

## 推荐的项目文件夹结构

```
项目文件夹/
├─ 01图纸/
├─ 02成本分析/
├─ 03报价/
├─ 04材料价格/
└─ 05变更签证/
   └─ QZ-003-阳台防水增补/    签证单、变更图、现场照片、计量表
```

文件命名建议：`序号-编号-简要内容-日期`，例如 `03-QZ-003-阳台防水增补-20261219.pdf`。

## 网页与脚本的接口

只有 `manifest.json`，格式标记为 `zj-manifest/1`，字段见 `docs/manifest-example.json`。新增字段只增不改，不删除、不改名。

云同步 API 只有 `/api/state`：

| 方法 | 请求 | 返回 |
|---|---|---|
| `GET` | `/api/state?code=同步码` | `{data, updated_at}`；无数据返回 404 |
| `PUT` | `/api/state?code=同步码`，body `{data, baseRev}` | `{ok, updated_at}`；版本冲突返回 409 |

## 隐私

`manifest.json`、`confirmed.json`、`整理记录.csv` 含真实项目的文件名和路径，已在 `.gitignore` 里排除。建议仓库设为私有。

工作台状态以 JSON 明文存在 D1，请只填必要的项目数据，不要把敏感凭据写进去。

## 后续计划

- 材料价库与套价系统通过 API 自动读写，不再靠复制 SQL
- 扫描结果自动同步（Cloudflare R2 或 Worker 接口），不再手动导入
