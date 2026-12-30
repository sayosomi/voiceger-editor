"""Issue #352: live candidate review through real workers and synthetic WAVs."""

import curses
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

import numpy as np

from tests.tui_app_test_support import TuiAppTestCase, focus_candidate, navigation_document
from voiceger_editor.caption_batch import CaptionBatchItem
from voiceger_editor.session import UtteranceSession
from voiceger_editor.styles import VoicegerStyle
from voiceger_editor.takes import TakeBatch


class LiveReviewTests(TuiAppTestCase):
    def start_live(self, *, batch_mode=False):
        app = self.make_app()
        session = app.session
        app.settings = replace(app.settings, take_count=50)
        app._batch.batch.default_take_count = 50
        app._operations.play_take = Mock(return_value=())
        app._operations.stop_playback = Mock()
        at13, release13, at14, release14 = Event(), Event(), Event(), Event()
        count = 0

        def synthesize():
            nonlocal count
            count += 1
            for target, started, release in ((13, at13, release13), (14, at14, release14)):
                if count == target:
                    started.set()
                    if not release.wait(timeout=5):
                        raise RuntimeError("test release timed out")
            return {"audio": np.full(320, count / 100), "sampling_rate": 32000}

        core = TakeBatch(take_count=50, synthesize_one=synthesize,
                         style_name="Neutral", source_text="synthetic")
        output = TemporaryDirectory(prefix="voiceger-352-test-")
        self.addCleanup(output.cleanup)
        self.addCleanup(core.close)
        self.addCleanup(app._operations.join_worker)
        self.addCleanup(release14.set)
        self.addCleanup(release13.set)

        def generate(**kwargs):
            for take in core.generate_all():
                session.candidates = core.candidates
                yield take

        def save(number):
            return core.accept(number, caption="synthetic", output_dir=Path(output.name), save_text=True)

        session.generate_takes = generate
        session.accept_take = save
        if batch_mode:
            app._dispatch_operation_effects(app._operations.start_batch_generation(
                app._batch.batch, navigation_revision=app._navigation.revision
            ))
        else:
            app._handle_key("g")
        self.assertTrue(at13.wait(timeout=3))
        app._consume_events()
        self.assertEqual(len(app._render_state().candidate_review.visible), 12)
        return app, core, Path(output.name), release13, at14, release14

    def test_hide_at_twelve_wait_save_same_caption_and_cancel(self):
        for batch_mode in (False, True):
            with self.subTest(batch_mode=batch_mode):
                app, core, output, release13, at14, release14 = self.start_live(batch_mode=batch_mode)
                focus_candidate(app, 4)
                expected = core.candidates[3].wav_path.read_bytes()
                app._handle_key("\n")
                app._operations.start_pending_worker()
                app._operations._caption_work.worker.join(timeout=2)
                app._consume_events()
                self.assertTrue(app._operations.generation_slot_busy)
                self.assertEqual(app._batch.open_item_accepted_take_numbers, {4})
                saved = list(output.glob("*.wav"))
                self.assertEqual(len(saved), 1)
                self.assertEqual(saved[0].read_bytes(), expected)
                self.assertEqual(len(list(output.glob("*.txt"))), 1)
                app._handle_key("\n")
                self.assertIn("already accepted", app._status)
                app._handle_key(curses.KEY_RIGHT)
                self.assertIn("accepted", app._status)
                focus_candidate(app, 12)
                app._operations.play_take.reset_mock()
                app._handle_key(curses.KEY_RIGHT)
                self.assertEqual(len(app._render_state().candidate_review.visible), 11)
                self.assertIn("Waiting for Take 13", str(navigation_document(app, 100)))
                self.assertIn("[←] Undo", app._status)
                release13.set()
                self.assertTrue(at14.wait(timeout=3))
                app._consume_events()
                self.assertEqual(app._navigation.focus_key, ("candidate", 13))
                app._operations.play_take.assert_called_once_with(app.session, 13)
                app._consume_events()
                app._operations.play_take.assert_called_once()
                app._handle_key("T")
                self.assertEqual(app._navigation.focus_key, ("candidate", 12))
                app._handle_key("\n")
                self.assertEqual(app._navigation.focus_key, ("candidate", 12))
                app._handle_key("\x03")
                release14.set()
                app._operations.join_worker()
                app._consume_events()
                self.assertEqual(saved[0].read_bytes(), expected)
                self.assertEqual(app._batch.open_item_accepted_take_numbers, {4})

    def test_keep_at_twelve_wait_leave_and_no_focus_or_playback_steal(self):
        for interrupt in ("1", "0", "?", "T", curses.KEY_UP):
            with self.subTest(interrupt=interrupt):
                app, core, output, release13, at14, release14 = self.start_live()
                # Make Hidden available for the browser interruption.
                focus_candidate(app, 2)
                app._handle_key(curses.KEY_RIGHT)
                focus_candidate(app, 12)
                app._handle_key(curses.KEY_DOWN)
                self.assertIn(12, app._render_state().candidate_review.visible_numbers)
                self.assertEqual(app._render_state().candidate_review.waiting_number, 13)
                app._handle_key(interrupt)
                before = app._navigation.focus_key
                app._operations.play_take.reset_mock()
                release13.set()
                self.assertTrue(at14.wait(timeout=3))
                app._consume_events()
                self.assertEqual(app._navigation.focus_key, before)
                self.assertIsNone(app._render_state().candidate_review.waiting_number)
                app._operations.play_take.assert_not_called()
                app._operations.request_batch_cancellation()
                release14.set()
                app._operations.join_worker()
                app._consume_events()

    def test_inflight_save_protects_exact_take_and_failure_allows_retry(self):
        app, core, output, release13, at14, release14 = self.start_live()
        save_started, release_save = Event(), Event()
        normal_save = app.session.accept_take
        self.addCleanup(release_save.set)
        expected = core.candidates[2].wav_path.read_bytes()

        def fail(number):
            self.assertEqual(number, 3)
            save_started.set()
            if not release_save.wait(timeout=3):
                raise RuntimeError("save release timeout")
            raise OSError("synthetic disk failure")

        app.session.accept_take = fail
        focus_candidate(app, 3)
        app._handle_key("\n")
        app._operations.start_pending_worker()
        self.assertTrue(save_started.wait(timeout=2))
        app._handle_key(curses.KEY_RIGHT)
        self.assertIn("being saved", app._status)
        self.assertIn(3, app._render_state().candidate_review.visible_numbers)
        app._handle_key("\n")
        self.assertIn("being saved", app._status)
        focus_candidate(app, 5)
        app._handle_key(curses.KEY_RIGHT)
        self.assertNotIn(5, app._render_state().candidate_review.visible_numbers)
        release_save.set()
        app._operations._caption_work.worker.join(timeout=2)
        app._consume_events()
        self.assertIn("synthetic disk failure", app._status)
        self.assertNotIn(3, app._batch.open_item_accepted_take_numbers)
        self.assertTrue(app._operations.generation_slot_busy)
        app.session.accept_take = normal_save
        focus_candidate(app, 3)
        app._handle_key("\n")
        app._operations.start_pending_worker()
        focus_candidate(app, 6)
        app._operations._caption_work.worker.join(timeout=2)
        app._consume_events()
        self.assertEqual(app._navigation.focus_key, ("candidate", 6))
        self.assertEqual(app._batch.open_item_accepted_take_numbers, {3})
        self.assertEqual(next(output.glob("*.wav")).read_bytes(), expected)
        app._operations.request_batch_cancellation()
        release13.set()
        release14.set()
        app._operations.join_worker()
        app._consume_events()

    def test_down_wait_plays_thirteen_once_and_failure_keeps_saved_takes(self):
        app, core, output, release13, at14, release14 = self.start_live()
        focus_candidate(app, 12)
        app._operations.play_take.reset_mock()
        app._handle_key(curses.KEY_DOWN)
        self.assertEqual(app._render_state().candidate_review.waiting_number, 13)
        release13.set()
        self.assertTrue(at14.wait(timeout=3))
        app._consume_events()
        self.assertIn(12, app._render_state().candidate_review.visible_numbers)
        self.assertEqual(app._navigation.focus_key, ("candidate", 13))
        app._operations.play_take.assert_called_once_with(app.session, 13)
        app._handle_key("\n")
        app._operations.start_pending_worker()
        app._operations._caption_work.worker.join(timeout=2)
        app._consume_events()
        app._handle_key(curses.KEY_DOWN)
        self.assertEqual(app._render_state().candidate_review.waiting_number, 14)
        def fail():
            raise RuntimeError("next take failed")
        # The live synthesis 14 has already entered; take 15 will fail.
        core.synthesize_one = fail
        release14.set()
        app._operations.join_worker()
        app._consume_events()
        self.assertIsNone(app._render_state().candidate_review.waiting_number)
        self.assertEqual(app._batch.open_item_accepted_take_numbers, {13})
        self.assertEqual(len(list(output.glob("*.wav"))), 1)
        self.assertIn(14, app._render_state().candidate_review.visible_numbers)
        self.assertIn("next take failed", app._status)

    def test_regeneration_releases_only_exact_completed_replacements(self):
        app = self.make_app()
        session = app.session
        app.settings = replace(app.settings, take_count=3)
        app._operations.play_take = Mock(return_value=())
        app._operations.stop_playback = Mock()
        ready, release = Event(), Event()
        count = 0
        def synthesize():
            nonlocal count
            count += 1
            if count == 5:  # second replacement
                ready.set()
                if not release.wait(timeout=5):
                    raise RuntimeError("test release timeout")
            return {"audio": np.full(320, count / 100), "sampling_rate": 32000}
        core = TakeBatch(take_count=3, synthesize_one=synthesize,
                         style_name="Neutral", source_text="synthetic")
        self.addCleanup(core.close)
        self.addCleanup(app._operations.join_worker)
        self.addCleanup(release.set)
        tuple(core.generate_all())
        session.candidates = core.candidates
        old = session.candidates
        output = TemporaryDirectory(prefix="voiceger-352-replacement-")
        self.addCleanup(output.cleanup)
        def regenerate(**kwargs):
            for take in core.regenerate_all(**kwargs):
                session.candidates = core.candidates
                yield take
        session.regenerate_all_takes = regenerate
        session.accept_take = lambda n: core.accept(
            n, caption="synthetic", output_dir=Path(output.name), save_text=False)
        # Old Take 1 was hidden, but new Take 1 is a new recording.
        focus_candidate(app, 1)
        app._handle_key(curses.KEY_RIGHT)
        app._handle_key("g")
        self.assertTrue(ready.wait(timeout=3))
        app._consume_events()
        review = app._render_state().candidate_review
        self.assertEqual(review.visible_numbers, (1,))
        self.assertEqual(review.hidden_numbers, ())
        self.assertEqual(review.pending_numbers, (2, 3))
        self.assertIsNot(review.visible[0], old[0])
        denied = app._operations.accept_take(
            session, 2, item_id=app._batch.open_item_id, pronunciation_index=0)
        self.assertIn("unavailable", denied[0].status)
        focus_candidate(app, 1)
        expected = review.visible[0].wav_path.read_bytes()
        app._handle_key("\n")
        app._operations.start_pending_worker()
        app._operations._caption_work.worker.join(timeout=2)
        app._consume_events()
        self.assertTrue(app._operations.generation_slot_busy)
        self.assertEqual(app._batch.open_item_accepted_take_numbers, {1})
        self.assertEqual(next(Path(output.name).glob("*.wav")).read_bytes(), expected)
        app._handle_key(curses.KEY_DOWN)
        self.assertEqual(app._render_state().candidate_review.waiting_number, 2)
        app._operations.play_take.reset_mock()
        release.set()
        app._operations.join_worker()
        app._consume_events()
        self.assertEqual(app._navigation.focus_key, ("candidate", 2))
        app._operations.play_take.assert_called_once_with(session, 2)
        self.assertEqual(app._batch.open_item_accepted_take_numbers, {1})
        self.assertEqual(core.candidates[0].wav_path.read_bytes(), expected)

    def start_real_resize(self, *, initial, target, hold_at, initial_plan=None, protected=()):
        """Actual UtteranceSession + TakeBatch, with only synthesis stubbed."""
        app = self.make_app(batch_item=False)
        output = TemporaryDirectory(prefix="voiceger-352-resize-")
        self.addCleanup(output.cleanup)
        settings = replace(
            app.settings, output_dir=Path(output.name),
            take_count=initial_plan or initial, save_text=True,
        )
        style = VoicegerStyle(settings.style_id, "Neutral", "synthetic.wav")
        started, release = Event(), Event()
        count = 0

        def synthesize():
            nonlocal count
            count += 1
            if count == initial + hold_at:
                started.set()
                if not release.wait(timeout=5):
                    raise RuntimeError("resize test release timed out")
            return {"audio": np.full(320, count / 100), "sampling_rate": 32000}

        with patch("voiceger_editor.session.get_style", return_value=style):
            session = UtteranceSession(
                adapter=app.adapter, caption="synthetic",
                query=app.session.query, settings=settings,
            )
            self.addCleanup(session.close)
            with patch.object(session, "_take_synthesizer", return_value=synthesize):
                values = session.generate_takes()
                for _ in range(initial):
                    next(values)
                values.close()
            app.settings = replace(settings, take_count=target)
            session.replace_settings(app.settings)
        app.session = session
        item = CaptionBatchItem(session)
        app._batch.batch.add_item(item)
        app._batch.open_item(0)
        for number in protected:
            item.mark_accepted(number)
        self.addCleanup(app._operations.join_worker)
        self.addCleanup(release.set)
        app._operations.play_take = Mock(return_value=())
        app._operations.stop_playback = Mock()
        old = session.candidates
        focus_candidate(app, 1)
        app._handle_key("g")
        self.assertTrue(started.wait(timeout=3))
        app._consume_events()
        return app, Path(output.name), old, release

    def test_real_individual_growth_waits_for_new_slot_until_ready_event_consumed(self):
        # Include a restart from a partially generated batch, not only a full
        # previous batch. Both must use the requested target plan.
        for initial_plan in (2, 4):
            with self.subTest(initial_plan=initial_plan):
                app, output, old, release = self.start_real_resize(
                    initial=2, target=3, hold_at=3, initial_plan=initial_plan)
                review = app._render_state().candidate_review
                self.assertEqual(review.visible_numbers, (1, 2))
                self.assertEqual(review.pending_numbers, (3,))
                self.assertIsNot(review.visible[0], old[0])
                focus_candidate(app, 1)
                expected = review.visible[0].wav_path.read_bytes()
                app._handle_key("\n")
                app._operations.start_pending_worker()
                app._operations._caption_work.worker.join(timeout=2)
                app._consume_events()
                self.assertEqual(app._batch.open_item_accepted_take_numbers, {1})
                self.assertEqual(next(output.glob("*.wav")).read_bytes(), expected)
                focus_candidate(app, 2)
                app._operations.play_take.reset_mock()
                app._handle_key(curses.KEY_DOWN)
                self.assertEqual(app._render_state().candidate_review.waiting_number, 3)
                release.set()
                app._operations.join_worker()
                # The WAV is already present, but has not been released by the
                # UI-thread Ready event: it must not be selectable or savable.
                self.assertEqual(tuple(t.number for t in app.session.candidates), (1, 2, 3))
                self.assertEqual(app._render_state().candidate_review.visible_numbers, (1, 2))
                denied = app._operations.accept_take(
                    app.session, 3, item_id=app._batch.open_item_id, pronunciation_index=0)
                self.assertIn("unavailable", denied[0].status)
                app._operations.play_take.assert_not_called()
                app._consume_events()
                self.assertEqual(app._navigation.focus_key, ("candidate", 3))
                app._operations.play_take.assert_called_once_with(app.session, 3)
                self.assertEqual(app._batch.open_item_accepted_take_numbers, {1})

    def test_real_individual_shrink_never_waits_for_removed_slot(self):
        for protected in ((), (1,)):
            with self.subTest(protected=protected):
                app, output, old, release = self.start_real_resize(
                    initial=4, target=3, hold_at=2 if protected else 3, protected=protected)
                review = app._render_state().candidate_review
                self.assertEqual(review.visible_numbers, (1, 2))
                self.assertEqual(review.pending_numbers, (3,))
                self.assertTrue(old[3].wav_path.exists())
                denied = app._operations.accept_take(
                    app.session, 4, item_id=app._batch.open_item_id, pronunciation_index=0)
                self.assertIn("unavailable", denied[0].status)
                if protected:
                    self.assertIs(review.visible[0], old[0])
                focus_candidate(app, 2)
                app._handle_key(curses.KEY_DOWN)
                self.assertEqual(app._render_state().candidate_review.waiting_number, 3)
                release.set()
                app._operations.join_worker()
                app._consume_events()
                self.assertEqual(app._navigation.focus_key, ("candidate", 3))
                self.assertFalse(old[3].wav_path.exists())
                app._handle_key(curses.KEY_DOWN)
                self.assertIsNone(app._render_state().candidate_review.waiting_number)
                self.assertEqual(app._navigation.focus_key, ("candidate_end", None))
                self.assertEqual(app._render_state().candidate_review.visible_numbers, (1, 2, 3))
                self.assertEqual(app._batch.open_item_accepted_take_numbers, set(protected))

    def test_cancelled_real_shrink_restores_unreplaced_and_excess_candidates(self):
        app, output, old, release = self.start_real_resize(
            initial=4, target=3, hold_at=2)
        review = app._render_state().candidate_review
        self.assertEqual(review.visible_numbers, (1,))
        self.assertEqual(review.pending_numbers, (2, 3))
        focus_candidate(app, 1)
        app._handle_key(curses.KEY_DOWN)
        self.assertEqual(app._render_state().candidate_review.waiting_number, 2)
        app._handle_key("\x03")
        release.set()
        app._operations.join_worker()
        app._operations.play_take.reset_mock()
        app._consume_events()
        review = app._render_state().candidate_review
        self.assertEqual(review.visible_numbers, (1, 2, 3, 4))
        self.assertEqual(review.pending_numbers, ())
        self.assertIsNone(review.waiting_number)
        self.assertIs(review.visible[2], old[2])
        self.assertIs(review.visible[3], old[3])
        self.assertTrue(old[3].wav_path.exists())
        app._operations.play_take.assert_not_called()


    def test_left_undo_interrupts_wait_and_replays_restored_take_once(self):
        app, core, output, release13, at14, release14 = self.start_live()
        focus_candidate(app, 12)
        app._handle_key(curses.KEY_RIGHT)
        self.assertEqual(app._render_state().candidate_review.waiting_number, 13)
        self.assertNotIn(12, app._render_state().candidate_review.visible_numbers)
        app._operations.play_take.reset_mock()
        app._handle_key(curses.KEY_LEFT)
        self.assertIsNone(app._render_state().candidate_review.waiting_number)
        self.assertIn(12, app._render_state().candidate_review.visible_numbers)
        self.assertEqual(app._navigation.focus_key, ("candidate", 12))
        app._operations.play_take.assert_called_once_with(app.session, 12)
        release13.set()
        self.assertTrue(at14.wait(timeout=3))
        app._consume_events()
        self.assertEqual(app._navigation.focus_key, ("candidate", 12))
        app._operations.play_take.assert_called_once_with(app.session, 12)
        app._operations.request_batch_cancellation()
        release14.set()
        app._operations.join_worker()
        app._consume_events()
