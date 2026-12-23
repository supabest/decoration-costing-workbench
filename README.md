# 装修工程造价工作台

把图纸自动算量、清单自动套价两个系统串起来的统一入口，同时管理本地项目文件夹的资料和缺项。

## 组成

| 文件 | 作用 |
|---|---|
| `index.html` | 工作台网页，单个 HTML 文件，可直接用浏览器打开 |
| `scan_project.py` | 项目文件夹扫描脚本，只用 Python 3 标准库 |
| `rules.json` | 分类和缺项规则，改这个文件即可，不用改脚本 |
| `docs/WorkBuddy提示词.md` | 交给本地 agent 的操作提示词 |
| `docs/manifest-example.json` | 文件清单的格式示例 |

## 部署

纯静态站点，已通过 Cloudflare Pages 连接本仓库自动部署：

`https://decoration-costing-workbench.pages.dev`

每次推送到 `main` 分支，Pages 会自动重新构建并发布。部署设置：框架预设 None、构建命令留空、输出目录 `/`（根目录）。

也可直接用浏览器打开本地 `index.html` 使用。

## 工作台版块

今日任务、项目概况、图纸与算量、成本分析、询价与材料、签证与变更、投标与报价、每周复盘、项目文件。

核心约定：
- 每个单价都有来源（合同 / 类似 / 新增）和依据，入账前必须人工确认。
- 已被待签或已签签证引用的单价不能撤回。
- 偏差只提示，不自动修改基准价。
- 网页不直接修改任何文件。

## 使用

1. 打开部署后的网址，或直接双击 `index.html`。数据保存在当前浏览器（localStorage），页面里是示例数据；手机和电脑各自独立存储。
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

## 隐私

`manifest.json`、`confirmed.json`、`整理记录.csv` 含真实项目的文件名和路径，已在 `.gitignore` 里排除。建议仓库设为私有。

## 后续计划

- 接入后端数据库（Cloudflare D1 或 KV），实现手机与电脑数据同步
- 材料价库与套价系统通过 API 自动读写，不再靠复制 SQL
- 扫描结果自动同步，不再手动导入
