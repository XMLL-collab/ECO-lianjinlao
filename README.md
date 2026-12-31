# ECO-lianjinlao

**CS2 五红刀套与十粉上红自动配炉** · [English](#english) · [MIT](LICENSE) · [Codex Skill](skills/cs2-tradeup-ev/SKILL.md)

给定预算、候选材料和产物价格，自动搜索组合，计算磨损、扣费后期望、收益率和亏损概率。可用本地快照复算，也可以用自己的 ECO 开放平台账号只读查价。支持 Windows 桌面版、命令行、Codex 和本地 HTML 报告。

| 模式 | 搜索范围 | 默认设置 |
|---|---|---|
| `pink` 十粉上红 | 63 个收藏品，支持单池、双池、三池 | 最多混 2 池 |
| `gold` 五红刀套 | 目录含 4 个手套池和 10 个刀池 | 死手、二代、三代及刀料齐全，预计手套略磨 |

只处理普通版材料。目录来自固定快照，特殊相位和部分特殊发行物品未纳入。支持多炉时按顺序选料并排除已用资产。程序没有自动购买、出售、读取私人库存或执行汰换的功能。

## Windows 桌面版

**[下载 EXE · Windows x64](https://github.com/XMLL-collab/ECO-lianjinlao/releases/latest/download/ECO-lianjinlao-Windows-x64.exe)** · [使用说明](docs/windows.md) · [发布记录与 SHA-256](https://github.com/XMLL-collab/ECO-lianjinlao/releases/latest)

双击即可运行，无需安装 Python。填写自己的 ECO Partner ID，导入或粘贴 RSA 私钥，点击「一键自动配炉」。在自己的电脑上可点一次「加密保存授权」，下次打开会自动填入。需要删除时点「忘记授权」。保存使用 Windows 当前账户的 DPAPI，默认关闭。私钥仅用于本机签名，授权信息不写入报告。启动时展示虚构示例，可先离线试用。当前 EXE 未做 Windows 代码签名。

**设置一次，下次接着配。** 桌面版自动恢复预算、费率、炉数、排序、收藏品、混池数和手套磨损上限。打开右侧「配炉助手」，发送「十粉上红，蛇噬和反冲，预算1500，费率1%，配2炉」，再发送「开始配炉」。结果出来后，可追问「哪组最稳」或「产物概率」。默认使用本地中文指令，聊天记录不写入本机文件。[查看支持的指令](docs/windows.md#从右侧聊天框配炉)

**可选大模型对话。** 打开右侧「模型设置」，填入兼容 Chat Completions 的 API 地址、模型名称和密钥，测试连接后加密保存。可以连续追问、比较已有方案，或让模型拟定新的条件。点击「按此配炉」调用 ECO 查价。启用后近期对话、配炉条件和结果摘要会发给所选服务，可能产生费用。请只使用可信的接口。[查看接入与隐私说明](docs/windows.md#接入自己的大模型)

![ECO 炼金佬桌面版，离线演示数据](docs/desktop.png)

## 命令行试用

使用 Python 3.10+。在仓库根目录运行，离线演示无需网络、密钥或第三方包。

```sh
git clone https://github.com/XMLL-collab/ECO-lianjinlao.git
cd ECO-lianjinlao
python -X utf8 skills/cs2-tradeup-ev/scripts/auto_recipe.py pink --demo --count 2 --out pink.html
python -X utf8 skills/cs2-tradeup-ev/scripts/auto_recipe.py gold --demo --budget 2000 --out gold.html
```

打开 `pink.html` 或 `gold.html` 展开材料和产物。Windows 上也可以双击 [demo.cmd](demo.cmd) 生成两个演示报告。报告默认不覆盖已有文件，重跑命令时请换一个文件名。改用 `--out result.json` 可保存结构化结果，省略 `--out` 时输出 JSON 到终端。

以下为**虚构演示数据**的首炉结果，仅用于核对安装和算法。

| 模式 | 组合 | 成本 | 净期望 | ROI | 亏损概率 |
|---|---|---:|---:|---:|---:|
| 十粉 | 反冲 4 + 蛇噬 6 | 328.00 | 343.00 | 4.57% | 50.00% |
| 五红 | 死手 1 + 二代 1 + 三代 1 + 猎杀 2 | 1475.00 | 1540.68 | 4.45% | 47.10% |

`plan` 中的炉子不重料。首轮 `alternatives` 是可替换的搭配，可能与主计划或彼此共用挂单。预算按单炉计算。即使 ROI 为正，单次也可能亏损。

## 接入 ECO 在售行情

需要自行申请 ECO 开放平台权限。仅通过官方 `/Api/Market/SellGoodsList` 查询报价。安装联网依赖后，在本机配置 `ECO_PARTNER_ID` 及 `ECO_KEY_FILE`。后者指向保存在仓库外、仅本机用户可读的未加密 RSA PEM 文件。不要分享私钥、环境变量内容或真实报告。

```powershell
python -m pip install -r skills/cs2-tradeup-ev/requirements.txt
$env:ECO_PARTNER_ID = "YOUR_PARTNER_ID"
$env:ECO_KEY_FILE = "$HOME/.config/eco/private.pem"
python -X utf8 skills/cs2-tradeup-ev/scripts/auto_recipe.py pink --list
python -X utf8 skills/cs2-tradeup-ev/scripts/auto_recipe.py pink --live --pools "反冲,蛇噬,千瓦" --mix 3 --budget 1000 --out live-pink.html
python -X utf8 skills/cs2-tradeup-ev/scripts/auto_recipe.py gold --live --pools "死手,二代,三代,猎杀" --budget 2000 --out live-gold.html
```

首次联网可先选一个粉池，例如 `--pools "蛇噬"`。查询包含分页、产物估值及材料复核，可能耗时数分钟，请遵守平台限制。数据超过 30 分钟将停止本次联网估值。报价为在售挂价，价格、可用状态和交易限制可能变化。

| 选项 | 含义 |
|---|---|
| `--budget 2000` | 单炉总价上限，允许精确到分 |
| `--count 2` | 依次找两炉，默认一炉，可能少于目标 |
| `--top 5` | 首轮展示的配比数上限，含第一炉 |
| `--fee 0.01` | 示例卖出费率 1%，默认值 0 仅为假设 |
| `--sort roi` | 可选 `profit` 最大期望差额、`risk` 最低亏损概率或 `cost` 最低成本 |
| `--max-glove 0.1495` | 五红预计手套磨损上限，默认 0.14999 |
| `--mix 3` | 十粉最多混三个收藏品，可选 1、2、3 |

## 离线复算与开发

- 按 [十粉快照](skills/cs2-tradeup-ev/examples/pink.json) 或 [五红快照](skills/cs2-tradeup-ev/examples/gold.json) 准备自己的数据。将演示命令里的 `--demo` 换成 `--snapshot "文件路径"`。单件按 ID 去重，产物按 0.01 磨损档估价。报告 JSON 和行情快照用途不同。
- [算法与字段说明](skills/cs2-tradeup-ev/model.md) 介绍精确枚举、动态规划、成本和磨损剪枝、概率与估值限制。脚本只对报价齐全的方案排名，无法保证全局最优。
- [物品目录](skills/cs2-tradeup-ev/catalog.json) 含基础名称、磨损范围和涂装编号。来源及数据许可见 [第三方声明](THIRD_PARTY_NOTICES.md)。
- 旧版固定配方估值器与单品查价工具仍可使用。

```sh
python -X utf8 skills/cs2-tradeup-ev/scripts/evaluate.py skills/cs2-tradeup-ev/examples/demo.json
python -X utf8 skills/cs2-tradeup-ev/scripts/eco_quotes.py "M4A4 | In Living Color (Minimal Wear)" 0.10 0.11
python -X utf8 -m unittest discover -s tests -v
```

## 在 Codex 使用

将 [技能目录](skills/cs2-tradeup-ev) 完整复制到个人技能目录 `$CODEX_HOME/skills/cs2-tradeup-ev`，通常位于 `~/.codex/skills/cs2-tradeup-ev`。保留原技能名，已有同名私有版时请避免覆盖，可直接使用命令行。

> 用 $cs2-tradeup-ev 运行十粉演示。每炉不超过 500 元，给我两炉不重料的方案，列出期望差额和亏损概率。

## English

[Download the Windows x64 desktop app](https://github.com/XMLL-collab/ECO-lianjinlao/releases/latest/download/ECO-lianjinlao-Windows-x64.exe) or use the Python CLI. The desktop app has a Chinese interface and starts with fictional demo data. Provide your own ECO Partner ID and RSA key for live quotes. The executable is unsigned.

ECO-lianjinlao searches five-input knife/glove and ten-input classified-to-covert trade-ups. Run the two `--demo` commands above with Python 3.10+ and open the local HTML files. The bundled prices are fictional. Use `--snapshot` with your own price bands or `--live` with a selected pool list and your own ECO credentials. Live mode queries asking prices and rechecks input listings. It cannot buy or trade items. The Windows app restores your last recipe settings and supports a local Chinese command panel for search and comparison. It optionally connects to a user-configured Chat Completions endpoint. When enabled, recent messages and recipe context are sent to that provider. Model settings and ECO credentials use separate current-user DPAPI records. See the [Windows guide](docs/windows.md) for storage and removal details.

The solver enumerates small allocations and uses bounded Pareto frontiers for larger ones. Outcome probabilities are modeled by slot share and equal weights within each pool. Search is approximate and does not guarantee a profit. Preserve the existing `cs2-tradeup-ev` folder name when installing the skill. Independent community project under the MIT license.
