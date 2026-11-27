import json
from pathlib import Path
import tempfile
import unittest

from byte_app.core import FocusTimer, Repository, UnsupportedSchemaError


class TimerTests(unittest.TestCase):
    def test_pause_resume_uses_only_running_time(self):
        timer = FocusTimer()
        timer.start(60, 100, wall_time=1000)
        timer.pause(120)
        self.assertEqual(timer.remaining(1000), 40)
        timer.resume(2000)
        self.assertFalse(timer.tick(2039))
        self.assertTrue(timer.tick(2040))
        self.assertFalse(timer.tick(2041))
        self.assertEqual(timer.stop(9999)["elapsed_seconds"], 60)

    def test_stop_records_actual_elapsed(self):
        timer = FocusTimer()
        timer.start(1500, 10, wall_time=1000)
        record = timer.stop(50)
        self.assertEqual(record["elapsed_seconds"], 40)
        self.assertFalse(record["completed"])
        self.assertEqual(timer.phase, "idle")

    def test_pause_at_deadline_is_completion(self):
        timer = FocusTimer()
        timer.start(60, 0, wall_time=0)
        timer.pause(65)
        self.assertEqual(timer.phase, "complete")
        self.assertEqual(timer.elapsed(100), 60)

    def test_unrenderable_timestamp_rejected_without_replacing_active_timer(self):
        timer = FocusTimer()
        timer.start(60, 0, wall_time=1000)
        session_id = timer.session_id
        with self.assertRaises(ValueError):
            timer.start(120, 10, wall_time=10**15)
        self.assertEqual(timer.session_id, session_id)
        self.assertEqual(timer.started_at, 1000)
        self.assertEqual(timer.remaining(10), 50)


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "state.json"

    def tearDown(self):
        self.temporary.cleanup()

    def test_roundtrip_settings_and_no_duplicate_xp(self):
        repository = Repository(self.path)
        repository.update_settings(focus_minutes=40)
        repository.record_session("one", 1000, 120, 120, True, ended_at=1120)
        repository.record_session("one", 1000, 120, 120, True, ended_at=1120)
        loaded = Repository(self.path)
        self.assertEqual(loaded.state["settings"]["focus_minutes"], 40)
        self.assertEqual(loaded.state["xp"], 20)
        self.assertEqual(len(loaded.state["history"]), 1)

    def test_recover_checkpoint_once_without_offline_time_or_xp(self):
        repository = Repository(self.path)
        repository.checkpoint({"session_id": "one", "started_at": 1000, "planned_seconds": 1500, "elapsed_seconds": 100, "kind": "focus", "paused": False})
        loaded = Repository(self.path)
        record = loaded.recover_interrupted()
        self.assertEqual(record["elapsed_seconds"], 100)
        self.assertFalse(record["completed"])
        self.assertEqual(loaded.state["xp"], 0)
        self.assertIsNone(loaded.recover_interrupted())
        self.assertIsNone(Repository(self.path).state["active"])

    def test_break_recovery_does_not_count_as_focus(self):
        repository = Repository(self.path)
        repository.checkpoint({"session_id": "break", "started_at": 1000, "planned_seconds": 300, "elapsed_seconds": 100, "kind": "break"})
        self.assertIsNone(repository.recover_interrupted())
        self.assertEqual(repository.state["history"], [])

    def test_corrupted_save_keeps_evidence_and_recovers_backup(self):
        repository = Repository(self.path)
        repository.update_settings(focus_minutes=40)
        repository.update_settings(focus_minutes=50)
        self.path.write_text("{broken")
        loaded = Repository(self.path)
        self.assertEqual(loaded.state["settings"]["focus_minutes"], 40)
        self.assertTrue(list(self.path.parent.glob("state.json.corrupt-*")))
        self.assertIn("Recovered", loaded.recovery_message)

    def test_newer_schema_is_never_overwritten(self):
        original = '{"schema_version":2}'
        self.path.write_text(original)
        with self.assertRaises(UnsupportedSchemaError):
            Repository(self.path)
        self.assertEqual(self.path.read_text(), original)

    def test_invalid_persisted_boolean_cannot_award_xp(self):
        repository = Repository(self.path)
        repository.update_settings(focus_minutes=30)
        damaged = repository.state
        damaged["xp"] = True
        self.path.write_text(json.dumps(damaged))
        loaded = Repository(self.path)
        self.assertEqual(loaded.state["xp"], 0)
        self.assertIs(type(loaded.state["xp"]), int)

    def test_unrenderable_history_timestamps_recover_previous_good_state(self):
        for field in ("started_at", "ended_at"):
            with self.subTest(field=field):
                repository = Repository(self.path)
                repository.update_settings(focus_minutes=30)
                repository.record_session(field, 1000, 60, 60, True, ended_at=1060)
                damaged = repository.state
                damaged["history"][-1][field] = 10**15
                self.path.write_text(json.dumps(damaged))
                loaded = Repository(self.path)
                self.assertEqual(loaded.state["history"], [])
                self.assertEqual(loaded.state["xp"], 0)
                self.assertIn("Recovered", loaded.recovery_message)

    def test_bounded_history_preserves_lifetime_xp(self):
        repository = Repository(self.path)
        # Exercise pruning independently of disk latency.
        repository.save = lambda: None
        for index in range(505):
            repository.record_session(str(index), index * 60, 60, 60, True, ended_at=(index + 1) * 60)
        self.assertEqual(len(repository.state["history"]), 500)
        self.assertEqual(repository.state["history"][0]["session_id"], "5")
        self.assertEqual(repository.state["xp"], 5050)

    def test_bad_duration_cannot_claim_completion(self):
        repository = Repository(self.path)
        with self.assertRaises(ValueError):
            repository.record_session("one", 1000, 1500, 10, True)
        self.assertEqual(repository.state["xp"], 0)

    def test_invalid_settings_rejected_before_mutation(self):
        repository = Repository(self.path)
        for value in (True, -1, 0, 181, 25.5):
            with self.assertRaises(ValueError):
                repository.update_settings(focus_minutes=value)
        self.assertEqual(repository.state["settings"]["focus_minutes"], 25)


if __name__ == "__main__":
    unittest.main()
