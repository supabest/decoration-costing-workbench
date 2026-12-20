# 装修工程造价工作台：交给 WorkBuddy 的提示词

## 分工

| 谁 | 做什么 |
|---|---|
| 工作台网页（装修工程造价工作台.html） | 显示项目、清单、签证、报价；导入文件清单 manifest.json，显示各类资料和缺项，生成"整理指令" |
| 扫描脚本（scan_project.py + rules.json） | 在你电脑上只读扫描项目文件夹，按规则分类、查缺项，生成 manifest.json；确认后才移动文件 |
| WorkBuddy | 运行脚本、按你的实际情况调整规则、定期扫描、执行你确认过的整理 |

两边只靠一个文件对接：manifest.json（格式标记 `zj-manifest/1`）。网页不读你的文件内容，脚本不改网页。

## 附件清单（交给 WorkBuddy 的文件）

1. scan_project.py：扫描和整理脚本，只用 Python 标准库
2. rules.json：分类和缺项规则，可直接改
3. 装修工程造价工作台.html：工作台网页
4. manifest.json（示例）：用来对照格式

## 提示词 A：第一次部署

```
我有一个装修工程造价工作台（装修工程造价工作台.html），配套一个项目文件夹扫描脚本。请帮我在这台电脑上部署并跑通。

附件：scan_project.py、rules.json、manifest.json（示例）。

请按顺序做：
1. 把 scan_project.py 和 rules.json 放在同一个文件夹，例如 D:\造价工具\。
2. 确认电脑上有 Python 3.8 以上。没有的话告诉我，不要自己改系统设置。
3. 询问我项目文件夹的路径（例如 D:\造价\白云新城），不要猜。
4. 先只列出这个项目文件夹的目录结构和文件名，给我看，不要移动或改动任何文件。
5. 运行：python scan_project.py "项目文件夹路径" --rules rules.json --out manifest.json
6. 把终端输出的摘要（文件数、缺项数、整理建议数）和 manifest.json 的保存路径告诉我。
7. 提醒我：到工作台的「项目文件」版块，点「导入文件清单」选择这个 manifest.json。

安全要求：
- 第一次运行只读，不要加 --apply。
- 不要删除任何文件，不要覆盖任何文件。
- 如果需要安装 openpyxl（用来读 Excel 表头），先问我；不装也能运行。
```

## 提示词 B：日常扫描（每天或每次资料有变化时）

```
请重新扫描我的项目文件夹，生成最新的 manifest.json。

项目文件夹：【填路径】
命令：python "D:\造价工具\scan_project.py" "【项目文件夹路径】" --rules "D:\造价工具\rules.json" --out "【项目文件夹路径】\manifest.json"

跑完后请只汇报三件事：
1. 比上次新增了哪些文件、少了哪些文件；
2. 现在缺哪些资料（图纸、成本分析、报价、材料价格、各个变更签证）；
3. 有没有整理建议。
不要移动或删除任何文件。
```

## 提示词 C：执行我确认过的整理

工作台「项目文件」版块的"整理建议"里，勾选你认可的几条，点"复制已确认的整理指令"，内容形如：

```json
{ "moves": [ { "from": "配电箱询价-华兴.pdf", "to": "04材料价格/配电箱询价-华兴.pdf" } ] }
```

然后发给 WorkBuddy：

```
请把下面这段 JSON 保存为项目文件夹里的 confirmed.json，然后：
1. 先预演：python scan_project.py "项目文件夹路径" --apply confirmed.json --dry-run
2. 把预演结果给我看。我说"执行"之后，才运行：python scan_project.py "项目文件夹路径" --apply confirmed.json
3. 执行后告诉我移动了哪些文件，并确认项目文件夹里生成了「整理记录.csv」。
4. 再运行一次扫描，生成新的 manifest.json。

（把工作台「复制已确认的整理指令」得到的 JSON 原文贴在这里。必须贴实际内容，不能留空或保留这行说明。）

规则：只移动 JSON 里列出的文件；目标位置已有同名文件时不覆盖；路径不在项目文件夹内的一律拒绝。
```

## 提示词 D：按我的实际情况调整规则

```
请根据我的项目文件夹实际情况，修改 rules.json（不要改 scan_project.py）。

我的情况：
- 文件夹结构：【粘贴目录截图或文字，例如 项目根/图纸、项目根/成本、…】
- 文件命名习惯：【例如 签证单叫"XX签证单-日期.pdf"】
- 每类资料必须齐全的清单：
  图纸需要：【例如 平面、天花、地面、立面、水电点位……】
  变更签证每份需要：【例如 签证单、变更图、现场照片、计量表】
  报价需要：【……】

要求：
1. 只改 rules.json 里的目录名、aliases、keywords、ext、required、classify。
2. 改完后用我的真实项目文件夹扫描一次，把「缺项」结果列给我，我来核对是不是准确。
3. 如果有文件被误判（明明有却报缺），告诉我是哪个文件、哪条规则，并给出修改建议。
```

## 提示词 E：继续优化工作台网页

```
附件是我的装修工程造价工作台（单个 HTML 文件）。请在不破坏现有功能的前提下继续优化。

必须保持的约定：
1. 每个单价都有来源（合同/类似/新增）和依据，入账需要人工确认；已被待签或已签签证引用的单价不能撤回。
2. 所有"让文件或数据发生变化"的操作，必须先给我确认，网页本身不直接改文件。
3. 网页与脚本的接口只有 manifest.json（schema 为 "zj-manifest/1"）。如果需要新增字段，只能增加，不能删除或改名；同时更新 scan_project.py 和导入逻辑 importManifest()。
4. 配色保持淡雅冷静的办公风格：单一钢蓝主色，红/绿/黄只用于状态，不加底纹和渐变。
5. 手机和电脑宽度都要正常显示，页面不能横向滚动。
6. 外部脚本和字体只能用 cdnjs、jsdelivr、unpkg、Google Fonts；页面里不能用 alert/confirm。

本次要优化的内容：【例如：把「项目文件」里的缺项直接关联到今日任务；给报价版本加对比；……】

做完后请自己打开页面测一遍：导入示例 manifest.json、勾选整理建议、复制指令，并告诉我改了哪些地方。
```

## 提示词 F：以后让工作台自动读取（规划，先不做）

```
我想把手工导入 manifest.json 改成自动同步。请先给我一个方案，不要直接改。

现状：本地脚本生成 manifest.json；网页通过「导入文件清单」手工读取；我的算量和套价系统部署在 Cloudflare（D1 + Worker）。

请评估并给出方案：
1. 扫描脚本把 manifest.json 上传到 Cloudflare（R2 或 D1），按项目编号存放；
2. 在现有 Worker 上加一个只读接口，网页用它读取最新清单；
3. 项目编号怎样在算量系统、套价系统、工作台之间统一；
4. 访问权限怎么做（用现有的登录和角色）；
5. 脚本怎样定时运行（Windows 任务计划程序或同类）。
每一项写清楚要改哪些文件、风险是什么、先做哪一步。
```

## manifest.json 字段说明

| 字段 | 含义 |
|---|---|
| schema | 固定为 `zj-manifest/1`，网页靠它判断是不是正确的清单 |
| generated_at | 生成时间，超过 3 天网页会提示重新扫描 |
| project.name / root | 项目文件夹名称和路径 |
| categories[] | 五类目录：key、label、dir、exists、file_count、last_modified、files、required（必备项是否找到）、missing（缺哪些） |
| visas[] | 每个 QZ-xxx 签证一条：code、dir、required（签证单、变更图纸、现场照片、计量表是否齐）、missing |
| unclassified[] | 不在分类目录里的文件 |
| suggestions[] | 整理建议：from、to、reason，只是建议，不会自动执行 |
| warnings[] | 命名不规范、缺目录、同名冲突等提示 |

## 规则的几个要点（rules.json）

- 关键字只在分类目录之内的路径里匹配，目录名本身（如 02成本分析）不参与。
- 签证单可以靠文件名规范识别：符合"序号-编号-内容-日期"的文档（如 03-QZ-003-阳台防水增补-20261219.pdf）算作签证单。
- 变更签证按 QZ-三位数字 分组，建议每份签证单独一个子文件夹：`05变更签证/QZ-003-阳台防水增补/`。
- 脚本默认只读。只有加 `--apply confirmed.json` 才会移动文件，并写入「整理记录.csv」。

## 补充：macOS，以及 agent 访问不到你电脑文件时

如果 WorkBuddy 运行在沙箱里（看不到你电脑上的文件），它不能直接执行命令，流程变成：**它给命令，你在终端运行，把输出贴回去，它负责核对**。这样反而更稳，因为每一步都经过你的手。

macOS 用 `python3`，路径用绝对路径。下面以工具放在 `~/Documents/GitHub/workbench`、项目在 `~/Documents/造价/项目名` 为例，请按实际路径修改。

**扫描（只读）：**

```bash
TOOL="$HOME/Documents/GitHub/workbench"
PROJ="$HOME/Documents/造价/项目名"
python3 "$TOOL/scan_project.py" "$PROJ" --rules "$TOOL/rules.json" --out "$PROJ/manifest.json"
```

**执行整理（先预演，确认后再执行）：** 把 `你的JSON内容` 换成工作台复制出的 JSON。

```bash
cat > "$PROJ/confirmed.json" <<'EOF'
你的JSON内容
EOF
python3 "$TOOL/scan_project.py" "$PROJ" --apply "$PROJ/confirmed.json" --dry-run
# 看过预演输出没问题，再运行下面这句：
python3 "$TOOL/scan_project.py" "$PROJ" --apply "$PROJ/confirmed.json"
```

把终端输出贴给 agent，让它核对三件事：只移动了 JSON 里列出的文件；没有覆盖同名文件；没有路径超出项目文件夹。
