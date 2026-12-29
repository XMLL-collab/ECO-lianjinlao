"""Static HTML report suitable for a local file. No remote assets or scripts."""

from html import escape
from fractions import Fraction


def cell(v):
    return escape(str(v), quote=True)


def table(labels, rows):
    head = "".join(f"<th>{cell(a)}</th>" for a in labels)
    body = "".join("<tr>" + "".join(f"<td>{cell(v)}</td>" for v in row) + "</tr>" for row in rows)
    return (
        f"<div class='scroll'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def card(row, title):
    name = " · ".join(f"{cell(k)} × {n}" for k, n in row["counts"].items())
    inputs = table(
        ["来源", "原料", "磨损", "单价", "编号", "复核 UTC"],
        [
            (i["pool"], i["zh"], i["wear"], i["price"], i["id"], i.get("verified_utc", "—"))
            for i in row["inputs"]
        ],
    )
    outputs = table(
        ["来源", "产物", "概率", "预测磨损", "报价", "扣费后", "报价 UTC"],
        [
            (
                o["pool"],
                o["zh"],
                format(float(Fraction(o["p"])), ".3%"),
                o["wear"] or "原版",
                o["price"],
                o["net"],
                o.get("quoted_utc", "—"),
            )
            for o in row["outcomes"]
        ],
    )
    metrics = [
        ("成本", "cost"),
        ("净期望", "net_ev"),
        ("期望差额", "expected_profit"),
        ("ROI", "roi_pct"),
        ("亏损概率", "loss_pct"),
    ]
    numbers = "".join(
        f"<div>{label}<b>{cell(row[k])}{'%' if k.endswith('_pct') else ''}</b></div>"
        for label, k in metrics
    )
    return f"""<article><p>{title}</p><h2>{name}</h2><div class="numbers">{numbers}</div>
    <details open><summary>材料清单 · {len(row['inputs'])} 件</summary>{inputs}</details>
    <details><summary>全部产物 · {len(row['outcomes'])} 个分支</summary>{outputs}</details></article>"""


def page(report):
    mode = "十粉上红" if report["mode"] == "pink" else "五红刀套"
    body = "".join(card(r, f"计划 {j}") for j, r in enumerate(report["plan"], 1))
    if not body:
        body = "<article>没有通过筛选和完整估值的主计划，请检查预算、池、报价和复核信息。</article>"
    if report["alternatives"]:
        body += "<h2>首轮备选</h2><p>可能与计划或其他备选共用材料，只能择一。</p>"
        body += "".join(card(r, f"备选 {j}") for j, r in enumerate(report["alternatives"], 1))
    stats = report["stats"]
    source = {
        "synthetic demo": "虚构演示行情",
        "offline snapshot, unverified": "离线快照，未验在售",
        "ECO asks": "ECO 在售挂价",
    }.get(report["source"], report["source"])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>ECO-lianjinlao · {mode}</title>
    <style>
    *{{box-sizing:border-box}}body{{max-width:1120px;margin:auto;padding:22px;color:#1e3543;background:#eef3f6;font:15px/1.55 system-ui,sans-serif;font-variant-numeric:tabular-nums}}
    header,article{{border-radius:16px;margin-bottom:22px;padding:24px;background:white}}header{{background:#103341;color:white}}
    h1,h2,p{{margin:4px 0 10px}}header small{{color:#a2f4d7}}.numbers{{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:12px;padding:14px 0}}
    b{{font-size:21px;display:block;color:#09665e}}details{{border-top:1px solid #dee8ed;padding:10px 0}}
    summary{{cursor:pointer;font-weight:600}}.scroll{{overflow:auto}}table{{width:100%;border-collapse:collapse;white-space:nowrap;margin-top:10px;font-size:14px}}
    th,td{{text-align:left;padding:8px;border-bottom:1px solid #dee8ed}}th{{background:#f3f7fa}}
    @media(max-width:600px){{body{{padding:10px}}header,article{{padding:15px}}h2{{font-size:18px}}}}
    </style><body><header><small>ECO-lianjinlao · {cell(source)}</small><h1>{mode}</h1>
    <p>单炉预算 {cell(report['budget'])}　完整估值 {stats.get('priced',0)} 组　缺价 {stats.get('unpriced',0)} 组　使用剪枝的配比 {stats.get('pruned_allocations',0)} 组</p>
    <p>按槽位占比与池内等权估算。结果取决于报价和筛选范围，未锁定挂单，无法保证成交或收益。</p>
    </header>{body}</body></html>"""
