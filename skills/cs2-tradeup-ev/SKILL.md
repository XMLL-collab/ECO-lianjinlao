---
name: cs2-tradeup-ev
description: Evaluate an explicit CS2 trade-up scenario with five or ten inputs, normalized wear, expected value and loss probability, or look up ECOSteam asking prices for a specified market and float range. 适用于已给定的 CS2 汰换配方估值和 ECO 细磨损查价。
---

# CS2 汰换估值

以下相对路径以本技能目录为基准。区分离线估值和联网查价。仅在用户要求查行情时访问 ECO。不要请求用户在对话里粘贴私钥、令牌或登录信息。

## 评估给定方案

用 `python -X utf8 scripts/evaluate.py examples/demo.json` 运行虚构示例。分析实际方案时把参数换成用户提供的 JSON 文件。读取 [字段与口径](model.md) 核对输入、概率和报价。价格要用同一币种。不要把样例中的概率或价格套到真实配方。

计算器不判断汰换资格，不内置收藏品和相位概率。先核实材料可用性、各皮肤的磨损上下界和完整产物清单。若缺少任一结果或相关报价，说明缺口，不能把缺价置零或只给剩余分支重新分配概率。对未验证的假设明确标注情景估算。

报告成本、扣费后期望、差额、ROI、亏损概率和各分支的磨损。把期望与单次结果分开说明。接近品相边界时标出精度风险。

## 查询 ECO 在售报价

使用者自行在本机配置 `ECO_PARTNER_ID` 和 `ECO_KEY_FILE` 后，可用以下命令查询一个英文市场全名。不要打印环境变量或读取私钥内容到对话。

```sh
python -X utf8 scripts/eco_quotes.py "M4A4 | In Living Color (Minimal Wear)" 0.10 0.11
```

报告 UTC 查询时间、区间、有效样本数与价格。查无结果或分页不完整时保留缺价。挂单可能变动。同一市场的不同涂装编号应分别核实，不能据此推断稀有相位概率。查询不含购买、出售或执行汰换。
