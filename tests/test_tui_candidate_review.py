"""Issue #350: audition-only exclusions through production TUI routing."""

import curses
from threading import Event
from unittest.mock import Mock, call

from tests.tui_app_test_support import (
    FakeScreen, FakeSession, TuiAppTestCase, candidate, focus_candidate,
    navigation_document, navigation_items, set_navigation_focus,
)
from voiceger_editor.caption_batch import CaptionBatchItem


class CandidateReviewTests(TuiAppTestCase):
    def make_audition(self, numbers):
        app = self.make_app(candidates=tuple(candidate(n) for n in numbers))
        app._operations.play_take = Mock(return_value=())
        app._operations.stop_playback = Mock()
        return app

    def visible(self, app):
        return tuple(n for name, n in navigation_items(app) if name == "candidate")

    def test_sparse_original_numbers_hide_keep_undo_and_replay_in_order(self):
        app = self.make_audition((8, 14, 21, 26))
        original = app.session.candidates
        focus_candidate(app, 14)
        app._operations.play_take.reset_mock()
        app._handle_key(curses.KEY_RIGHT)
        self.assertEqual(self.visible(app), (8, 21, 26))
        self.assertEqual(app._navigation.focus_key, ("candidate", 21))
        app._operations.stop_playback.assert_called_once_with()
        app._handle_key(curses.KEY_DOWN)
        self.assertEqual(app._navigation.focus_key, ("candidate", 26))
        app._handle_key(curses.KEY_LEFT)
        self.assertEqual(self.visible(app), (8, 14, 21, 26))
        self.assertEqual(app._navigation.focus_key, ("candidate", 14))
        self.assertEqual(
            app._operations.play_take.call_args_list,
            [call(app.session, n) for n in (21, 26, 14)],
        )
        self.assertIs(app.session.candidates, original)
        self.assertEqual(app.session.accept_calls, [])
        self.assertEqual(app.session.discard_calls, 0)

    def test_end_and_all_hidden_remain_safe_and_recover_in_reverse_order(self):
        app = self.make_audition((1, 2))
        app._operations.start_generation = Mock(return_value=())
        focus_candidate(app, 2)
        app._operations.play_take.reset_mock()
        app._handle_key(curses.KEY_RIGHT)
        self.assertEqual(app._navigation.focus_key, ("candidate_end", None))
        app._operations.play_take.assert_not_called()
        app._handle_key("\n")
        app._operations.start_generation.assert_not_called()
        app._handle_key(curses.KEY_HOME)
        self.assertEqual(app._navigation.focus_key, ("candidate", 1))
        app._handle_key(curses.KEY_RIGHT)
        self.assertEqual(self.visible(app), ())
        self.assertEqual(app._navigation.focus_key, ("candidate_end", None))
        self.assertIn("No remaining Takes. [←] Undo", str(navigation_document(app, 100)))
        app._handle_key("\n")
        self.assertEqual(app.session.accept_calls, [])
        self.assertIn(("clear_candidates", None), navigation_items(app))
        app._handle_key(curses.KEY_LEFT)
        self.assertEqual(self.visible(app), (1,))
        self.assertEqual(app._navigation.focus_key, ("candidate", 1))
        app._handle_key("u")
        self.assertEqual(self.visible(app), (1, 2))
        self.assertEqual(app._navigation.focus_key, ("candidate", 2))
        app._handle_key(curses.KEY_DOWN)
        self.assertEqual(app._navigation.focus_key, ("candidate_end", None))

    def test_hidden_browser_plays_restores_without_saving_and_escape_returns(self):
        app = self.make_audition((1, 2, 3, 4))
        focus_candidate(app, 1)
        app._handle_key(curses.KEY_RIGHT)
        app._handle_key(curses.KEY_RIGHT)
        app._handle_key("T")
        self.assertEqual(self.visible(app), (1, 2))
        self.assertEqual(app._navigation.focus_key, ("candidate", 1))
        app._operations.play_take.assert_called_with(app.session, 1)
        app._handle_key(curses.KEY_DOWN)
        app._operations.play_take.assert_called_with(app.session, 2)
        app._handle_key(curses.KEY_RIGHT)
        app._handle_key(curses.KEY_LEFT)
        self.assertEqual(self.visible(app), (1, 2))
        app._handle_key("\x1b")
        self.assertEqual(app._navigation.focus_key, ("candidate", 3))
        self.assertEqual(self.visible(app), (3, 4))
        app._handle_key("t")
        app._handle_key("\n")
        self.assertEqual(self.visible(app), (1, 3, 4))
        self.assertEqual(app._navigation.focus_key, ("candidate", 1))
        app._operations.play_take.assert_called_with(app.session, 1)
        app._handle_key("U")
        self.assertEqual(self.visible(app), (1, 2, 3, 4))
        self.assertEqual(app._navigation.focus_key, ("candidate", 2))
        self.assertEqual(app.session.accept_calls, [])

    def test_original_number_jumps_refuse_hidden_and_keep_number_editor_inert(self):
        app = self.make_audition((2, 8, 14, 21, 26))
        focus_candidate(app, 14)
        app._handle_key(curses.KEY_RIGHT)
        focus_candidate(app, 2)
        app._handle_key(curses.KEY_RIGHT)
        app._operations.play_take.reset_mock()
        app._handle_key("2")
        self.assertIn("hidden", app._status)
        self.assertEqual(app._navigation.focus_key, ("candidate", 8))
        for key in ("0", "1", curses.KEY_RIGHT, curses.KEY_LEFT, "4", "\n"):
            app._handle_key(key)
        self.assertIn("hidden", app._status)
        self.assertEqual(self.visible(app), (8, 21, 26))
        app._operations.play_take.assert_not_called()
        for key in ("0", "2", "6", "\n"):
            app._handle_key(key)
        app._operations.play_take.assert_called_once_with(app.session, 26)

    def test_accepted_take_left_arrow_and_normal_editor_right_arrow(self):
        app = self.make_audition((1, 2, 3))
        item = app._batch.batch.items[0]
        item.mark_accepted(1)
        item.mark_accepted(3)
        focus_candidate(app, 1)
        app._handle_key(curses.KEY_RIGHT)
        self.assertIn("accepted", app._status)
        self.assertEqual(self.visible(app), (1, 2, 3))
        self.assertEqual(item.accepted_take_numbers, frozenset({1, 3}))
        focus_candidate(app, 2)
        app._handle_key(curses.KEY_LEFT)
        self.assertEqual(self.visible(app), (1, 2, 3))
        app._handle_key("e")
        app._handle_key(curses.KEY_RIGHT)
        self.assertIsNotNone(app._editor_controller.editor)
        self.assertEqual(self.visible(app), (1, 2, 3))
        self.assertEqual(item.accepted_take_numbers, frozenset({1, 3}))

    def test_left_undo_does_not_override_pronunciation_or_generation_adjustments(self):
        app = self.make_audition((1, 2, 3))
        focus_candidate(app, 1)
        app._handle_key(curses.KEY_RIGHT)
        set_navigation_focus(app, ("pronunciation", 0))
        app._editor_controller.adjust_pronunciation = Mock(return_value=())
        app._handle_key(curses.KEY_LEFT)
        app._editor_controller.adjust_pronunciation.assert_called_once()
        self.assertEqual(self.visible(app), (2, 3))

        set_navigation_focus(app, ("generate", None))
        app._batch_item_controller.adjust_take_count = Mock()
        app._handle_key(curses.KEY_LEFT)
        app._batch_item_controller.adjust_take_count.assert_called_once()
        self.assertEqual(self.visible(app), (2, 3))
        # The pre-existing U alias works even outside the candidate section.
        app._handle_key("U")
        self.assertEqual(self.visible(app), (1, 2, 3))
        self.assertEqual(app._navigation.focus_key, ("candidate", 1))

    def test_caption_switch_generation_replacement_and_clear_retire_only_changed_takes(self):
        app = self.make_audition((1, 2, 3))
        first = app.session
        second = FakeSession(candidates=(candidate(1), candidate(2)))
        app._batch.batch.add_item(CaptionBatchItem(second))
        focus_candidate(app, 1)
        app._handle_key(curses.KEY_RIGHT)
        app._handle_key(curses.KEY_RIGHT)
        app._handle_key("]")
        self.assertIs(app.session, second)
        self.assertEqual(self.visible(app), (1, 2))
        app._handle_key("[")
        self.assertIs(app.session, first)
        self.assertEqual(self.visible(app), (3,))
        # Replace the most recently excluded candidate at the same number.
        old = first.candidates
        first.candidates = (old[0], candidate(2), old[2])
        self.assertEqual(self.visible(app), (2, 3))
        app._handle_key("u")
        self.assertEqual(app._navigation.focus_key, ("candidate", 1))
        self.assertEqual(self.visible(app), (1, 2, 3))
        app._handle_key(curses.KEY_RIGHT)
        first.candidates = ()
        self.assertEqual(self.visible(app), ())
        first.candidates = tuple(candidate(n) for n in (1, 2, 3))
        self.assertEqual(self.visible(app), (1, 2, 3))
        before = app._navigation.focus_key
        app._handle_key("u")
        self.assertEqual(app._navigation.focus_key, before)

    def test_regeneration_pending_slots_are_not_reviewable_until_ready(self):
        app = self.make_audition((1, 2, 3))
        session = app.session
        focus_candidate(app, 1)
        app._handle_key(curses.KEY_RIGHT)
        app._handle_key(curses.KEY_RIGHT)
        self.assertEqual(self.visible(app), (3,))
        # Hold the production background worker before it replaces the hidden
        # candidate objects, so this exercises the actual event/selection race.
        started, release = Event(), Event()
        self.addCleanup(app._operations.join_worker)
        self.addCleanup(release.set)

        def regenerate(**kwargs):
            started.set()
            if not release.wait(timeout=5):
                raise RuntimeError("replacement was not released")
            for number in (1, 2, 3):
                replacement = candidate(number)
                session.candidates = tuple(
                    replacement if take.number == number else take
                    for take in session.candidates
                )
                yield replacement

        session.regenerate_all_takes = regenerate
        app._handle_key("g")
        self.assertTrue(started.wait(timeout=2))
        try:
            app._operations.play_take.reset_mock()
            app._handle_key("T")
            self.assertEqual(self.visible(app), ())
            self.assertNotIn("Hidden (", str(navigation_document(app, 100)))
            app._operations.play_take.assert_not_called()
        finally:
            release.set()
        app._operations.join_worker()
        app._consume_events()
        self.assertFalse(app._operations.busy)
        self.assertEqual(self.visible(app), (1, 2, 3))
        # Old exclusions retire with the exact replaced recordings.
        self.assertNotIn("Hidden (", str(navigation_document(app, 100)))
        app._handle_key("T")
        self.assertEqual(self.visible(app), (1, 2, 3))

    def test_partial_regeneration_preserves_only_unreplaced_hidden_identity(self):
        app = self.make_audition((1, 2, 3))
        session = app.session
        focus_candidate(app, 1)
        app._handle_key(curses.KEY_RIGHT)
        app._handle_key(curses.KEY_RIGHT)
        after_first, release = Event(), Event()
        self.addCleanup(app._operations.join_worker)
        self.addCleanup(release.set)

        def regenerate(**kwargs):
            replacement = candidate(1)
            session.candidates = (replacement, *session.candidates[1:])
            yield replacement
            after_first.set()  # First Ready event has been enqueued.
            if not release.wait(timeout=5):
                raise RuntimeError("replacement was not released")
            raise RuntimeError("second Take failed")

        session.regenerate_all_takes = regenerate
        app._handle_key("g")
        self.assertTrue(after_first.wait(timeout=2))
        try:
            app._consume_events()
            self.assertEqual(self.visible(app), (1,))
            app._operations.play_take.reset_mock()
            app._handle_key("T")
            self.assertEqual(self.visible(app), (1,))
            app._operations.play_take.assert_not_called()
        finally:
            release.set()
        app._operations.join_worker()
        app._consume_events()
        app._handle_key("T")
        self.assertEqual(self.visible(app), (2,))
        self.assertEqual(app._navigation.focus_key, ("candidate", 2))
        app._operations.play_take.assert_called_once_with(session, 2)
        app._handle_key("\n")
        self.assertEqual(self.visible(app), (1, 2, 3))
        self.assertEqual(session.accept_calls, [])

    def test_hidden_browser_remains_available_during_other_caption_generation(self):
        app = self.make_audition((1, 2))
        session = app.session
        focus_candidate(app, 1)
        app._handle_key(curses.KEY_RIGHT)
        sibling = CaptionBatchItem(FakeSession(candidates=()))
        app._batch.batch.add_item(sibling)
        started, release = Event(), Event()
        self.addCleanup(app._operations.join_worker)
        self.addCleanup(release.set)

        def generate():
            started.set()
            if not release.wait(timeout=5):
                raise RuntimeError("generation was not released")
            generated = candidate(1)
            sibling.session.candidates = (generated,)
            yield generated

        sibling.session.generate_takes = generate
        app._handle_key("]")
        app._handle_key("g")
        self.assertTrue(started.wait(timeout=2))
        try:
            app._handle_key("[")
            self.assertIs(app.session, session)
            app._handle_key("T")
            self.assertEqual(self.visible(app), (1,))
            self.assertEqual(app._navigation.focus_key, ("candidate", 1))
            app._operations.play_take.assert_called_with(session, 1)
            app._operations.play_take.reset_mock()
        finally:
            release.set()
        app._operations.join_worker()
        app._consume_events()
        self.assertEqual(self.visible(app), (1,))
        self.assertEqual(app._navigation.focus_key, ("candidate", 1))
        app._operations.play_take.assert_not_called()
        app._handle_key("\n")
        self.assertEqual(self.visible(app), (1, 2))
        self.assertEqual(app.session.accept_calls, [])

    def test_scrolled_candidate_view_keeps_counts_and_review_prompts_visible(self):
        app = self.make_audition(range(1, 51))
        focus_candidate(app, 42)
        app._handle_key(curses.KEY_RIGHT)
        app._screen = FakeScreen(rows=20, columns=80)
        app._render()
        rendered = self.rendered(app._screen)
        self.assertEqual(rendered.count("Candidates (49)"), 1)
        self.assertNotIn("[→] Hide & next", rendered)
        self.assertIn("[←] Undo", rendered)
        self.assertIn("[T] Hidden (1)", rendered)
        self.assertIn("Take 43", rendered)
        self.assertNotIn("Take 42  Neutral", rendered)
        app._handle_key("T")
        app._render()
        rendered = self.rendered(app._screen)
        self.assertIn("Hidden (1)", rendered)
        self.assertIn("Take 42", rendered)
        self.assertIn("[Enter] Restore", rendered)
        self.assertNotIn("Take 43", rendered)


if __name__ == "__main__":
    import unittest
    unittest.main()
