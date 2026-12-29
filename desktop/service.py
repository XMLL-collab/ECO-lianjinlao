"""Desktop adapter. Credentials stay in memory and never enter report data."""

import sys
import re
from pathlib import Path
from decimal import Decimal

if not getattr(sys, "frozen", False):
    sys.path.insert(
        0, str(Path(__file__).resolve().parents[1] / "skills" / "cs2-tradeup-ev" / "scripts")
    )
import auto_recipe as engine
from eco_quotes import make_client
from live import collect
from report import page

VERSION = "1.0.0"
SORT = {"收益率优先": "roi", "期望差额优先": "profit", "亏损概率最低": "risk", "成本最低": "cost"}
DEFAULTS = {"pink": ["蛇噬", "反冲"], "gold": ["死手", "二代", "三代", "猎杀", "鲍伊"]}
STAGES = {
    "inputs": "查询材料",
    "outcomes": "查询产物",
    "verify": "复核挂单",
    "search": "搜索组合",
    "rank": "计算期望",
}


class UserError(Exception):
    """Static, displayable messages only."""


class Cancelled(Exception):
    pass


def settings(budget, count, fee, sort, mix, max_glove):
    def parse(value, title, places, lo, hi):
        s = str(value).strip()
        if not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1," + str(places) + r"})?", s):
            raise UserError(f"请检查{title}的小数位和格式。")
        value = Decimal(s)
        if not Decimal(lo) <= value <= Decimal(hi):
            raise UserError(f"{title}须在 {lo} 至 {hi} 之间。")
        return value

    return dict(
        budget=parse(budget, "单炉预算", 2, "0.01", "99999999"),
        count=int(count),
        fee=parse(fee, "卖出费率", 2, "0", "99.99") / 100,
        sort=SORT[sort],
        mix=int(mix),
        max_glove=parse(max_glove, "手套磨损上限", 6, "0.07", "0.14999"),
        top=5,
    )


def credentials(partner, secret):
    if not partner.strip() or not secret.strip():
        raise UserError("请先填写 Partner ID 和 RSA 私钥，或使用离线演示。")
    if not re.fullmatch(r"[\w.-]{1,128}", partner.strip(), flags=re.ASCII):
        raise UserError("请检查 Partner ID，不要填入密钥或网址。")
    try:
        data = secret.strip().replace("\\n", "\n").encode("ascii")
        if len(data) > 32768:
            raise ValueError()
        return make_client(partner.strip(), data)
    except Exception:
        raise UserError(
            "私钥格式无效。请使用 ECO 的未加密 RSA 私钥，支持完整 PEM 或纯 Base64。"
        ) from None


def error_message(exc):
    if isinstance(exc, UserError):
        return str(exc)
    if isinstance(exc, (ValueError, RuntimeError)):
        message = str(exc)
        if "30 minutes" in message:
            return "采价超过 30 分钟，请减少收藏品或刀池后重试。"
        if "Duplicate input" in message:
            return "行情中出现重复资产，请稍后重试。"
        if "First three" in message:
            return "连续三个市场查询失败，请检查网络、代理和 ECO 授权后再试。"
        if "ECO rejected" in message:
            return "ECO 拒绝了请求，请检查授权、白名单或调用频率。"
        if "connection" in message or "HTTP" in message:
            return "无法连接 ECO，请检查网络和代理设置。"
    return "本次计算未完成，请检查参数与 ECO 返回的数据，稍后重试。"


def demo(mode, config):
    doc = engine.read(engine.ROOT / "examples" / (mode + ".json"))
    report = engine.solve(mode, doc["inputs"], doc["quotes"], **config)
    report.update(source="synthetic demo", pools=DEFAULTS[mode], removed=0, skipped=0)
    return report


def run_live(fetch, mode, pools, config, cancel, progress):
    skipped = 0

    def check():
        if cancel.is_set():
            raise Cancelled()

    def monitored(params):
        check()
        try:
            result = fetch(params)
        except RuntimeError as exc:
            check()
            if "ECO rejected" in str(exc):
                raise UserError(error_message(exc)) from None
            raise
        check()
        return result

    def notify(stage, i, n, name):
        nonlocal skipped
        check()
        if stage == "skip":
            skipped += 1
            progress(f"跳过 {skipped} 项不完整报价", None)
        elif stage == "changed":
            progress(f"{i} 件挂单已变动，重新筛选", None)
        else:
            progress(f"{STAGES[stage]}   {i} / {n}", (i - 1) / max(1, n))

    report = collect(monitored, mode, pools, config, notify=notify, check=check)
    check()
    report["skipped"] = skipped
    return report


def launch_job(queue, cancel, mode, pools, config, partner, secret, offline):
    def update(status, fraction):
        queue.put(("progress", status, fraction))

    try:
        if offline:
            report = demo(mode, config)
        else:
            fetch = credentials(partner, secret)
            secret = partner = ""
            report = run_live(fetch, mode, pools, config, cancel, update)
        if cancel.is_set():
            raise Cancelled()
        queue.put(("result", report))
    except Cancelled:
        queue.put(("cancel",))
    except Exception as exc:
        queue.put(("error", error_message(exc)))
