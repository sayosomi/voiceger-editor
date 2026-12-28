import curses
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from voiceger_editor.caption_batch import CaptionBatch
from voiceger_editor.tui_output_path import BeginOutputPathEditIntent
from voiceger_editor.tui_batch import (
    AddCaptions,
    BatchActionBindings,
    GenerateSelected,
    OpenBatchDictionary,
    OpenBatchHelp,
    OpenBatchItem,
    OpenBatchRead,
    OpenBatchSettings,
    EditBatchOutput,
    OpenBatchWrite,
    QuitBatch,
    ReportBatchStatus,
    TuiBatchController,
)


class FakeSession:
    def __init__(self, caption, *, prepared=True):
        self.caption = caption
        self.is_prepared = prepared
        self.candidates = []
        self.closed = False
        self.close_calls = 0

    def close(self):
        self.closed = True
        self.close_calls += 1


class TuiBatchControllerTests(unittest.TestCase):
    def make_controller(self, text=""):
        controller = TuiBatchController(default_take_count=4)
        if text:
            controller.add_captions(text, session_factory=FakeSession)
        return controller

    def make_bindings(self):
        operations = Mock()
        operations.busy = False
        operations.operation_resource_busy = False
        operations.worker_operation = None
        operations.item_mutation_conflict_status.return_value = None
        operations.start_batch_generation.return_value = ()
        operations.start_session_preparation.return_value = ()
        operations.generation_conflict_status.return_value = None
        navigation = SimpleNamespace(
            focus_key=("settings", None),
            revision=7,
            mark_context_change=Mock(),
            reset_pronunciation_index=Mock(),
        )
        return BatchActionBindings(
            operations=operations,
            navigation=navigation,
            editor_controller=SimpleNamespace(clear_groupings=Mock()),
            dictionary_controller=SimpleNamespace(open_menu=Mock(return_value=())),
            set_session=Mock(),
            set_status=Mock(),
            open_caption_editor=Mock(),
            change_settings=Mock(),
            open_settings_editor=Mock(),
            open_batch_read=Mock(),
            open_batch_write=Mock(),
            dispatch_editor_intents=Mock(),
            dispatch_operation_effects=Mock(),
            open_help=Mock(),
            activate_quit=Mock(),
            initialize_open_item=Mock(),
        )

    def test_batch_list_initial_focus_matches_available_primary_work(self):
        empty = self.make_controller()
        self.assertEqual(empty.focus_key, ("add_captions", None))

        populated = self.make_controller("first\nsecond")
        self.assertEqual(populated.focus_key, ("caption", 0))

    def test_batch_list_items_keep_settings_captions_and_actions_in_vertical_order(self):
        controller = self.make_controller("first\nsecond")
        self.assertEqual(
            controller.navigation_items(),
            (
                ("settings", None),
                ("output", None),
                ("caption", 0),
                ("caption", 1),
                ("add_captions", None),
                ("generate_selected", None),
                ("read_batch", None),
                ("write_batch", None),
                ("dictionary", None),
                ("help", None),
                ("quit", None),
            ),
        )

    def test_space_toggles_focused_caption_without_changing_focus(self):
        controller = self.make_controller("first\nsecond")
        controller.focus_key = ("caption", 1)

        self.assertTrue(controller.batch.items[1].included_for_generation)
        self.assertEqual(controller.handle_key(" "), ())
        self.assertFalse(controller.batch.items[1].included_for_generation)
        self.assertEqual(controller.focus_key, ("caption", 1))

        controller.handle_key(" ")
        self.assertTrue(controller.batch.items[1].included_for_generation)

    def test_x_requests_delete_only_for_focused_caption_and_escape_cancels(self):
        controller = self.make_controller("first\nsecond")
        target = controller.batch.items[1]
        controller.focus_key = ("settings", None)

        self.assertEqual(controller.handle_key("x"), ())
        self.assertFalse(controller.delete_confirmation_active)

        controller.focus_key = ("caption", 1)
        self.assertEqual(controller.handle_key("x"), ())
        self.assertTrue(controller.delete_confirmation_active)
        self.assertEqual(controller.delete_confirmation_caption, "second")
        self.assertTrue(target.included_for_generation)

        self.assertEqual(controller.handle_key(" "), ())
        self.assertTrue(target.included_for_generation)
        self.assertEqual(controller.handle_key("\x1b"), ())
        self.assertFalse(controller.delete_confirmation_active)
        self.assertEqual(controller.focus_key, ("caption", 1))
        self.assertEqual(
            [item.caption for item in controller.batch.items],
            ["first", "second"],
        )
        self.assertEqual(target.session.close_calls, 0)

    def test_operation_owned_caption_cannot_open_or_confirm_delete(self):
        controller = self.make_controller("first\nsecond")
        target = controller.batch.items[1]
        controller.focus_key = ("caption", 1)
        operations = Mock()
        conflict = SimpleNamespace(message="Caption 2 is currently generating")
        operations.item_mutation_conflict_status.return_value = conflict

        actions = controller.handle_key("x", operations=operations)

        self.assertFalse(controller.delete_confirmation_active)
        self.assertEqual(len(actions), 1)
        self.assertIs(actions[0].status, conflict)
        operations.item_mutation_conflict_status.assert_called_once_with(
            controller.batch,
            target.item_id,
            action="deleting Caption",
        )

        operations.item_mutation_conflict_status.return_value = None
        controller.handle_key("x", operations=operations)
        self.assertTrue(controller.delete_confirmation_active)
        operations.item_mutation_conflict_status.return_value = conflict

        actions = controller.handle_key("d", operations=operations)

        self.assertTrue(controller.delete_confirmation_active)
        self.assertEqual([item.caption for item in controller.batch.items], ["first", "second"])
        self.assertIs(actions[0].status, conflict)

    def test_open_item_delete_cancel_keeps_item_and_confirm_returns_to_list(self):
        controller = self.make_controller("first\nsecond")
        target = controller.batch.items[1]
        controller.focus_key = ("caption", 1)
        controller.open_item(1)

        controller.request_delete_open_item()
        self.assertTrue(controller.delete_confirmation_active)
        self.assertEqual(controller.delete_confirmation_caption, "second")
        controller.handle_key("\x1b")

        self.assertTrue(controller.in_item)
        self.assertEqual(controller.item_title, "BATCH ITEM")
        self.assertEqual(controller.item_position, (2, 2))
        self.assertEqual(target.session.close_calls, 0)

        controller.request_delete_open_item()
        controller.handle_key("d")

        self.assertFalse(controller.in_item)
        self.assertEqual(
            [item.caption for item in controller.batch.items],
            ["first"],
        )
        self.assertEqual(controller.focus_key, ("caption", 0))
        self.assertEqual(target.session.close_calls, 1)

    def test_delete_confirmation_uses_modal_arrow_and_enter_semantics(self):
        controller = self.make_controller("first\nsecond")
        controller.focus_key = ("caption", 1)
        controller.handle_key("x")

        self.assertEqual(controller.delete_confirmation_selection, "cancel")
        controller.handle_key(curses.KEY_DOWN)
        self.assertEqual(controller.delete_confirmation_selection, "cancel")
        controller.handle_key("\n")

        self.assertFalse(controller.delete_confirmation_active)
        self.assertEqual(
            [item.caption for item in controller.batch.items],
            ["first", "second"],
        )

        controller.handle_key("x")
        controller.handle_key(curses.KEY_UP)
        self.assertEqual(controller.delete_confirmation_selection, "delete")
        controller.handle_key("\n")

        self.assertEqual(
            [item.caption for item in controller.batch.items],
            ["first"],
        )

    def test_confirmed_delete_targets_pending_stable_id_and_closes_only_removed_session(self):
        controller = self.make_controller("first\nsecond\nthird")
        target = controller.batch.items[1]
        survivors = (controller.batch.items[0], controller.batch.items[2])
        controller.focus_key = ("caption", 1)
        controller.handle_key("x")

        controller.batch.move_item(target.item_id, 0)
        controller.handle_key("d")

        self.assertFalse(controller.delete_confirmation_active)
        self.assertEqual(
            [item.caption for item in controller.batch.items],
            ["first", "third"],
        )
        self.assertEqual(target.session.close_calls, 1)
        self.assertEqual([item.session.close_calls for item in survivors], [0, 0])
        self.assertEqual(controller.focus_key, ("caption", 0))

        controller.close_sessions()
        self.assertEqual(target.session.close_calls, 1)
        self.assertEqual([item.session.close_calls for item in survivors], [1, 1])

    def test_delete_repairs_focus_for_first_middle_last_and_final_caption(self):
        cases = (
            (0, ["second", "third"], ("caption", 0)),
            (1, ["first", "third"], ("caption", 1)),
            (2, ["first", "second"], ("caption", 1)),
        )
        for index, expected_captions, expected_focus in cases:
            with self.subTest(index=index):
                controller = self.make_controller("first\nsecond\nthird")
                controller.focus_key = ("caption", index)
                controller.handle_key("x")
                controller.handle_key("d")
                self.assertEqual(
                    [item.caption for item in controller.batch.items],
                    expected_captions,
                )
                self.assertEqual(controller.focus_key, expected_focus)

        final = self.make_controller("only")
        only_session = final.batch.items[0].session
        final.focus_key = ("caption", 0)
        final.handle_key("x")
        final.handle_key("d")
        self.assertEqual(final.batch.items, ())
        self.assertEqual(final.focus_key, ("add_captions", None))
        self.assertEqual(only_session.close_calls, 1)

    def test_open_item_identity_survives_reordering(self):
        controller = self.make_controller("first\nsecond")
        target = controller.batch.items[1]
        controller.open_item(1)

        controller.batch.move_item(target.item_id, 0)

        self.assertEqual(controller.open_item_id, target.item_id)
        self.assertEqual(controller.item_index, 0)
        self.assertEqual(controller.item_title, "BATCH ITEM")
        self.assertEqual(controller.item_position, (1, 2))

    def test_complete_acceptance_marks_stable_item_and_stays_open(self):
        controller = self.make_controller("first\nsecond\nthird")
        target = controller.batch.items[1]
        controller.open_item(1)

        controller.batch.move_item(target.item_id, 0)
        controller.complete_acceptance(target.item_id, 2)

        self.assertTrue(target.is_accepted)
        self.assertEqual(target.accepted_take_number, 2)
        self.assertTrue(controller.in_item)
        self.assertEqual(controller.open_item_id, target.item_id)
        self.assertEqual(controller.item_position, (1, 3))

    def test_enter_opens_focused_caption_by_list_position(self):
        controller = self.make_controller("first\nsecond")
        controller.focus_key = ("caption", 1)

        self.assertEqual(controller.handle_key("\n"), (OpenBatchItem(1),))
        session = controller.open_item(1)
        self.assertIs(session, controller.batch.items[1].session)
        self.assertTrue(controller.in_item)
        self.assertEqual(controller.item_title, "BATCH ITEM")
        self.assertEqual(controller.item_position, (2, 2))

        controller.close_item()
        self.assertFalse(controller.in_item)
        self.assertEqual(controller.focus_key, ("caption", 1))

    def test_batch_list_settings_row_activates_settings_without_arrow_adjustment(self):
        controller = self.make_controller("first")
        controller.focus_key = ("settings", None)

        self.assertEqual(controller.handle_key(curses.KEY_RIGHT), ())
        self.assertEqual(controller.handle_key(curses.KEY_LEFT), ())
        self.assertEqual(controller.handle_key("\n"), (OpenBatchSettings(),))

    def test_output_row_enter_uses_shared_editor_intent(self):
        controller = self.make_controller("first")
        controller.focus_key = ("output", None)
        self.assertEqual(controller.handle_key("\n"), (EditBatchOutput(),))
        self.assertEqual(controller.handle_key("f"), (EditBatchOutput(),))

        bindings = self.make_bindings()
        controller.dispatch_actions((EditBatchOutput(),), bindings)
        bindings.dispatch_editor_intents.assert_called_once_with(
            (BeginOutputPathEditIntent("batch_list"),)
        )
        bindings.open_settings_editor.assert_not_called()

    def test_batch_list_shortcuts_emit_settled_actions(self):
        controller = self.make_controller("first")
        expected = {
            "a": AddCaptions(),
            "g": GenerateSelected(),
            "r": OpenBatchRead(),
            "w": OpenBatchWrite(),
            "s": OpenBatchSettings(),
            "f": EditBatchOutput(),
            "d": OpenBatchDictionary(),
            "?": OpenBatchHelp(),
            "q": QuitBatch(),
            "Q": QuitBatch(),
        }
        for key, action in expected.items():
            with self.subTest(key=key):
                self.assertEqual(controller.handle_key(key), (action,))

    def test_dispatch_open_item_owns_batch_item_transition_policy(self):
        controller = self.make_controller("first\nsecond")
        bindings = self.make_bindings()

        controller.dispatch_actions((OpenBatchItem(1),), bindings)

        bindings.operations.stop_playback.assert_called_once_with()
        bindings.operations.clear_current_take.assert_called_once_with()
        bindings.navigation.mark_context_change.assert_called_once_with()
        bindings.editor_controller.clear_groupings.assert_called_once_with()
        bindings.set_session.assert_called_once_with(
            controller.batch.items[1].session
        )
        self.assertEqual(bindings.navigation.focus_key, ("caption", None))
        bindings.navigation.reset_pronunciation_index.assert_called_once_with()
        bindings.initialize_open_item.assert_called_once_with()
        bindings.set_status.assert_called_once_with("")
        self.assertEqual(controller.item_title, "BATCH ITEM")
        self.assertEqual(controller.item_position, (2, 2))

        bindings.operations.start_session_preparation.assert_not_called()

    def test_dispatch_open_unprepared_item_defers_pronunciation_preparation(self):
        controller = TuiBatchController(default_take_count=4)
        controller.add_caption(
            "slow caption",
            session_factory=lambda caption: FakeSession(
                caption,
                prepared=False,
            ),
        )
        bindings = self.make_bindings()
        effects = (SimpleNamespace(kind="prepare"),)
        bindings.operations.start_session_preparation.return_value = effects
        session = controller.batch.items[0].session

        controller.dispatch_actions((OpenBatchItem(0),), bindings)

        bindings.set_session.assert_called_once_with(session)
        bindings.set_status.assert_called_once_with("")
        bindings.operations.start_session_preparation.assert_called_once_with(
            session,
            rebuild=False,
            item_id=controller.batch.items[0].item_id,
        )
        bindings.dispatch_operation_effects.assert_called_once_with(effects)

    def test_dispatch_read_write_open_recipe_flow_only_when_idle(self):
        controller = self.make_controller("first")
        bindings = self.make_bindings()

        controller.dispatch_actions((OpenBatchRead(), OpenBatchWrite()), bindings)

        bindings.open_batch_read.assert_called_once_with()
        bindings.open_batch_write.assert_called_once_with()

        bindings.open_batch_read.reset_mock()
        bindings.open_batch_write.reset_mock()
        bindings.operations.operation_resource_busy = True

        controller.dispatch_actions((OpenBatchRead(),), bindings)
        self.assertIn("before reading a batch", str(bindings.set_status.call_args.args[0]))
        bindings.open_batch_read.assert_not_called()

        controller.dispatch_actions((OpenBatchWrite(),), bindings)
        self.assertIn("before writing a batch", str(bindings.set_status.call_args.args[0]))
        bindings.open_batch_write.assert_not_called()

    def test_replace_batch_closes_old_sessions_and_resets_list_focus(self):
        controller = self.make_controller("old first\nold second")
        previous_sessions = controller.sessions
        controller.open_item(1)
        controller.request_delete_open_item()

        replacement = CaptionBatch(default_take_count=7)
        replacement.add_captions_from_text(
            "new first\nnew second",
            session_factory=FakeSession,
        )

        controller.replace_batch(replacement)

        self.assertIs(controller.batch, replacement)
        self.assertFalse(controller.in_item)
        self.assertFalse(controller.delete_confirmation_active)
        self.assertEqual(controller.focus_key, ("caption", 0))
        self.assertTrue(all(session.closed for session in previous_sessions))
        self.assertTrue(
            all(not item.session.closed for item in replacement.items)
        )

        empty = CaptionBatch(default_take_count=3)
        replacement_sessions = tuple(item.session for item in replacement.items)
        controller.replace_batch(empty)
        self.assertEqual(controller.focus_key, ("add_captions", None))
        self.assertTrue(all(session.closed for session in replacement_sessions))

    def test_dispatch_generate_selected_uses_owned_batch_and_navigation_revision(self):
        controller = self.make_controller("first\nsecond")
        bindings = self.make_bindings()
        effects = (SimpleNamespace(kind="effect"),)
        bindings.operations.start_batch_generation.return_value = effects

        controller.dispatch_actions((GenerateSelected(),), bindings)

        bindings.operations.start_batch_generation.assert_called_once_with(
            controller.batch,
            navigation_revision=7,
        )
        bindings.dispatch_operation_effects.assert_called_once_with(effects)

    def test_dispatch_generation_preserves_acceptance_until_replacement_ready(self):
        controller = self.make_controller("first\nsecond")
        first, second = controller.batch.items
        controller.batch.mark_accepted(first.item_id, 1)
        controller.batch.mark_accepted(second.item_id, 1)
        second.included_for_generation = False
        bindings = self.make_bindings()

        def start_batch_generation(_batch, *, navigation_revision):
            bindings.operations.busy = True
            bindings.operations.worker_operation = "batch_generate"
            return ()

        bindings.operations.start_batch_generation.side_effect = start_batch_generation
        controller.dispatch_actions((GenerateSelected(),), bindings)

        self.assertTrue(first.is_accepted)
        self.assertTrue(second.is_accepted)

    def test_replacement_invalidates_only_matching_item_acceptance(self):
        controller = self.make_controller("first\nsecond")
        first, second = controller.batch.items
        controller.batch.mark_accepted(first.item_id, 2)
        controller.batch.mark_accepted(second.item_id, 1)

        controller.invalidate_acceptance_for_replacement(first.item_id, 1)

        self.assertTrue(first.is_accepted)
        self.assertTrue(second.is_accepted)

        controller.invalidate_acceptance_for_replacement(first.item_id, 2)

        self.assertFalse(first.is_accepted)
        self.assertTrue(second.is_accepted)

    def test_invalidation_removes_only_replaced_take_from_accepted_set(self):
        controller = self.make_controller("first")
        item = controller.batch.items[0]
        for number in (1, 3, 4):
            controller.complete_acceptance(item.item_id, number)

        controller.invalidate_acceptance_for_replacement(item.item_id, 3)
        self.assertEqual(item.accepted_take_numbers, frozenset({1, 4}))
        controller.invalidate_acceptance_for_replacement(item.item_id, 2)
        self.assertEqual(item.accepted_take_numbers, frozenset({1, 4}))
        controller.clear_acceptances()
        self.assertEqual(item.accepted_take_numbers, frozenset())

    def test_add_captions_uses_frontend_neutral_multiline_model(self):
        controller = self.make_controller()
        controller.add_captions(
            "first\n\nsecond\nthird",
            session_factory=FakeSession,
        )
        self.assertEqual(
            [item.caption for item in controller.batch.items],
            ["first", "second", "third"],
        )
        self.assertTrue(
            all(item.included_for_generation for item in controller.batch.items)
        )

    def test_close_sessions_closes_every_owned_item_session(self):
        controller = self.make_controller("first\nsecond")
        sessions = controller.sessions
        controller.close_sessions()
        self.assertTrue(all(session.closed for session in sessions))


    def test_numeric_shortcuts_open_existing_caption_numbers_directly(self):
        controller = self.make_controller(
            "\n".join(f"caption {number}" for number in range(1, 10))
        )

        self.assertEqual(controller.handle_key("1"), (OpenBatchItem(0),))
        self.assertEqual(controller.focus_key, ("caption", 0))
        self.assertEqual(controller.handle_key("9"), (OpenBatchItem(8),))
        self.assertEqual(controller.focus_key, ("caption", 8))

    def test_unavailable_direct_digit_is_a_harmless_no_op(self):
        controller = self.make_controller("first\nsecond")
        original_focus = controller.focus_key

        self.assertEqual(controller.handle_key("9"), ())
        self.assertEqual(controller.focus_key, original_focus)
        self.assertFalse(controller.number_jump_active)

    def test_zero_enters_jump_mode_and_multi_digit_enter_opens_caption(self):
        controller = self.make_controller(
            "\n".join(f"caption {number}" for number in range(1, 13))
        )

        self.assertEqual(controller.handle_key("0"), ())
        self.assertTrue(controller.number_jump_active)
        controller.handle_key("1")
        controller.handle_key("1")
        self.assertEqual(controller.number_jump_value, "11")

        self.assertEqual(controller.handle_key("\n"), (OpenBatchItem(10),))
        self.assertFalse(controller.number_jump_active)
        self.assertEqual(controller.focus_key, ("caption", 10))

    def test_jump_escape_cancels_without_opening(self):
        controller = self.make_controller(
            "\n".join(f"caption {number}" for number in range(1, 13))
        )
        original_focus = controller.focus_key
        controller.handle_key("0")
        controller.handle_key("1")

        self.assertEqual(controller.handle_key("\x1b"), ())
        self.assertFalse(controller.number_jump_active)
        self.assertEqual(controller.focus_key, original_focus)
        self.assertFalse(controller.in_item)

    def test_invalid_jump_warns_stays_active_and_suppresses_batch_shortcuts(self):
        controller = self.make_controller(
            "\n".join(f"caption {number}" for number in range(1, 13))
        )
        controller.handle_key("0")
        controller.handle_key("1")
        controller.handle_key("3")

        actions = controller.handle_key("\n")

        self.assertEqual(len(actions), 1)
        self.assertIsInstance(actions[0], ReportBatchStatus)
        self.assertEqual(str(actions[0].status), "Enter a number from 1 to 12.")
        self.assertTrue(controller.number_jump_active)
        self.assertEqual(controller.number_jump_value, "13")
        self.assertEqual(controller.handle_key("a"), ())
        self.assertTrue(controller.number_jump_active)

    def test_existing_navigation_and_actions_resume_after_jump_cancel(self):
        controller = self.make_controller(
            "\n".join(f"caption {number}" for number in range(1, 13))
        )
        controller.handle_key("0")
        controller.handle_key("\x1b")

        controller.handle_key(curses.KEY_DOWN)
        self.assertEqual(controller.focus_key, ("caption", 1))
        included = controller.batch.items[1].included_for_generation
        controller.handle_key(" ")
        self.assertNotEqual(
            controller.batch.items[1].included_for_generation,
            included,
        )
        self.assertEqual(controller.handle_key("\n"), (OpenBatchItem(1),))
        self.assertEqual(controller.handle_key("a"), (AddCaptions(),))


from threading import Event, current_thread, main_thread
from voiceger_editor.caption_batch import CaptionBatchItem
from voiceger_editor.session import UtteranceSession
from voiceger_editor.tui_status import StatusKind, warning_status
from tests.tui_app_test_support import TuiAppTestCase, FakeScreen, FakeSession as AppFakeSession, candidate, focus_candidate, mixed_query

class TuiBatchIntegrationTests(TuiAppTestCase):
    def test_prepared_english_groups_do_not_reenter_voiceger_on_ui_thread(self):
        app = self.make_app(query=mixed_query())
        ops = app._operations
        release = Event()

        def generate():
            if not release.wait(timeout=5):
                raise RuntimeError("generation was not released")
            yield candidate(1)

        def analyze(text):
            if current_thread() is main_thread():
                raise AssertionError("UI would wait for the Voiceger synthesis lock")
            return (("hello", ("HH", "AH0")), ("world", ("W", "ER1", "L", "D")))

        with patch("voiceger_editor.session.get_style"):
            target = UtteranceSession.from_caption(
                adapter=app.adapter, caption="hello world", settings=app.settings,
            )
        app._batch.batch.add_item(CaptionBatchItem(target))
        app.session.generate_takes = generate
        self.addCleanup(ops.join_worker)
        self.addCleanup(release.set)
        app._handle_key("g")
        app.adapter.english_word_phoneme_groups.reset_mock()
        app.adapter.english_word_phoneme_groups.side_effect = analyze
        app._handle_key("]")
        ops.start_pending_worker()
        ops._caption_work.worker.join(timeout=2)
        app._consume_events()
        self.assertEqual(app._status, "Pronunciation prepared.")
        app._editor_controller.clear_groupings()
        self.assertEqual(len(app._pronunciation_rows()), 2)
        self.assertTrue(ops.generation_slot_busy)
        app.adapter.english_word_phoneme_groups.assert_called_once_with("hello world")

    def test_generation_failure_does_not_move_focus_on_newly_prepared_caption(self):
        app = self.make_app(query=mixed_query())
        generating = app.session
        target = AppFakeSession(query=mixed_query())
        target.caption = "雨hello"
        target.is_prepared = False
        app._batch.batch.add_item(CaptionBatchItem(target))
        ops = app._operations
        release = Event()

        def generate():
            if not release.wait(timeout=5):
                raise RuntimeError("generation was not released")
            raise RuntimeError("synthesis failed")

        generating.generate_takes = lambda: iter(generate, None)
        self.addCleanup(ops.join_worker)
        self.addCleanup(release.set)
        app._handle_key("g")
        app._handle_key("]")
        self.assertEqual(app._status, "Preparing pronunciation…")
        ops.start_pending_worker()
        ops._caption_work.worker.join(timeout=2)
        app._consume_events()
        self.assertTrue(target.is_prepared)
        app._handle_key("s")
        self.assertEqual(app._navigation.focus_key, ("item_style", None))
        release.set()
        ops.join_worker()
        app._consume_events()
        self.assertIn("Caption 1 generation failed: synthesis failed", app._status)
        self.assertEqual(app._navigation.focus_key, ("item_style", None))
        self.assertEqual(generating.discard_calls, 1)
        self.assertEqual(target.discard_calls, 0)

    def test_rebuild_failure_and_generation_completion_share_status_in_either_order(self):
        for prepare_first in (False, True):
            with self.subTest(prepare_first=prepare_first):
                app = self.make_app(query=mixed_query(), candidates=(candidate(1),))
                app.session.rebuild_error = RuntimeError("analysis failed")
                reviewed = app._batch.batch.items[0]
                reviewed.mark_accepted(1)
                generating = app._batch.batch.add_item(CaptionBatchItem(AppFakeSession()))
                release = Event()

                def generate():
                    if not release.wait(timeout=5):
                        raise RuntimeError("generation was not released")
                    yield from (candidate(n) for n in range(1, app.settings.take_count + 1))

                generating.session.generate_takes = generate
                ops = app._operations
                ops.play_take = Mock(return_value=())
                self.addCleanup(ops.join_worker)
                self.addCleanup(release.set)
                app._handle_key("]")
                app._handle_key("g")
                app._handle_key("[")
                app._handle_key("b")
                self.assertEqual(app._status, "Rebuilding pronunciation…")
                if prepare_first:
                    ops.start_pending_worker()
                    ops._caption_work.worker.join(timeout=2)
                    self.assertFalse(ops._caption_work.worker.is_alive())
                release.set()
                ops.worker.join(timeout=2)
                self.assertFalse(ops.worker.is_alive())
                ops.join_worker()
                app._consume_events()
                self.assertIs(app._status.kind, StatusKind.ERROR)
                self.assertTrue(app._status.startswith("Pronunciation was not rebuilt: analysis failed"))
                self.assertIn("Caption 2 generation finished", app._status)
                self.assertTrue(reviewed.is_take_accepted(1))
                self.assertEqual(reviewed.session.candidates, (candidate(1),))
                self.assertFalse(ops.busy)

    def test_generation_ends_while_rebuild_is_pending_after_caption_switch(self):
        app = self.make_app(query=mixed_query(), candidates=(candidate(1),))
        reviewed = app._batch.batch.items[0]
        reviewed.mark_accepted(1)
        reviewed.set_generation_outcome("completed")
        generating = app._batch.batch.add_item(CaptionBatchItem(AppFakeSession()))
        generating.session.generate_takes = lambda: (
            candidate(n) for n in range(1, app.settings.take_count + 1)
        )
        ops = app._operations
        self.addCleanup(ops.join_worker)
        ops.play_take = Mock(return_value=())
        app._handle_key("]")
        app._handle_key("g")
        app._handle_key("[")
        app._handle_key("b")
        app._handle_key("]")
        self.assertIs(app.session, generating.session)
        focus = app._navigation.focus_key
        ops.worker.join(timeout=2)
        app._consume_events()
        self.assertEqual(ops.worker_operation, "prepare")
        self.assertTrue(ops.worker_is_alive())
        self.assertEqual(ops.owned_item_ids, {reviewed.item_id})
        self.assertIn("Finishing pronunciation preparation", ops.request_shutdown()[0].status)
        ops.join_worker()
        app._consume_events()
        self.assertFalse(ops.busy)
        self.assertFalse(reviewed.is_accepted)
        self.assertIsNone(reviewed.generation_outcome)
        self.assertEqual(generating.generation_outcome, "completed")
        self.assertEqual(app._navigation.focus_key, focus)

    def test_open_and_rebuild_pronunciation_while_another_caption_generates(self):
        app = self.make_app(query=mixed_query())
        generating = app._batch.batch.items[0]
        target = AppFakeSession(query=mixed_query())
        target.caption = "雨hello"
        target.is_prepared = False
        other = app._batch.batch.add_item(CaptionBatchItem(target))
        ops = app._operations
        started, release = Event(), Event()

        def generate():
            started.set()
            if not release.wait(timeout=5):
                raise RuntimeError("generation was not released")
            yield candidate(1)

        generating.session.generate_takes = generate
        self.addCleanup(ops.join_worker)
        self.addCleanup(release.set)
        app._handle_key("g")
        self.assertTrue(started.wait(timeout=2))
        progress = ops.background_operation_progress
        app._handle_key("\x1b")
        app._handle_key("2")
        self.assertIs(app.session, target)
        self.assertEqual(app._status, "Preparing pronunciation…")
        self.assertFalse(target.is_prepared)
        self.assertEqual(ops.owned_item_ids, {generating.item_id, other.item_id})
        app._handle_key("b")
        self.assertIn("being prepared", app._status)
        ops.start_pending_worker()
        ops._caption_work.worker.join(timeout=2)
        app._consume_events()
        self.assertEqual(app._status, "Pronunciation prepared.")
        self.assertEqual(app._navigation.focus_key, ("pronunciation", 0))
        self.assertEqual(ops.background_operation_progress, progress)
        self.assertEqual(ops.owned_item_ids, {generating.item_id})

        target.utterance_manually_edited = True
        target.candidates = (candidate(1),)
        other.mark_accepted(1)
        other.set_generation_outcome("completed")
        app._handle_key("b")
        self.assertEqual(app._editor_controller.editor.kind, "build_confirmation")
        self.assertEqual(target.build_calls, 1)
        app._handle_key("r")
        self.assertEqual(app._status, "Rebuilding pronunciation…")
        ops.start_pending_worker()
        ops._caption_work.worker.join(timeout=2)
        app._consume_events()
        self.assertEqual(app._status, "Pronunciation rebuilt from Caption.")
        self.assertEqual(target.build_calls, 2)
        self.assertFalse(other.is_accepted)
        self.assertIsNone(other.generation_outcome)
        self.assertEqual(ops.background_operation_progress, progress)
        app._handle_key("\x03")
        self.assertTrue(ops.cancellation_requested)
        release.set()
        ops.join_worker()
        app._consume_events()
        self.assertFalse(ops.busy)
        self.assertEqual(generating.generation_outcome, "cancelled")
        self.assertIs(app.session, target)

    def test_same_poll_save_error_stays_visible_in_both_completion_orders(self):
        for save_first in (True, False):
            with self.subTest(save_first=save_first):
                app = self.make_app(query=mixed_query(), candidates=(candidate(18),))
                app.session.accept_error = OSError("disk full")
                other = CaptionBatchItem(AppFakeSession(query=mixed_query()))
                app._batch.batch.add_item(other)
                ops = app._operations
                ops.play_take = Mock(return_value=())
                release = Event()
                self.addCleanup(ops.join_worker)
                self.addCleanup(release.set)

                def generate():
                    if not release.wait(timeout=5):
                        raise RuntimeError("generation was not released")
                    yield candidate(1)

                other.session.generate_takes = generate
                ops.start_generation(
                    other.session, item_id=other.item_id, take_count=1,
                    navigation_revision=app._navigation.revision,
                )
                focus_candidate(app, 18)
                app._handle_key("\n")
                if save_first:
                    ops.start_pending_worker()
                    ops._caption_work.worker.join(timeout=2)
                    self.assertFalse(ops._caption_work.worker.is_alive())
                release.set()
                ops.worker.join(timeout=2)
                self.assertFalse(ops.worker.is_alive())
                ops.join_worker()
                app._consume_events()
                self.assertIs(app._status.kind, StatusKind.ERROR)
                self.assertTrue(app._status.startswith("Take 18 was not saved: disk full"))
                self.assertIn("Caption 2 generation finished", app._status)
                self.assertFalse(app._batch.batch.items[0].is_accepted)

    def test_enter_saves_take_while_another_caption_keeps_generating(self):
        app = self.make_app(query=mixed_query())
        generating = app._batch.batch.items[0]
        reviewed = CaptionBatchItem(AppFakeSession(
            query=mixed_query(), candidates=tuple(candidate(n) for n in range(1, 19))
        ))
        app._batch.batch.add_item(reviewed)
        operations = app._operations
        operations.play_take = Mock(return_value=())
        started, release = Event(), Event()

        def generate():
            started.set()
            if not release.wait(timeout=5):
                raise RuntimeError("generation was not released")
            yield candidate(1)

        generating.session.generate_takes = generate
        self.addCleanup(operations.join_worker)
        self.addCleanup(release.set)
        app._handle_key("g")
        self.assertTrue(started.wait(timeout=2))
        progress = operations.background_operation_progress
        app._handle_key("]")
        self.assertIs(app.session, reviewed.session)
        focus_candidate(app, 18)
        app._handle_key("\n")
        self.assertEqual(app._status, "Saving Take 18…")
        self.assertEqual(reviewed.session.accept_calls, [])
        self.assertEqual(operations.owned_item_ids, {generating.item_id, reviewed.item_id})
        self.assertIsNotNone(operations.settings_change_conflict_status(("output_dir",)))
        app._handle_key("\n")
        self.assertIn("a Take is being saved", app._status)

        operations.start_pending_worker()
        operations._caption_work.worker.join(timeout=2)
        app._consume_events()
        self.assertEqual(reviewed.session.accept_calls, [18])
        self.assertEqual(reviewed.accepted_take_numbers, {18})
        self.assertFalse(generating.is_accepted)
        self.assertEqual(app._status, "Saved accepted-18.wav.")
        self.assertEqual(operations.background_operation_progress, progress)
        self.assertEqual(operations.owned_item_ids, {generating.item_id})
        self.assertIsNone(operations.settings_change_conflict_status(("output_dir",)))
        self.assertTrue(operations.can_cancel_batch)
        operations.request_batch_cancellation()
        release.set()
        operations.join_worker()
        app._consume_events()
        self.assertFalse(operations.busy)
        self.assertIn("cancelled", app._status)
        self.assertTrue(reviewed.is_take_accepted(18))

    def test_other_batch_item_shows_busy_generate_and_explains_owner(self):
        app = self.make_app(query=mixed_query())
        first_item_id = app._batch.open_item_id
        second = AppFakeSession(query=mixed_query())
        second.caption = "second caption"
        app._batch.batch.add_item(CaptionBatchItem(second))
        app._operations.busy = True
        app._operations.worker_operation = "initial"
        app._operations._worker_item_id = first_item_id
        app._operations.operation_completed = 2
        app._operations.operation_total = 4
        app._operations._cancellation_event = Event()

        app._handle_key("\x1b")
        app._batch.focus_key = ("caption", 1)
        app._handle_key("\n")
        app._screen = FakeScreen(rows=24, columns=100)
        app._render()

        rendered = self.rendered(app._screen)
        self.assertIn("Generate < 4 > takes [busy]", rendered)
        self.assertNotIn("Generating 3/4", rendered)

        app._handle_key("g")
        self.assertEqual(
            app._status,
            "Generate Caption 2 is unavailable while generation is active.",
        )
        self.assertIs(app._status.kind, StatusKind.WARNING)
        self.assertEqual(app._operations._worker_item_id, first_item_id)

    def test_generation_progress_does_not_overwrite_conflict_status(self):
        app = self.make_app(query=mixed_query())
        item_id = app._batch.open_item_id
        app._operations.busy = True
        app._operations.worker_operation = "initial"
        app._operations._worker_item_id = item_id
        app._operations._active_operation_id = 1
        app._operations.operation_completed = 2
        app._operations.operation_total = 4
        app._operations._cancellation_event = Event()
        app._status = warning_status(
            "Generate selected is unavailable while generation is active."
        )

        app._operations.events.put(("candidate", candidate(3)))
        app._consume_events()

        self.assertEqual(
            app._status,
            "Generate selected is unavailable while generation is active.",
        )
        self.assertIs(app._status.kind, StatusKind.WARNING)

        app._screen = FakeScreen(rows=24, columns=100)
        app._render()
        rendered = self.rendered(app._screen)
        self.assertIn(
            "Generating · Caption 1 · Take 4/4 · [Ctrl+C] Cancel generation",
            rendered,
        )
        self.assertIn(
            "Warning: Generate selected is unavailable while generation is active.",
            rendered,
        )

    def test_batch_list_generate_selected_shows_busy_and_explains_owner(self):
        app = self.make_app(query=mixed_query())
        first_item_id = app._batch.open_item_id
        app._operations.busy = True
        app._operations.worker_operation = "initial"
        app._operations._worker_item_id = first_item_id
        app._operations.operation_completed = 2
        app._operations.operation_total = 4
        app._operations._cancellation_event = Event()

        app._handle_key("\x1b")
        app._screen = FakeScreen(rows=24, columns=100)
        app._render()

        self.assertIn("[G] Generate selected [busy]", self.rendered(app._screen))

        app._handle_key("g")
        self.assertEqual(
            app._status,
            "Generate selected is unavailable while generation is active.",
        )
        self.assertIs(app._status.kind, StatusKind.WARNING)
        self.assertEqual(app._operations._worker_item_id, first_item_id)

    def test_regenerate_all_cannot_replace_an_active_generation_worker(self):
        app = self.make_app(query=mixed_query())
        item_id = app._batch.open_item_id
        app._operations.busy = True
        app._operations.worker_operation = "initial"
        app._operations._worker_item_id = item_id
        app._operations.operation_completed = 1
        app._operations.operation_total = 4
        original_worker = app._operations.worker
        app.session.regenerate_all_takes = Mock(
            side_effect=AssertionError("must not start a second synthesis")
        )

        effects = app._operations.start_regenerate_all(
            app.session,
            take_count=4,
            navigation_revision=app._navigation.revision,
            item_id=item_id,
        )

        self.assertEqual(
            str(effects[0].status),
            "Regenerate all Takes is unavailable while Take generation is active.",
        )
        self.assertIs(app._operations.worker, original_worker)
        app.session.regenerate_all_takes.assert_not_called()

    def test_clear_candidates_confirmation_cancel_and_confirmed_clear(self):
        app = self.make_app(query=mixed_query(), candidates=(candidate(1), candidate(2)))
        app._operations.current_take = 2
        item = app._batch.batch.items[0]
        app._batch.batch.mark_accepted(item.item_id, 2)
        query_before = app.session.query.model_dump()
        settings_before = app.settings
        caption_before = app.session.caption
        candidates_before = app.session.candidates
        stop_playback = Mock()
        app._operations.stop_playback = stop_playback

        app._handle_key("c")
        self.assertEqual(
            app._editor_controller.editor.kind,
            "clear_candidates_confirmation",
        )
        app._handle_key("\x1b")
        self.assertIsNone(app._editor_controller.editor)
        self.assertEqual(app.session.candidates, candidates_before)
        self.assertEqual(app.session.discard_calls, 0)
        self.assertEqual(app._operations.current_take, 2)
        self.assertTrue(item.is_accepted)

        app._handle_key("c")
        app._handle_key("c")

        self.assertIsNone(app._editor_controller.editor)
        self.assertEqual(app.session.discard_calls, 1)
        self.assertEqual(app.session.candidates, ())
        self.assertIsNone(app._operations.current_take)
        self.assertFalse(item.is_accepted)
        self.assertEqual(app.session.caption, caption_before)
        self.assertEqual(app.session.query.model_dump(), query_before)
        self.assertEqual(app.settings, settings_before)
        self.assertEqual(stop_playback.call_count, 1)
        self.assertEqual(app._status, "Candidates cleared.")

    def test_clear_candidates_is_blocked_for_operation_owned_caption(self):
        app = self.make_app(query=mixed_query(), candidates=(candidate(1),))
        item_id = app._batch.open_item_id
        app._operations.busy = True
        app._operations.worker_operation = "initial"
        app._operations._owned_item_ids = frozenset({item_id})

        app._handle_key("c")

        self.assertIsNone(app._editor_controller.editor)
        self.assertEqual(app.session.candidates, (candidate(1),))
        self.assertEqual(app.session.discard_calls, 0)
        self.assertIn("currently generating", app._status)
        self.assertIn("clearing candidates", app._status)


if __name__ == "__main__":
    unittest.main()
