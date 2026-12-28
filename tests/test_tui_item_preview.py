import curses
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from voiceger_editor.caption_batch import CaptionBatchItem
from voiceger_editor.session import UtteranceSession
from voiceger_editor.settings import Settings
from voiceger_editor.styles import VoicegerStyle
from voiceger_editor.voicevox_api_models import AudioQuery
from tests.tui_app_test_support import (
    FakeSession, TuiAppTestCase, candidate, english_query, mixed_query,
    set_navigation_focus,
)


class BatchItemPreviewTests(TuiAppTestCase):
    def test_shortcut_previews_complete_committed_queries_with_item_settings(self):
        style = VoicegerStyle(1, "Sweet", "sweet.wav")
        japanese = AudioQuery(accent_phrases=mixed_query().accent_phrases)
        for query in (japanese, english_query(["AH1"]), mixed_query()):
            with self.subTest(segments=query.voicegerSegments), TemporaryDirectory() as tmp:
                app = self.make_app(batch_item=False)
                output = Path(tmp)
                saved = output / "saved.wav"
                saved.write_bytes(b"existing")
                settings = Settings(
                    output_dir=output, style_id=1, speed=1.25,
                    top_k=23, top_p=0.45, temperature=0.6,
                )
                with patch("voiceger_editor.session.get_style", return_value=style):
                    session = UtteranceSession(
                        adapter=app.adapter, caption="Unrelated Caption",
                        settings=settings, query=query,
                    )
                app.session = session
                app._batch.batch.add_item(CaptionBatchItem(session))
                app._batch.open_item(0)
                set_navigation_focus(app, ("generate", None))
                app._operations.play_preview = Mock(return_value=())
                before = session.query.model_dump()
                with patch(
                    "voiceger_editor.session.synthesize_audio_query",
                    side_effect=[
                        {"audio": "draft", "sampling_rate": 32000},
                        {"audio": "item", "sampling_rate": 22050},
                    ],
                ) as synthesize:
                    session.preview_synthesis(session.query)
                    app._handle_key("p")
                    app._operations.join_worker()
                    app._consume_events()
                    self.assertEqual(synthesize.call_count, 2)
                    self.assertEqual(synthesize.call_args_list[0].kwargs["top_k"], 1)
                    args = synthesize.call_args.kwargs
                    self.assertEqual(args["query"].model_dump(), before)
                    self.assertEqual(args["query"].speedScale, settings.speed)
                    self.assertEqual(args["style"], style)
                    for key in ("top_k", "top_p", "temperature"):
                        self.assertEqual(args[key], getattr(settings, key))
                app._operations.play_preview.assert_called_once_with("item", 22050)
                self.assertEqual(app._navigation.focus_key, ("generate", None))
                self.assertEqual(session.caption, "Unrelated Caption")
                self.assertEqual(session.query.model_dump(), before)
                self.assertFalse(session.has_active_batch)
                self.assertEqual(list(output.iterdir()), [saved])
                self.assertEqual(saved.read_bytes(), b"existing")

    def test_enter_preserves_edited_query_candidates_and_acceptance(self):
        app = self.make_app(query=mixed_query(), candidates=(candidate(1),))
        session = app.session
        session.utterance_manually_edited = True
        before = deepcopy((session.query, session.candidates))
        item = app._batch.batch.items[0]
        item.mark_accepted(1)
        item.set_generation_outcome("completed")
        app._operations.current_take = 1
        app._operations.play_preview = Mock(return_value=())
        session.preview_synthesis = Mock(return_value={"audio": "new", "sampling_rate": 32000})
        set_navigation_focus(app, ("add_section", None))
        app._handle_key(curses.KEY_UP)
        self.assertEqual(app._navigation.focus_key, ("preview", None))
        app._handle_key("\n")
        app._operations.join_worker()
        app._consume_events()
        app._operations.play_preview.assert_called_once_with("new", 32000)
        session.preview_synthesis.assert_called_once_with(before[0], use_session_sampling=True)
        self.assertEqual((session.query, session.candidates), before)
        self.assertTrue(session.utterance_manually_edited)
        self.assertTrue(item.is_take_accepted(1))
        self.assertEqual(item.generation_outcome, "completed")
        self.assertEqual(app._operations.current_take, 1)
        self.assertEqual(session.accept_calls, [])
        self.assertEqual(session.build_calls, 0)

    def test_unprepared_or_busy_does_not_start_preview(self):
        app = self.make_app()
        app.session.preview_synthesis = Mock()
        app.session.is_prepared = False
        app._handle_key("p")
        self.assertIn("Press B", app._status)
        self.assertFalse(app._operations.busy)
        app.session.is_prepared = True
        app.session.query = AudioQuery(accent_phrases=[])
        app._handle_key("p")
        self.assertIn("Press B", app._status)
        self.assertFalse(app._operations.busy)
        app.session.query = mixed_query()
        app._operations.busy = True
        app._operations.worker_operation = "initial"
        app._handle_key("p")
        self.assertIn("Take generation is active", app._status)
        self.assertEqual(app._operations.worker_operation, "initial")
        app.session.preview_synthesis.assert_not_called()
        self.assertEqual(app.session.build_calls, 0)

    def test_failure_is_reported_only_on_the_originating_item(self):
        for key in (None, "]", "\x1b"):
            for failed in (True, False):
                with self.subTest(key=key, failed=failed):
                    app = self.make_app()
                    app._batch.batch.add_item(CaptionBatchItem(FakeSession()))
                    app.session.preview_synthesis = Mock(
                        return_value={"audio": "first", "sampling_rate": 32000},
                        side_effect=RuntimeError("unavailable model") if failed else None,
                    )
                    ops = app._operations
                    ops.play_preview = Mock(return_value=())
                    app._handle_key("p")
                    ops.join_worker()
                    if key:
                        app._handle_key(key)
                    status = app._status
                    active = app.session
                    app._consume_events()
                    self.assertIs(app.session, active)
                    self.assertFalse(ops.busy)
                    self.assertFalse(ops.owned_item_ids)
                    if key:
                        self.assertEqual(app._status, status)
                        ops.play_preview.assert_not_called()
                    elif failed:
                        self.assertIn("Preview failed: unavailable model", app._status)
                        ops.play_preview.assert_not_called()
                    else:
                        ops.play_preview.assert_called_once_with("first", 32000)

    def test_editing_help_number_entry_and_confirmation_own_their_keys(self):
        for keys in ("e", "v\n", "?", "0", "b", "\x1bf"):
            with self.subTest(keys=keys):
                app = self.make_app(candidates=tuple(candidate(n) for n in range(1, 11)))
                app.session.utterance_manually_edited = True
                for key in keys:
                    app._handle_key(key)
                app._operations.start_preview = Mock(return_value=())
                app._batch_item_controller.request_build_pronunciation = Mock()
                app._handle_key("p")
                app._handle_key("b")
                app._operations.start_preview.assert_not_called()
                app._batch_item_controller.request_build_pronunciation.assert_not_called()
