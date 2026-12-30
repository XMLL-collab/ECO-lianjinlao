"""Offline tests for per-user settings and the docked command assistant."""

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
import commands
from preferences import Preferences, defaults, choices
import service as api


class StorageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "试用" / "preferences.json"

    def test_round_trip_both_modes_and_whitelist(self):
        prefs = Preferences(self.path)
        state = defaults()
        state.update(
            mode="gold", budget="1688.25", count="4", fee="0.85", mix="3", limit="0.115", sort="成本最低"
        )
        state["pools"]["pink"] = ["千瓦", "反冲"]
        state["pools"]["gold"] = [*api.engine.GLOVES, "突围"]
        prefs.save(dict(**state, private="secret", partner="user", chat="example"))
        data = json.loads(self.path.read_text(encoding="utf8"))
        self.assertEqual(data, {"version": 1, **state})
        self.assertEqual(Preferences(self.path).saved, state)

    def test_partial_edit_and_disk_errors(self):
        prefs = Preferences(self.path)
        prefs.save(dict(defaults(), fee="1", budget="900"))
        prefs.save(dict(defaults(), fee="2", budget=""))
        self.assertEqual(prefs.saved["fee"], "2")
        self.assertEqual(prefs.saved["budget"], "900")
        with patch("preferences.os.replace", side_effect=OSError):
            prefs.save(dict(defaults(), fee="3"))
        self.assertIn("失败", prefs.note)
        self.assertEqual(Preferences(self.path).saved["fee"], "2")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_bad_values_fall_back_independently(self):
        self.path.parent.mkdir()
        data = dict(
            defaults(),
            version=1,
            count="120",
            fee="0.79",
            limit="0.16",
            mix="4",
            mode=[],
            sort="no",
            pools={"pink": ["千瓦"], "gold": ["一代", "二代", "突围"]},
        )
        self.path.write_text(json.dumps(data), encoding="utf8")
        expected = defaults()
        expected["fee"] = "0.79"
        expected["pools"]["pink"] = ["千瓦"]
        self.assertEqual(Preferences(self.path).saved, expected)

    def test_invalid_file_and_future_version(self):
        self.path.parent.mkdir()
        for data in (b"corrupted", b"[" * 2000, b'["a"]', b"x" * 33000):
            self.path.write_bytes(data)
            self.assertEqual(Preferences(self.path).saved, defaults())
        self.path.write_bytes(b'{"version":23}')
        prefs = Preferences(self.path)
        prefs.save(dict(defaults(), fee="2"))
        self.assertEqual(self.path.read_bytes(), b'{"version":23}')


class CommandTests(unittest.TestCase):
    def test_multi_turn_and_switch(self):
        op, v = commands.parse("十粉上红，选蛇噬和反冲，预算 1500，费率 1%，配 2 炉", defaults())
        self.assertEqual((op, v["count"], v["budget"], v["fee"]), ("edit", "2", "1500", "1"))
        op, v = commands.parse("再加千瓦，最多混3池", v)
        self.assertEqual(v["pools"]["pink"], ["蛇噬", "反冲", "千瓦"])
        _, v = commands.parse("去掉反冲", v)
        op, v = commands.parse("五红刀套，选猎杀和鲍伊，磨损上限 0.12，风险最低，开始配炉", v)
        self.assertEqual(
            (op, v["mode"], v["limit"], v["sort"]), ("live", "gold", "0.12", "亏损概率最低")
        )
        self.assertEqual(v["pools"]["pink"], ["蛇噬", "千瓦"])
        self.assertEqual(v["pools"]["gold"], [*api.engine.GLOVES, "猎杀", "鲍伊"])
        op, v = commands.parse("粉上红，离线演示", v)
        self.assertEqual(
            (op, v["mode"], v["budget"], v["mix"], v["fee"]), ("demo", "pink", "1500", "3", "1")
        )

    def test_catalog_names_including_prefixes(self):
        for mode in ("pink", "gold"):
            for key in choices(mode):
                with self.subTest(key=key):
                    action, v = commands.parse(commands.MODES[mode] + "选" + key, defaults())
                    self.assertEqual(action, "edit")
                    self.assertEqual(
                        v["pools"][mode], ([] if mode == "pink" else list(api.engine.GLOVES)) + [key]
                    )

    def test_reject_partial_ambiguous_and_sensitive(self):
        state = defaults()
        for cmd in (
            "预算999，选择蛇噬和不存在，开始配炉",
            "预算-4",
            "21炉",
            "费率100%",
            "磨损0.15",
            "十粉上红，手套磨损0.12",
            "刀套，混3池",
            "预算300预算400",
            "2炉，3炉",
            "不查价，开始配炉",
            "私钥 abc",
            "A" * 28,
            "开始配炉，离线演示",
            "选蛇噬、蛇噬",
            "选蛇噬、反冲、千瓦、热潮、画廊、凤凰、古堡激战、先锋、暗影",
        ):
            with self.subTest(cmd=cmd), self.assertRaises(api.UserError):
                commands.parse(cmd, state)
            self.assertEqual(state, defaults())

    def test_chat_phrasing_and_null_network_actions(self):
        examples = {
            "帮我配一炉粉上红，预算2000，费率1%": "live",
            "运行离线演示": "demo",
            "帮我配个预算1500以内的高性价比粉上红": "live",
            "按当前参数配炉": "live",
            "五红，死手混二三代手套加猎杀，磨损0.13": "edit",
            "预算改到1500元": "edit",
            "刀套，磨损0.12以内，预算1500，配两炉": "edit",
            "查看备选 2": "备选2",
            "哪组最稳？": "safest",
            "材料清单": "inputs",
            "产物概率": "outcomes",
            "取消配炉": "cancel",
        }
        for cmd, action in examples.items():
            with self.subTest(cmd=cmd):
                self.assertEqual(commands.parse(cmd, defaults())[0], action)

    def test_compare_available_plans(self):
        rows = [
            dict(cost="900", roi_pct="9", loss_pct="41"),
            dict(cost="890", roi_pct="11", loss_pct="45"),
        ]
        for op, index in (("safest", 0), ("best", 1), ("cheapest", 1), ("备选1", 1), ("主计划1", 0)):
            self.assertEqual(commands.pick(op, rows, 1, 0)[0], index)
        for op in ("主计划2", "备选2"):
            with self.assertRaises(api.UserError):
                commands.pick(op, rows, 1, 0)


@unittest.skipUnless(sys.platform == "win32" and importlib.util.find_spec("tkinter"), "Windows desktop")
class WindowTests(unittest.TestCase):
    def setUp(self):
        import app

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.store = app.CredentialStore(self.dir / "test.dpapi")
        self.new_window = lambda: app.create(self.store)
        self.file = self.dir / "preferences.json"
        self.window = self.new_window()
        self.addCleanup(lambda: self.window.close())

    def spin(self, interval):
        start = time.monotonic()
        while time.monotonic() - start < interval or self.window.running:
            self.window.root.update()
            self.assertLess(time.monotonic() - start, 12)
            time.sleep(0.012)

    def test_idle_autosave_close_and_reopen(self):
        a = self.window
        a.partner.set("fake-id")
        a.private.set("fake-secret")
        a.budget.set("1350")
        a.fee.set("0.68")
        a.pools["pink"] = ["千瓦", "画廊"]
        a.update_pools()
        self.spin(0.72)
        self.assertEqual(Preferences(self.file).saved["budget"], "1350")
        a.chat.submit("刀套，选突围和弯刀，磨损限制0.118，最低成本")
        a.budget.set("1788")
        a.fee.set("")
        a.close()
        self.window = self.new_window()
        b = self.window
        self.assertEqual(
            (b.mode, b.limit.get(), b.budget.get(), b.fee.get()), ("gold", "0.118", "1788", "0.68")
        )
        self.assertEqual(b.sort.get(), "成本最低")
        self.assertEqual(
            b.pools, {"pink": ["千瓦", "画廊"], "gold": [*api.engine.GLOVES, "突围", "弯刀"]}
        )
        self.assertNotIn("fake", self.file.read_text(encoding="utf8"))
        self.assertNotIn("最低成本", self.file.read_text(encoding="utf8"))
        self.assertFalse(b.private.get() or b.partner.get())
        b.chat.submit("重置参数")
        self.assertEqual(Preferences(self.file).saved, defaults())

    def test_chat_input_result_and_live_dispatch(self):
        a = self.window
        with patch("socket.socket.connect", side_effect=AssertionError("No network")) as connect:
            a.chat.input.insert("1.0", "预算 1900，费率0.8%，离线演示")
            a.chat.send_btn.invoke()
            self.spin(0.4)
            self.assertTrue(a.rows)
            a.chat.submit("备选 2")
            self.assertEqual(a.selected, len(a.data["plan"]) + 1)
            a.chat.submit("哪组最稳")
            self.assertEqual(a.selected, commands.pick("safest", a.rows, len(a.data["plan"]), 0)[0])
            a.chat.submit("产物概率")
            self.assertEqual(a.tab, "outcomes")
            a.chat.submit("材料清单")
            self.assertEqual(len(a.values), 10)
            a.chat.submit("开始配炉")
            self.assertFalse(a.running)
            self.assertIn("Partner ID", a.status["text"])
            a.partner.set("demo")
            a.private.set("synthetic")
            with patch.object(
                api, "launch_job", side_effect=lambda q, *args: q.put(("error", "mock"))
            ) as worker:
                a.chat.submit("五红刀套，选猎杀，预算1800，磨损0.13")
                worker.assert_not_called()
                a.chat.submit("开始配炉")
                self.spin(0.3)
                worker.assert_called_once()
                args = worker.call_args.args
                self.assertEqual(args[2:4], ("gold", [*api.engine.GLOVES, "猎杀"]))
                self.assertEqual(str(args[4]["max_glove"]), "0.13")
                self.assertEqual(str(args[4]["fee"]), "0.008")
                self.assertEqual(args[4]["budget"], 1800)
                self.assertFalse(args[-1])
                self.assertFalse(a.chat.pending)
            connect.assert_not_called()
