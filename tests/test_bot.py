"""Offline tests: no window access, no mouse or keyboard input."""
import json
import unittest
from pathlib import Path

import numpy as np

from match_clock import MatchClock
from vision import available, matches, phase, select_slot

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "screens.json").read_text(encoding="utf-8-sig"))
TEMPLATES = ROOT / CONFIG["templates"]


def load_templates():
    refs = {}
    for f in TEMPLATES.glob("*.npz"):
        with np.load(f, allow_pickle=False) as d:
            refs[f.stem] = (d["patch"][:, :, ::-1].astype("int16"), tuple(d["xy"]), tuple(d["size"]))
    return refs


REFS = load_templates()


def frame(*names):
    """Blank 1920x1080 frame with the given templates pasted at their positions."""
    w, h = REFS["board"][2]
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    for n in names:
        patch, (x, y), _ = REFS[n]
        rgb[y:y + patch.shape[0], x:x + patch.shape[1]] = patch.astype(np.uint8)
    return rgb


class TemplateConfigTest(unittest.TestCase):
    def test_required_templates_exist(self):
        for name in ("normal", "queue", "accept", "board", "surrender", "result", "leave"):
            self.assertIn(name, REFS, f"missing {name}.npz")

    def test_all_templates_same_resolution(self):
        sizes = {n: r[2] for n, r in REFS.items()}
        self.assertEqual(len(set(sizes.values())), 1, sizes)

    def test_patches_inside_screen(self):
        for name, (patch, (x, y), (w, h)) in REFS.items():
            self.assertTrue(0 <= x and x + patch.shape[1] <= w and 0 <= y and y + patch.shape[0] <= h, name)

    def test_config_geometry(self):
        w, h = REFS["board"][2]
        x, y, r, b = CONFIG["walk_rect"]
        self.assertTrue(0 <= x <= r < w and 0 <= y <= b < h)
        dx, dy = CONFIG["available_offset"]
        for a, k in CONFIG["slot_centers"]:
            self.assertTrue(1 <= a + dx < w - 1 and 1 <= k + dy < h - 1)
        self.assertGreaterEqual(CONFIG["surrender_after_minutes"], 10)

    def test_controller_loads_refs(self):
        import controller  # needs pywin32; validates the real loader too
        refs = controller.load_refs(TEMPLATES)
        self.assertEqual(set(refs), set(REFS))
        for name, (_, xy, size) in refs.items():
            # ctypes SetCursorPos rejects numpy ints, so coordinates must be plain int.
            self.assertTrue(all(type(v) is int for v in xy + size), name)

    def test_click_passes_plain_ints(self):
        from unittest import mock
        import controller
        user = mock.Mock()
        box = (np.int64(100), np.int64(50), np.int64(2020), np.int64(1130))
        with mock.patch.object(controller, "USER", user), \
             mock.patch.object(controller, "bounds", lambda h: box), \
             mock.patch.object(controller.win32gui, "WindowFromPoint", lambda p: 7):
            self.assertTrue(controller.click(7, box, (np.int64(10), np.int64(20)), False))
        x, y = user.SetCursorPos.call_args.args
        self.assertEqual((x, y), (110, 70))
        self.assertIs(type(x), int)
        self.assertIs(type(y), int)
        # move event, then press and release (left button)
        flags = [c.args[0] for c in user.mouse_event.call_args_list]
        self.assertEqual(flags, [1, 2, 4])

    def test_click_waits_between_press_and_release(self):
        from unittest import mock
        import controller
        events = []
        user = mock.Mock()
        user.mouse_event.side_effect = lambda f, *a: events.append(("mouse", f))
        box = (0, 0, 1920, 1080)
        with mock.patch.object(controller, "USER", user), \
             mock.patch.object(controller, "bounds", lambda h: box), \
             mock.patch.object(controller.win32gui, "WindowFromPoint", lambda p: 7), \
             mock.patch.object(controller.time, "sleep", lambda s: events.append(("sleep", s))):
            controller.click(7, box, (5, 5), True)
        down = events.index(("mouse", 8))
        self.assertEqual(events[down + 1][0], "sleep")
        self.assertEqual(events[down + 2], ("mouse", 16))

    def test_controller_requires_surrender_and_result(self):
        import shutil
        import tempfile
        import controller
        for missing in ("surrender", "result"):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as tmp:
                for f in TEMPLATES.glob("*.npz"):
                    if f.stem != missing:
                        shutil.copy(f, tmp)
                with self.assertRaises(SystemExit):
                    controller.load_refs(Path(tmp))

    def test_find_ignores_padded_title(self):
        import os
        from unittest import mock
        import controller
        c = {"window_title": "TFT", "process_exe": controller.psutil.Process().exe()}
        with mock.patch.object(controller.win32gui, "EnumWindows", lambda cb, _: cb(42, None)), \
             mock.patch.object(controller.win32gui, "IsWindowVisible", lambda h: True), \
             mock.patch.object(controller.win32gui, "GetWindowText", lambda h: "TFT  "), \
             mock.patch.object(controller.win32process, "GetWindowThreadProcessId", lambda h: (0, os.getpid())):
            hwnd, proc = controller.find(c)
        self.assertEqual(hwnd, 42)
        self.assertEqual(proc.pid, os.getpid())

    def test_game_popup_in_front_counts_as_focus(self):
        from unittest import mock
        import controller
        pids = {1: 500, 2: 500, 3: 900}  # 1 = game window, 2 = game popup, 3 = other app
        with mock.patch.object(controller.win32process, "GetWindowThreadProcessId", lambda h: (0, pids[h])):
            for fg, expected in ((1, True), (2, True), (3, False), (0, False)):
                with mock.patch.object(controller.win32gui, "GetForegroundWindow", lambda: fg):
                    self.assertEqual(controller.has_focus(1), expected, fg)

    def test_debug_screenshots_are_capped(self):
        import tempfile
        from unittest import mock
        import controller
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "debug"
            folder.mkdir()
            for i in range(5):
                (folder / f"waiting-2026010{i}-000000.png").write_bytes(b"x")
            with mock.patch.object(controller, "DEBUG", folder), mock.patch.object(controller, "DEBUG_KEEP", 3):
                controller.save_debug(np.zeros((10, 10, 3), dtype=np.uint8))
            self.assertEqual(len(list(folder.glob("waiting-*.png"))), 3)

    def test_surrender_and_stuck_minutes(self):
        self.assertEqual(CONFIG["surrender_after_minutes"], 10)
        self.assertEqual(CONFIG["stuck_minutes"], 10)

    def test_watchdog_progress_rules(self):
        import controller
        clock = MatchClock(10)
        p = controller.stuck_progress
        self.assertTrue(p("home", None, clock))         # first real screen
        self.assertTrue(p("mode", "home", clock))       # moved on
        self.assertFalse(p("home", "home", clock))      # same screen again
        self.assertFalse(p("waiting", "home", clock))   # flicker / unknown
        self.assertTrue(p("board", "queue", clock))     # in a match
        clock.decide("board", 0)
        self.assertTrue(p("waiting", "board", clock))   # still in the match
        self.assertTrue(p("leave", "board", clock))
        clock.decide("again", 700)                      # back out: watchdog active again
        self.assertFalse(p("again", "again", clock))

    def test_watchdog_never_restarts_a_possible_match(self):
        import controller
        for last in ("home", "mode", "queue", "again"):
            self.assertTrue(controller.may_restart(last), last)
        for last in (None, "accept", "board", "leave", "settings"):
            self.assertFalse(controller.may_restart(last), last)

    def test_restart_closes_game_and_its_launcher_only(self):
        from unittest import mock
        import controller

        def fake(exe, parent=None):
            p = mock.Mock()
            p.exe.return_value = exe
            p.parent.return_value = parent
            return p
        riot = fake(r"C:\Riot Games\Riot Client\RiotClientServices.exe")
        launcher = fake(r"C:\Riot Games\Teamfight Tactics\Live\TFTClient.exe", riot)
        game = fake(r"C:\Riot Games\Teamfight Tactics\Live\TFT\Binaries\Win64\TFTClient-Win64-Shipping.exe", launcher)
        self.assertEqual(controller.game_processes(game), [game, launcher])

        with mock.patch.object(controller.psutil, "wait_procs", return_value=([], [])):
            controller.stop_client(game)
        game.terminate.assert_called_once()
        launcher.terminate.assert_called_once()
        riot.terminate.assert_not_called()


class PhaseTest(unittest.TestCase):
    def test_each_screen(self):
        cases = {
            ("board",): "board",
            ("normal", "queue"): "queue",
            ("home",): "home",
            ("accept", "match_label"): "accept",
            ("settings",): "settings",
            ("mode",): "mode",
            ("leave", "result"): "leave",
            (): "waiting",
            ("leave",): "waiting",  # leave without the result banner is ignored
            ("confirm",): "confirm",
            ("settings", "surrender", "confirm"): "confirm",  # dialog wins over the menu behind it
            ("again",): "again",
        }
        for names, expected in cases.items():
            with self.subTest(names=names):
                self.assertEqual(phase(frame(*names), REFS), expected)

    def test_wrong_resolution_never_matches(self):
        small = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.assertFalse(matches(small, REFS["board"]))
        self.assertEqual(phase(small, REFS), "waiting")

    def test_small_noise_still_matches(self):
        rgb = frame("board").astype("int16")
        rgb += np.random.default_rng(0).integers(-4, 5, rgb.shape)
        self.assertEqual(phase(np.clip(rgb, 0, 255).astype(np.uint8), REFS), "board")


    def test_animated_glow_still_matches(self):
        # Light sweep across the button background: brightness gradient over the patch.
        rgb = frame("normal", "queue").astype("int16")
        patch, (x, y), _ = REFS["queue"]
        h, w = patch.shape[:2]
        glow = np.linspace(30, 0, h)[:, None, None] + np.linspace(0, 25, w)[None, :, None]
        rgb[y:y + h, x:x + w] += glow.astype("int16")
        rgb = np.clip(rgb, 0, 255).astype(np.uint8)
        self.assertEqual(phase(rgb, REFS), "queue")

    def test_greyed_buy_xp_still_board(self):
        # "購買經驗值" greys out when gold < 4; the text shape is unchanged.
        rgb = frame("board").astype("float32")
        patch, (x, y), _ = REFS["board"]
        rgb[y:y + patch.shape[0], x:x + patch.shape[1]] *= 0.55
        self.assertEqual(phase(rgb.astype(np.uint8), REFS), "board")

    def test_other_template_content_does_not_match(self):
        # Paste each template where another one is expected: must never match.
        names = sorted(REFS)
        for a in names:
            for b in names:
                pa, pb = REFS[a][0], REFS[b][0]
                if a == b or pa.shape != pb.shape:
                    continue
                rgb = frame()
                _, (x, y), _ = REFS[b]
                rgb[y:y + pa.shape[0], x:x + pa.shape[1]] = pa.astype(np.uint8)
                self.assertFalse(matches(rgb, REFS[b]), (a, b))

    def test_shifted_content_does_not_match(self):
        # The right image a few pixels off (e.g. a different screen layout) is rejected.
        for name, (patch, (x, y), _) in REFS.items():
            rgb = frame()
            rgb[y + 6:y + 6 + patch.shape[0], x + 9:x + 9 + patch.shape[1]] = patch.astype(np.uint8)
            with self.subTest(name=name):
                self.assertFalse(matches(rgb, REFS[name]))


class RealHudTest(unittest.TestCase):
    """Real pixels from the current game HUD (tests/fixtures/hud_board.png, cut at 250,900).
    If a patch moves the HUD again, these fail before a live run does."""

    def setUp(self):
        from PIL import Image
        hud = np.asarray(Image.open(ROOT / "tests" / "fixtures" / "hud_board.png").convert("RGB"))
        self.rgb = frame()
        self.rgb[900:900 + hud.shape[0], 250:250 + hud.shape[1]] = hud

    def test_board_recognised(self):
        self.assertEqual(phase(self.rgb, REFS), "board")

    def test_all_five_shop_slots_found(self):
        self.assertEqual(available(self.rgb, CONFIG), {0, 1, 2, 3, 4})


class RealSurrenderTest(unittest.TestCase):
    """Real pixels of the current settings menu (fixture cut at 500,130). The window grew in a
    patch: title moved up and the surrender button down 60 px, so Esc led nowhere."""

    def setUp(self):
        from PIL import Image
        menu = np.asarray(Image.open(ROOT / "tests" / "fixtures" / "settings_menu.png").convert("RGB"))
        self.rgb = frame()
        self.rgb[130:130 + menu.shape[0], 500:500 + menu.shape[1]] = menu

    def test_settings_and_surrender_found(self):
        self.assertEqual(phase(self.rgb, REFS), "settings")
        self.assertTrue(matches(self.rgb, REFS["surrender"]))


class ShopTest(unittest.TestCase):
    def test_price_icon_detection(self):
        rgb = frame("board")
        dx, dy = CONFIG["available_offset"]
        for i in (0, 3):
            x, y = CONFIG["slot_centers"][i]
            rgb[y + dy - 3:y + dy + 4, x + dx - 3:x + dx + 4] = (230, 190, 60)  # gold coin
        self.assertEqual(available(rgb, CONFIG), {0, 3})

    def test_select_slot_skips_blocked(self):
        self.assertEqual(select_slot({1, 2}, {1}), 2)
        self.assertIsNone(select_slot({1}, {1}))


class KeyPressTest(unittest.TestCase):
    def test_config_defaults(self):
        self.assertEqual(CONFIG["key_interval"], [5, 15])
        self.assertEqual(CONFIG["key_weights"], {"d": 1, "f": 5})

    def test_d_to_f_ratio_is_about_1_to_5(self):
        import random
        import controller
        random.seed(1)
        picks = [controller.pick_key({"d": 1, "f": 5}) for _ in range(6000)]
        self.assertAlmostEqual(picks.count("d") / len(picks), 1 / 6, delta=0.02)
        self.assertEqual(set(picks), {"d", "f"})

    def test_zero_weight_never_picked(self):
        import controller
        self.assertEqual({controller.pick_key({"d": 0, "f": 1}) for _ in range(200)}, {"f"})

    def test_press_sends_down_then_up_with_scan_code(self):
        from unittest import mock
        import controller
        user = mock.Mock()
        user.MapVirtualKeyW.return_value = 0x20
        with mock.patch.object(controller, "USER", user), mock.patch.object(controller.time, "sleep"):
            controller.press(controller.KEYS["d"])
        self.assertEqual([c.args for c in user.keybd_event.call_args_list],
                         [(0x44, 0x20, 0, 0), (0x44, 0x20, 2, 0)])


class MatchClockTest(unittest.TestCase):
    def setUp(self):
        self.clock = MatchClock(10)
        self.delay = 600

    def test_no_action_before_timeout(self):
        self.assertIsNone(self.clock.decide("board", 0))
        self.assertIsNone(self.clock.decide("board", self.delay - 1))

    def test_escape_then_surrender(self):
        c = self.clock
        c.decide("board", 0)
        self.assertEqual(c.decide("board", self.delay), "escape")
        c.sent("escape", self.delay)
        self.assertEqual(c.decide("board", self.delay + 1), "hold")  # 5 s gap
        self.assertEqual(c.decide("settings", self.delay + 2), "surrender")
        c.sent("surrender", self.delay + 2)
        self.assertEqual(c.decide("settings", self.delay + 3), "hold")

    def test_escape_gives_up_after_three(self):
        c = self.clock
        c.decide("board", 0)
        t = self.delay
        for _ in range(3):
            self.assertEqual(c.decide("board", t), "escape")
            c.sent("escape", t)
            t += 5
        self.assertEqual(c.decide("board", t + 100), "hold")

    def test_early_result_waits_for_timer(self):
        c = self.clock
        c.decide("board", 0)
        self.assertEqual(c.decide("leave", 100), "hold")
        self.assertIsNone(c.decide("leave", self.delay))

    def test_result_on_attach_leaves_immediately(self):
        self.assertIsNone(self.clock.decide("leave", 5))

    def test_surrender_then_confirm_once(self):
        c = self.clock
        c.decide("board", 0)
        t = self.delay
        c.sent("escape", t)
        self.assertEqual(c.decide("settings", t + 1), "surrender")
        c.sent("surrender", t + 1)
        self.assertEqual(c.decide("waiting", t + 2), "hold")
        self.assertEqual(c.decide("confirm", t + 3), "confirm")
        c.sent("confirm", t + 3)
        self.assertEqual(c.decide("confirm", t + 4), "hold")

    def test_manual_surrender_confirmed_only_after_timer(self):
        c = self.clock
        c.decide("board", 0)
        self.assertIsNone(c.decide("confirm", 100))                # early: leave the dialog alone
        self.assertEqual(c.decide("confirm", self.delay), "confirm")  # user pressed surrender in time
        c.sent("confirm", self.delay)
        self.assertEqual(c.decide("confirm", self.delay + 1), "hold")  # only once

    def test_play_again_resets(self):
        c = self.clock
        c.decide("board", 0)
        self.assertIsNone(c.decide("again", self.delay + 50))
        self.assertIsNone(c.started)

    def test_lobby_resets(self):
        c = self.clock
        c.decide("board", 0)
        c.decide("home", 10)
        self.assertIsNone(c.started)
        c.decide("board", 1000)
        self.assertIsNone(c.decide("board", 1000 + self.delay - 1))


if __name__ == "__main__":
    unittest.main()
