# CS2 Trade-up EV

[English](#english) · [MIT](LICENSE) · [Codex Skill](skills/cs2-tradeup-ev/SKILL.md)

给定一套五件或十件的 CS2 汰换方案，计算预计磨损、期望收益和亏损概率。也可以单独查询 ECO 某款皮肤在指定磨损区间的在售价格。

**公开版范围**　只评估你提供的配方。自动选料、配方搜索、策略排序、个人库存接入和交易操作均不包含在内。

## 一分钟试用

安装 Python 3.10 或更新版本，在仓库根目录运行。离线计算只用 Python 标准库，无需账号。

```sh
python -X utf8 skills/cs2-tradeup-ev/scripts/evaluate.py skills/cs2-tradeup-ev/examples/demo.json
```

样例采用虚构数据，两个分支各有 50% 的概率。扣除示例设定的 1% 卖出费后，结果如下。

| 成本 | 毛期望 | 净期望 | 期望差额 | ROI | 亏损概率 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 110.00 | 110.00 | 108.90 | −1.10 | −1.00% | 50.00% |

复制 [示例 JSON](skills/cs2-tradeup-ev/examples/demo.json) 到仓库之外，填写自己的数据并替换命令的最后一个参数。详见 [字段和计算口径](skills/cs2-tradeup-ev/model.md)。使用者负责核实汰换资格、皮肤范围、产物清单、概率和报价。工具不验证游戏内可行性，挂价也不能保证成交。

## 可选功能 · ECO 只读查价

使用你本人的 ECO 开放平台授权。私钥保存在仓库外的本机文件中，格式为未加密的 RSA PEM。限制文件访问权限。不要将私钥、账号配置或真实库存粘贴进聊天、Issue 或提交记录。

```sh
python -m pip install -r skills/cs2-tradeup-ev/requirements.txt
```

配置环境变量 `ECO_PARTNER_ID` 和 `ECO_KEY_FILE`。后者为私钥文件路径。PowerShell 示例使用占位值。

```powershell
$env:ECO_PARTNER_ID = "YOUR_PARTNER_ID"
$env:ECO_KEY_FILE = "$HOME/.config/eco/private.pem"
python -X utf8 skills/cs2-tradeup-ev/scripts/eco_quotes.py "M4A4 | In Living Color (Minimal Wear)" 0.10 0.11
```

脚本仅请求 ECO 的 `/Api/Market/SellGoodsList`，按实际磨损筛选并按资产去重。默认最多 10 页，分页不完整时停止。结果包含 UTC 时间和在售样本。没有自动回填或自动下单。请遵守平台授权及频率限制。

## 在 Codex 中使用

将 [技能目录](skills/cs2-tradeup-ev) 整个复制到个人技能目录 `$CODEX_HOME/skills/cs2-tradeup-ev`（默认 `~/.codex/skills/cs2-tradeup-ev`），保留子目录。如果已有同名技能，请保留原版并直接使用本仓库的命令行工具。重启 Codex 后可尝试以下提示。

> 用 $cs2-tradeup-ev 运行离线示例，解释为什么两个产物等概率，仍然会有负的期望收益。

运行测试可使用 `python -m unittest discover -s tests -v`。测试不联网。

## English

A small Codex skill and Python CLI for evaluating a **supplied** five- or ten-input CS2 trade-up scenario. Run the first command above with Python 3.10+ to try the synthetic example offline. Provide a unique ID, wear range, actual wear and price for each input, plus each outcome’s name, range, probability and price. Use a fraction such as `"1/3"` for exact probabilities. Probabilities must total one.

The optional read-only ECO client needs the dependencies in the skill’s requirements file, your own `ECO_PARTNER_ID` and an `ECO_KEY_FILE` pointing to an RSA PEM outside the repository. Listings are asking prices. Verify eligibility, probability assumptions and market data independently. This project does not search recipes, access personal inventories or perform transactions.

Independent community project. MIT licensed.
