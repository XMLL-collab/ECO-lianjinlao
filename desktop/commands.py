"""Local Chinese recipe commands. Only explicit request verbs may start ECO lookup."""

from copy import deepcopy
from decimal import Decimal
import re
import unicodedata

from preferences import checked, checked_pools, choices, defaults
import service as api

MODES = {"pink": "十粉上红", "gold": "五红刀套"}
NUMBER = r"([0-9]+(?:\.[0-9]+)?)"
LINK = r"(?:设为|改为|调到|改到|调为|设置为|改成|调成|控制在|不超过|最多|上限|到|为|是|=|<=|≤|:)?"
RULES = (
    ("limit", r"(0\.[0-9]+)(?:以内|以下)?(?:手套)?磨损"),
    ("fee", r"(?:卖出费率|手续费率?|费率)" + LINK + NUMBER + "%?"),
    ("budget", r"(?:单炉预算|预算|成本|单炉)" + LINK + r"[¥￥]?" + NUMBER + "(?:元|块)?(?:以内|以下)?"),
    ("limit", r"(?:手套)?磨损(?:限制|上限)?" + LINK + NUMBER + "(?:以内|以下)?"),
    ("mix", r"(?:最多混池数|混池数|最多混|混)" + LINK + NUMBER + "池?"),
    ("count", r"(?:计划炉数|炉数)" + LINK + NUMBER + "炉?"),
    ("count", r"(?:计划|配|做|跑|来)" + LINK + NUMBER + "炉"),
    ("count", NUMBER + "炉"),
    ("budget", r"[¥￥]?" + NUMBER + "(?:元|块)(?:以内|以下)?"),
    ("budget", NUMBER + "以内"),
)
SORT_WORDS = {
    "收益率优先": (
        "收益率优先",
        "收益率最高",
        "高收益率",
        "高性价比",
        "性价比优先",
        "roi优先",
        "最高roi",
    ),
    "期望差额优先": ("期望差额优先", "期望优先", "利润优先", "高期望", "利润最高"),
    "亏损概率最低": (
        "亏损概率最低",
        "风险最低",
        "低风险",
        "稳一点",
        "更稳",
        "亏损率最低",
        "稳点",
        "稳一些",
        "风险低一点",
    ),
    "成本最低": ("成本最低", "最低成本", "便宜一点", "省钱优先"),
}
ACTIONS = {
    "live": (
        "开始配炉",
        "一键自动配炉",
        "自动配炉",
        "帮我配炉",
        "重新配炉",
        "实时配炉",
        "联网配炉",
        "开始查价",
        "查实时行情",
        "开始查询",
        "继续配炉",
        "按当前参数配炉",
        "再配一遍",
        "重新查价",
        "再配一次",
    ),
    "demo": ("运行离线演示", "离线演示", "演示配炉", "试跑演示", "跑演示", "演示"),
}
DIRECT = {
    "help": ("帮助", "怎么用", "可以说什么", "你会什么", "示例"),
    "settings": ("当前参数", "查看参数", "现在的参数", "我的参数", "当前配置", "参数"),
    "reset": ("恢复默认", "恢复默认参数", "重置参数"),
    "cancel": ("停止", "取消", "取消配炉", "停止配炉"),
    "clear": ("清空对话", "清空聊天"),
    "result": (
        "当前方案",
        "看结果",
        "分析一下",
        "配炉结果",
        "查看结果",
        "解释结果",
        "结果怎么样",
        "这炉怎么样",
        "结果",
    ),
    "inputs": ("材料", "配方", "配比", "查看配方", "有哪些材料", "查看材料", "材料清单", "要买什么"),
    "outcomes": ("产物", "查看产物", "产物概率", "能出什么", "出货概率"),
    "safest": ("哪组最稳", "哪个最稳", "哪组亏损概率最低", "风险最低的是哪组"),
    "best": ("哪组收益率最高", "哪组收益最高", "哪个收益率最高", "哪组最赚"),
    "cheapest": ("哪组最便宜", "哪个最便宜", "哪组成本最低"),
}
UNRECOGNIZED = "没能完整识别，参数保持不变。可发送「帮助」查看写法，或用左侧选择范围。"


def sensitive(text):
    return bool(
        re.search(
            r"私钥|密钥|secret|partner.?id|api.?key|private.?key|[A-Za-z0-9+/=_-]{24,}", text, re.I
        )
    )


def summary(state):
    pink = state["mode"] == "pink"
    pools = "、".join(state["pools"][state["mode"]])
    limit = f"最多混 {state['mix']} 池" if pink else f"手套磨损 ≤ {state['limit']}"
    return (
        f"{MODES[state['mode']]} · {state['count']} 炉\n"
        f"每炉 ¥{state['budget']} · 费率 {state['fee']}%\n"
        f"{pools}\n{limit} · {state['sort']}"
    )


def parse(message, current):
    """Return one action and a validated copy. Never apply partial commands."""
    if sensitive(message) or len(message) > 180:
        raise api.UserError("请只发送简短的配炉要求，授权请填在左侧。")
    text = unicodedata.normalize("NFKC", message).lower()
    # Keep word boundaries between numbers, e.g. “预算1500 2炉”.
    text = re.sub(r"(?<=[0-9])\s+(?=[0-9])", ",", text)
    text = re.sub(r"\s+|[。!?]", "", text).strip(",")
    text = re.sub(
        r"[一二两三四五六七八九十](?=炉|池)",
        lambda m: str("零一二三四五六七八九十".index(m[0].replace("两", "二"))),
        text,
    )
    for op, words in DIRECT.items():
        if text in words:
            return op, defaults() if op == "reset" else deepcopy(current)
    if re.fullmatch(r"(?:看|查看|选)?(?:备选|主计划)[1-9][0-9]?", text):
        return re.sub("^(?:查看|看|选)", "", text), deepcopy(current)
    args = {}

    def assign(key, value):
        if key in args and args[key] != value:
            raise api.UserError("同一个参数出现了不同要求，请保留一个值。")
        args[key] = value

    if re.search(r"不要|不查|别|不配|取消|暂停|禁止|不需要|先不", text):
        raise api.UserError(UNRECOGNIZED)
    text = re.sub(r"帮我(?:配|做|来)(?:一个|个)", "帮我配1炉", text)
    text = re.sub(r"(?<=炉)的", "", text)
    text = re.sub(r"(?:以内|以下)的", "以内", text)
    for op, items in reversed(ACTIONS.items()):
        for word in sorted(items, key=len, reverse=True):
            if word in text:
                assign("action", op)
                text = text.replace(word, ",")
    if re.search(r"帮我(?:配|做|跑)[0-9]+炉", text) and "action" not in args:
        assign("action", "live")
    if "配炉" in text:
        assign("action", "live")
        text = text.replace("配炉", ",")
    for mode, pattern in [
        ("pink", r"十粉上红|(?<![0-9])10粉上红|粉上红|十粉|(?<![0-9])10粉"),
        ("gold", r"五红刀套|(?<![0-9])5红刀套|刀套|五红|(?<![0-9])5红"),
    ]:
        if re.search(pattern, text):
            assign("mode", mode)
            text = re.sub(pattern, ",", text)
    text = re.sub(r"(?<=\d)块钱", "元", text)
    for key, pattern in RULES:

        def take(match):
            assign(key, checked(key, match[1]))
            return ","

        text = re.sub(pattern, take, text)
    for sort, words in SORT_WORDS.items():
        for word in words:
            if word in text:
                assign("sort", sort)
                text = text.replace(word, ",")
    if "limit" in args or "刀池" in text or "死手" in text:
        assign("mode", "gold")
    if "mix" in args or "收藏品" in text:
        assign("mode", "pink")
    add = bool(re.search("再加|加上|追加|加入", text))
    drop = bool(re.search("去掉|移除|删掉", text))
    if add and drop:
        raise api.UserError("请分两次发送添加和移除要求。")
    has_pool_word = bool(re.search("收藏品|刀池|选池|只选|再加|加上|追加|加入|去掉|移除|删掉", text))
    if args.get("mode") == "gold":
        text = re.sub(
            r"死手(?:混|加)?二三代手套(?:加刀|加)?|二三代手套|二代和三代手套|二代手套|三代手套|死手|二代|三代",
            "",
            text,
        )
    text = re.sub(
        r"帮我|麻烦|请|切换到|切到|换成|改成|改为|设为|调整为|设置|再加|加上|追加|加入|去掉|移除|删掉|选池|只选|选择|选用|只用|选取|切换为|优先按|收藏品|刀池|排序按|排序|然后|并且|按照|使用|模式|查询范围|范围|池子",
        "",
        text,
    )
    text = re.sub(r"[,、+;/和与用选按并:及的把给]", "", text)

    # Match longest catalog names first, including the official quoted operation names.
    def read_names(mode):
        aliases = {}
        for key in choices(mode):
            name = unicodedata.normalize("NFKC", key).lower().strip("“”")
            aliases[name] = key
            if name.endswith("大行动"):
                aliases[name[:-3]] = key
            if name.endswith("武器箱"):
                aliases[name[:-3]] = key
        rest = text.replace("“", "").replace("”", "")
        names = []
        ordered = sorted(aliases, key=len, reverse=True)
        while rest:
            key = next((a for a in ordered if rest.startswith(a)), None)
            if key is None:
                return None
            names.append(aliases[key])
            rest = rest[len(key) :]
        return names

    mode = args.get("mode", current["mode"])
    names = read_names(mode)
    if names is None and "mode" not in args:
        other = "pink" if mode == "gold" else "gold"
        names = read_names(other)
        mode = other
    if names is None or (not names and has_pool_word):
        raise api.UserError(UNRECOGNIZED)
    updated = deepcopy(current)
    if names:
        assign("mode", mode)
        fixed = list(api.engine.GLOVES) if mode == "gold" else []
        previous = current["pools"][mode][len(fixed) :]
        if add:
            names = previous + [name for name in names if name not in previous]
        if drop:
            names = [name for name in previous if name not in names]
        updated["pools"][mode] = checked_pools(mode, fixed + names)
    if not args:
        raise api.UserError(UNRECOGNIZED)
    op = args.pop("action", "edit")
    updated.update(args)
    return op, updated


def explain(row, label, source):
    return (
        f"{source} · {label}\n"
        + " + ".join(f"{k}×{v}" for k, v in row["counts"].items())
        + f"\n成本 ¥{row['cost']} · 净期望 ¥{row['net_ev']}"
        + f"\n期望差额 ¥{row['expected_profit']}"
        + f"\n收益率 {row['roi_pct']}% · 亏损概率 {row['loss_pct']}%"
    )


def pick(op, rows, main, selected):
    if not rows:
        raise api.UserError("当前没有完整方案。可以提高预算、调整选池或先运行离线演示。")
    if op in ("best", "cheapest", "safest"):
        field = {"best": "roi_pct", "cheapest": "cost", "safest": "loss_pct"}[op]
        selected = (max if op == "best" else min)(
            range(len(rows)), key=lambda i: Decimal(rows[i][field])
        )
    if op.startswith(("主计划", "备选")):
        selected = int(re.search(r"\d+", op)[0]) - 1
        if op.startswith("备选"):
            selected += main
        elif selected >= main:
            raise api.UserError("没有这组主计划，请查看中间的方案列表。")
        if selected >= len(rows):
            raise api.UserError("没有这组备选，请查看中间的方案列表。")
    title = "主计划 " + str(selected + 1) if selected < main else "备选 " + str(selected - main + 1)
    return selected, title
