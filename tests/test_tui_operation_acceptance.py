"""Deferred Take-acceptance and completion/status regression tests."""

from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from voiceger_editor.tui_operations import TakeAcceptedEffect, TuiOperations, UpdateStatusEffect
from voiceger_editor.tui_status import StatusKind, error_status, warning_status
from tests.tui_operation_test_support import FakeSession, candidate


class TuiTakeAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.operations = TuiOperations()

    def consume(self, session=None):
        return self.operations.consume_pending_events(
            session,
            navigation_revision=0,
            pronunciation_index=0,
            exit_requested=False,
        )

    def test_candidate_acceptance_waits_for_status_render_then_completes(self):
        session = FakeSession((candidate(3),))
        process = Mock()
        process.poll.return_value = None
        self.operations.playback_process = process
        self.operations.current_take = 3
        started = Event()
        release = Event()
        original_accept = session.accept_take

        def blocking_accept(number):
            started.set()
            if not release.wait(timeout=1):
                raise RuntimeError("test release timeout")
            return original_accept(number)

        session.accept_take = blocking_accept

        effects = self.operations.accept_take(
            session,
            3,
            item_id="item-1",
            pronunciation_index=2,
        )

        self.assertEqual(effects, (UpdateStatusEffect("Saving Take 3…"),))
        self.assertEqual(session.accept_calls, [])
        self.assertTrue(self.operations.busy)
        self.assertEqual(self.operations.worker_operation, "accept")
        self.assertEqual(self.operations.current_take, 3)
        self.assertIsNone(self.operations.playback_process)
        self.assertFalse(started.is_set())
        process.terminate.assert_called_once_with()

        self.operations.start_pending_worker()
        self.assertTrue(started.wait(timeout=1))
        self.assertEqual(self.consume(session), ())
        self.assertTrue(self.operations.busy)

        release.set()
        self.operations.join_worker()
        completion = self.consume(session)

        self.assertEqual(session.accept_calls, [3])
        self.assertFalse(self.operations.busy)
        self.assertEqual(self.operations.current_take, None)
        self.assertEqual(
            completion,
            (
                TakeAcceptedEffect("item-1", 3),
                UpdateStatusEffect("Saved saved.wav and saved.txt."),
            ),
        )

    def test_generation_finishes_first_and_shutdown_waits_for_unfinished_save(self):
        generation_started, finish_generation = Event(), Event()
        saving, finish_save = Event(), Event()
        operations = self.operations
        streams = sys.stdout, sys.stderr

        def generate():
            generation_started.set()
            if not finish_generation.wait(timeout=5):
                raise RuntimeError("generation was not released")
            yield candidate(1)

        def fail_save(number):
            saving.set()
            if not finish_save.wait(timeout=5):
                raise RuntimeError("save was not released")
            raise OSError("disk full")

        self.addCleanup(operations.join_worker)
        self.addCleanup(finish_generation.set)
        self.addCleanup(finish_save.set)
        session = FakeSession((candidate(18),))
        session.accept_take = fail_save
        operations.run_worker(
            generate, "Generating", operation="initial", take_count=1,
            navigation_revision=1, item_id="generating",
        )
        self.assertTrue(generation_started.wait(timeout=2))
        operations.accept_take(session, 18, item_id="saving", pronunciation_index=0)
        operations.start_pending_worker()
        self.assertTrue(saving.wait(timeout=2))
        finish_generation.set()
        operations.worker.join(timeout=2)
        self.consume()
        self.assertIsNone(operations.background_operation_progress)
        self.assertTrue(operations.busy)
        self.assertTrue(operations.worker_is_alive())
        self.assertEqual(operations.owned_item_ids, {"saving"})
        self.assertIsNotNone(operations.resource_conflict_status("Generate Caption"))
        self.assertIn("Take save", operations.request_shutdown()[0].status)
        finish_save.set()
        operations.join_worker()
        self.assertFalse(operations.worker_is_alive())
        self.assertEqual(self.consume(), (
            UpdateStatusEffect(error_status("Take 18 was not saved: disk full")),
        ))
        self.assertEqual((sys.stdout, sys.stderr), streams)
        self.assertFalse(operations.busy)
        self.assertFalse(operations.owned_item_ids)

    def test_save_failure_does_not_end_regeneration_or_replace_its_target(self):
        operations = self.operations
        generating = FakeSession((candidate(2),))
        reviewed = FakeSession((candidate(18),))
        reviewed.accept_error = OSError("disk full")
        started, release = Event(), Event()

        def regenerate(number):
            started.set()
            if not release.wait(timeout=5):
                raise RuntimeError("regeneration was not released")
            return candidate(number)

        generating.regenerate_take = regenerate
        self.addCleanup(operations.join_worker)
        self.addCleanup(release.set)
        operations.start_regeneration(
            generating, 2, take_count=2, navigation_revision=0, item_id="generating",
        )
        self.assertTrue(started.wait(timeout=2))
        progress = operations.background_operation_progress
        operations.accept_take(reviewed, 18, item_id="reviewed", pronunciation_index=0)
        operations.start_pending_worker()
        operations._caption_work.worker.join(timeout=2)
        self.assertEqual(self.consume(), (
            UpdateStatusEffect(error_status("Take 18 was not saved: disk full")),
        ))
        self.assertEqual(operations.background_operation_progress, progress)
        self.assertEqual(operations.worker_target, 2)
        self.assertIsNone(operations.worker_error)
        self.assertEqual(operations.owned_item_ids, {"generating"})
        release.set()
        operations.join_worker()
        self.consume()
        self.assertFalse(operations.busy)

    def test_candidate_acceptance_reports_wav_lab_and_nonfatal_warning(self):
        session = FakeSession((candidate(3),))
        session.accepted = SimpleNamespace(
            wav_path=Path("/tmp/saved.wav"),
            text_path=None,
        )
        start = self.operations.accept_take(
            session,
            3,
            item_id="wav-item",
            pronunciation_index=0,
        )
        self.assertEqual(start, (UpdateStatusEffect("Saving Take 3…"),))
        self.operations.start_pending_worker()
        self.operations.join_worker()
        effects = self.consume(session)
        self.assertEqual(
            effects,
            (
                TakeAcceptedEffect("wav-item", 3),
                UpdateStatusEffect("Saved saved.wav."),
            ),
        )

        session = FakeSession((candidate(3),))
        session.accepted = SimpleNamespace(
            wav_path=Path("/tmp/saved.wav"),
            text_path=None,
            lab_path=Path("/tmp/saved.lab"),
            lab_warning=None,
        )
        self.operations.accept_take(
            session,
            3,
            item_id="lab-item",
            pronunciation_index=0,
        )
        self.operations.start_pending_worker()
        self.operations.join_worker()
        effects = self.consume(session)
        self.assertEqual(
            effects[-1],
            UpdateStatusEffect("Saved saved.wav and saved.lab."),
        )

        session = FakeSession((candidate(3),))
        session.accepted = SimpleNamespace(
            wav_path=Path("/tmp/saved.wav"),
            text_path=None,
            lab_path=None,
            lab_warning="LAB generation failed: Julius executable not found",
        )
        self.operations.accept_take(
            session,
            3,
            item_id="warning-item",
            pronunciation_index=0,
        )
        self.operations.start_pending_worker()
        self.operations.join_worker()
        effects = self.consume(session)
        self.assertEqual(
            effects[-1],
            UpdateStatusEffect(
                warning_status(
                    "Saved saved.wav. "
                    "LAB generation failed: Julius executable not found"
                )
            ),
        )
        self.assertIs(effects[-1].status.kind, StatusKind.WARNING)

    def test_candidate_acceptance_failure_preserves_candidate_and_state(self):
        original = candidate(3)
        session = FakeSession((original,))
        session.accept_error = RuntimeError("save failed")
        self.operations.current_take = 3

        start = self.operations.accept_take(
            session,
            3,
            item_id="item-1",
            pronunciation_index=0,
        )
        self.assertEqual(start, (UpdateStatusEffect("Saving Take 3…"),))
        self.assertEqual(session.accept_calls, [])

        self.operations.start_pending_worker()
        self.operations.join_worker()
        effects = self.consume(session)

        self.assertEqual(
            effects,
            (
                UpdateStatusEffect(
                    error_status("Take 3 was not saved: save failed")
                ),
            ),
        )
        self.assertFalse(self.operations.busy)
        self.assertEqual(self.operations.current_take, 3)
        self.assertEqual(session.candidates, [original])

        session.accept_calls.clear()
        self.operations.busy = True
        self.operations.worker_operation = "initial"
        blocked = self.operations.accept_take(
            session,
            3,
            item_id="item-1",
            pronunciation_index=0,
        )
        self.assertEqual(len(blocked), 1)
        self.assertIn("Save Take 3 is unavailable", str(blocked[0].status))
        self.assertEqual(session.accept_calls, [])
        self.operations.busy = False
        self.operations.worker_operation = None


if __name__ == "__main__":
    unittest.main()
