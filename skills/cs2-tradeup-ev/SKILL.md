---
name: cs2-tradeup-ev
description: Search CS2 five-red knife and glove or ten-pink trade-up recipes, calculate wear and expected return, or check ECOSteam listings. 用于 ECO-lianjinlao 五红刀套、十粉上红、自动配炉、指定方案估值和 ECO 磨损分档查价。
---

# ECO-lianjinlao

按任务选择脚本。下面的相对路径以本技能目录为基准。需要字段、估算与搜索限制时读 [模型说明](model.md)。

## 搜索配方

- 用户要五红刀套时选 `gold`，十粉上红选 `pink`。用 `python -X utf8 scripts/auto_recipe.py pink --list` 查看当前目录的可用池名。
- 说明或试用时用 `python -X utf8 scripts/auto_recipe.py pink --demo --count 2`。仅供演示，价格是虚构的。
- 用户提供行情快照时，用 `--snapshot 文件路径` 代替 `--demo`。仅当用户要实时行情且本机有 ECO 授权时使用 `--live --pools "反冲,蛇噬"`。五红示例为 `gold --live --pools "死手,二代,三代,猎杀"`。
- 用 `--budget` 设单炉预算，`--count` 设炉数，`--sort` 支持 roi、profit、risk、cost。按需要保存到新的 HTML 或 JSON 文件，避免覆盖已有结果。
- 只将 `plan` 视为可连续使用的方案，`alternatives` 可能重料。报告注明来源、采价时间、费用假设、配比、成本、净期望、差额和亏损概率。若使用剪枝或报价有缺口，需说明范围。不要声称全市场最优或保证成交。

## 单炉和单品

已给出完整的材料、产物、概率、价格时，用 `python -X utf8 scripts/evaluate.py examples/demo.json` 中的文件参数替换为实际方案。缺价分支不能按零填补或重新分配概率。

查询单一市场可用 `python -X utf8 scripts/eco_quotes.py "M4A4 | In Living Color (Minimal Wear)" 0.10 0.11`。报告有效样本数和时间。

联网前由使用者在本机配置 `ECO_PARTNER_ID` 和 `ECO_KEY_FILE`，并安装 requirements.txt。不要在对话中索取、读取或展示密钥。程序只读查价，不代为买卖或执行汰换。
