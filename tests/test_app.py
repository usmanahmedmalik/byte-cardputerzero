"""User workflows across navigation, timers, persistence and exit."""

from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest

from byte_app.app import ByteApp, main, single_instance
from byte_app.core import Repository
from byte_app.render import Renderer


class AppWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "state.json"
        self.repository = Repository(self.path)
        self.repository.update_settings(focus_minutes=1, break_minutes=1)
        self.app = ByteApp(self.repository)

    def tearDown(self):
        self.temporary.cleanup()

    def test_factory_arrow_keys_navigate_without_opening_focus(self):
        from byte_app.platform import LINUX_KEYS
        self.app.handle("menu", 0)
        self.app.handle(LINUX_KEYS[45], 0)  # X / down
        self.assertEqual((self.app.screen, self.app.selection), ("menu", 1))
        self.app.handle(LINUX_KEYS[33], 0)  # F / up
        self.assertEqual((self.app.screen, self.app.selection), ("menu", 0))
        self.app.handle(LINUX_KEYS[45], 0)
        self.app.handle("enter", 0)
        self.assertEqual(self.app.screen, "history")
        self.app.handle("back", 0)
        self.app.handle(LINUX_KEYS[33], 0)
        self.assertEqual(self.app.screen, "focus_setup")
        self.app.handle(LINUX_KEYS[33], 0)
        self.assertEqual(self.app.duration, 2)
        self.app.screen = "settings"
        before = self.app.settings["focus_minutes"]
        self.app.handle(LINUX_KEYS[46], 0)  # C / right
        self.app.handle(LINUX_KEYS[44], 0)  # Z / left
        self.assertEqual(self.app.settings["focus_minutes"], before)

    def test_retired_chat_shortcuts_and_setup_do_not_open_connections(self):
        from contextlib import redirect_stderr
        from unittest.mock import patch
        with patch("socket.socket", side_effect=AssertionError("network is disabled")):
            self.app.handle("chat", 0)
            self.assertEqual(self.app.screen, "home")
            self.app.handle("menu", 0)
            self.app.selection = 3
            self.app.handle("enter", 0)
            self.assertEqual(self.app.screen, "about")
            self.app.handle("back", 0)
            self.begin()
            self.app.tick(1060)
            self.assertEqual(self.repository.state["xp"], 10)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                main(["--configure-ai"])
            self.assertEqual(caught.exception.code, 2)

    def begin(self, now=1000):
        self.app.handle("focus", now)
        self.assertEqual(self.app.screen, "focus_setup")
        self.app.handle("enter", now)
        self.assertEqual(self.app.screen, "focus")
        self.assertTrue(self.app.active)
        return self.app.timer.session_id

    def test_focus_pause_finish_and_break_are_one_focus_history_entry(self):
        self.begin()
        self.app.handle("pause", 1020)
        self.assertEqual(self.app.timer.remaining(1100), 40)
        self.app.handle("enter", 1200)
        self.app.tick(1239)
        self.assertEqual(self.app.screen, "focus")
        self.app.tick(1240)
        self.assertEqual(self.app.screen, "complete")
        self.assertEqual(self.app.last_award, 10)
        self.assertEqual(self.repository.state["xp"], 10)
        self.app.handle("enter", 1241)
        self.assertEqual(self.app.kind, "break")
        self.app.tick(1301)
        self.assertEqual(self.app.screen, "complete")
        self.assertEqual(self.app.last_award, 0)
        self.assertEqual(len(self.repository.state["history"]), 1)
        self.app.handle("enter", 1302)
        self.assertEqual(self.app.screen, "home")
        self.assertEqual(Repository(self.path).state["xp"], 10)

    def test_settings_keyboard_workflow_persists_all_fields(self):
        self.app.handle("enter", 0)
        self.app.handle("down", 0)
        self.app.handle("down", 0)
        self.app.handle("enter", 0)
        self.assertEqual(self.app.screen, "settings")
        self.app.handle("right", 0)
        self.app.handle("down", 0)
        self.app.handle("right", 0)
        self.app.handle("down", 0)
        self.app.handle("right", 0)
        self.app.handle("down", 0)
        self.app.handle("right", 0)
        self.app.handle("back", 0)
        self.assertEqual(self.app.screen, "home")
        self.assertEqual(Repository(self.path).state["settings"], {
            "focus_minutes": 2, "break_minutes": 2, "theme": "ocean", "fps": 11,
        })

    def test_settings_enter_cycles_usable_presets_on_compact_keyboard(self):
        self.app.handle("settings", 0)
        self.app.handle("enter", 0)
        self.app.handle("down", 0)
        self.app.handle("enter", 0)
        self.app.handle("down", 0)
        self.app.handle("enter", 0)
        self.app.handle("down", 0)
        self.app.handle("enter", 0)
        self.assertEqual(Repository(self.path).state["settings"], {
            "focus_minutes": 5, "break_minutes": 3, "theme": "ocean", "fps": 15,
        })

    def test_active_session_survives_menu_history_settings_and_focus_shortcut(self):
        session_id = self.begin()
        self.app.handle("menu", 1010)
        self.app.handle("down", 1010)
        self.app.handle("enter", 1010)
        self.assertEqual(self.app.screen, "history")
        self.app.tick(1020)
        self.app.handle("settings", 1020)
        self.app.handle("right", 1020)
        self.app.handle("back", 1020)
        self.app.handle("focus", 1020)
        self.assertEqual(self.app.screen, "focus")
        self.assertEqual(self.app.timer.session_id, session_id)
        self.assertEqual(self.app.timer.planned_seconds, 60)
        self.assertEqual(self.app.timer.remaining(1020), 40)
        self.app.tick(1060)
        self.assertEqual(self.repository.state["xp"], 10)
        self.assertEqual(len(self.repository.state["history"]), 1)

    def test_stop_confirmation_can_be_cancelled_then_saved_without_xp(self):
        self.begin()
        self.app.handle("back", 1010)
        self.assertEqual(self.app.screen, "confirm_stop")
        self.app.handle("back", 1020)
        self.assertEqual(self.app.screen, "focus")
        self.app.handle("back", 1030)
        self.app.handle("enter", 1040)
        self.assertEqual(self.app.screen, "home")
        self.assertTrue(self.app.running)
        saved = Repository(self.path).state
        self.assertEqual(saved["history"][0]["elapsed_seconds"], 40)
        self.assertFalse(saved["history"][0]["completed"])
        self.assertEqual(saved["xp"], 0)
        self.assertIsNone(saved["active"])

    def test_quit_confirmation_returns_to_launcher_after_saving_progress(self):
        self.begin()
        self.app.handle("quit", 1010)
        self.assertEqual(self.app.screen, "confirm_stop")
        self.app.handle("enter", 1020)
        self.assertFalse(self.app.running)
        self.assertEqual(Repository(self.path).state["history"][0]["elapsed_seconds"], 20)

    def test_quit_intent_survives_unrecognized_key_in_confirmation(self):
        self.begin()
        self.app.handle("quit", 1010)
        self.app.handle("up", 1011)
        self.assertEqual(self.app.screen, "confirm_stop")
        self.app.handle("enter", 1020)
        self.assertFalse(self.app.running)

    def test_timer_finishing_in_quit_dialog_does_not_make_next_stop_exit(self):
        self.begin()
        self.app.handle("quit", 1059)
        self.app.tick(1060)
        self.assertEqual(self.app.screen, "complete")
        self.app.handle("focus", 1061)
        self.app.handle("enter", 1061)
        self.app.handle("back", 1070)
        self.app.handle("enter", 1071)
        self.assertTrue(self.app.running)
        self.assertEqual(self.app.screen, "home")
        self.assertEqual(len(self.repository.state["history"]), 2)

    def test_menu_return_to_launcher_obeys_active_session_confirmation(self):
        self.begin()
        self.app.handle("menu", 1010)
        self.app.handle("up", 1010)
        self.app.handle("enter", 1010)
        self.assertEqual(self.app.screen, "confirm_stop")
        self.assertTrue(self.app.running)
        self.app.handle("back", 1011)
        self.assertEqual(self.app.screen, "focus")
        self.app.handle("quit", 1012)
        self.app.handle("enter", 1013)
        self.assertFalse(self.app.running)

    def test_shutdown_saves_actual_elapsed_once(self):
        self.begin()
        self.app.shutdown(1023)
        self.app.shutdown(1024)
        self.assertFalse(self.app.running)
        loaded = Repository(self.path).state
        self.assertEqual(len(loaded["history"]), 1)
        self.assertEqual(loaded["history"][0]["elapsed_seconds"], 23)
        self.assertFalse(loaded["history"][0]["completed"])
        self.assertIsNone(loaded["active"])

    def test_shutdown_while_paused_excludes_time_away(self):
        self.begin()
        self.app.handle("pause", 1012)
        self.app.shutdown(2000)
        self.assertEqual(Repository(self.path).state["history"][0]["elapsed_seconds"], 12)

    def test_deadline_shutdown_awards_completion_once(self):
        self.begin()
        self.app.shutdown(1060)
        self.app.shutdown(1061)
        loaded = Repository(self.path).state
        self.assertTrue(loaded["history"][0]["completed"])
        self.assertEqual(loaded["xp"], 10)

    def test_repeated_ticks_after_deadline_cannot_duplicate_xp(self):
        self.begin()
        for now in range(1060, 1070):
            self.app.tick(now)
        self.app.shutdown(1071)
        self.assertEqual(len(self.repository.state["history"]), 1)
        self.assertEqual(self.repository.state["xp"], 10)

    def test_restart_recovers_checkpoint_without_running_during_downtime(self):
        self.begin()
        self.app.tick(1031)
        restarted = ByteApp(Repository(self.path))
        self.assertEqual(restarted.screen, "home")
        self.assertFalse(restarted.active)
        record = restarted.repo.state["history"][0]
        self.assertEqual(record["elapsed_seconds"], 31)
        self.assertFalse(record["completed"])
        self.assertEqual(restarted.repo.state["xp"], 0)

    def test_check_preserves_active_session_without_recovering_or_opening_hardware(self):
        self.begin()
        self.app.tick(1031)
        original = self.path.read_bytes()
        with redirect_stdout(io.StringIO()):
            result = main(["--check", "--state-file", str(self.path), "--backend", "framebuffer"])
        self.assertEqual(result, 0)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(Repository(self.path).state["history"], [])

    def test_instance_lock_rejects_a_second_owner_and_releases_on_exception(self):
        with self.assertRaisesRegex(ValueError, "planned failure"):
            with single_instance(self.path):
                with self.assertRaisesRegex(RuntimeError, "already"):
                    with single_instance(self.path):
                        self.fail("a second instance acquired the save file")
                raise ValueError("planned failure")
        with single_instance(self.path):
            pass

    def test_renderer_supports_each_user_screen_and_saved_history(self):
        renderer = Renderer()
        self.begin()
        self.app.tick(1060)
        for theme in ("mint", "ocean", "amber"):
            self.repository.update_settings(theme=theme)
            for screen in ("home", "menu", "focus_setup", "focus", "complete", "history", "settings", "about", "confirm_stop"):
                with self.subTest(theme=theme, screen=screen):
                    self.app.screen = screen
                    image = renderer.draw(self.app, 1060)
                    self.assertEqual(image.size, (320, 170))
                    self.assertEqual(image.mode, "RGB")


if __name__ == "__main__":
    unittest.main()
