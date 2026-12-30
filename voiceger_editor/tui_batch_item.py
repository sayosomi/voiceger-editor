"""Batch Item interaction policy and routing for the TUI."""

from __future__ import annotations

import curses
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Sequence

from .settings import Settings
from .tui_adjustments import step_bounded
from .tui_candidate_review import CandidateReview, CandidateReviewSnapshot
from .tui_editor_common import ApplyItemVoiceIntent
from .tui_batch import BatchActionBindings, TuiBatchController
from .tui_editors import PronunciationRow, adjustment_feedback_intents
from .tui_navigation import (
    AcceptCandidate,
    FocusKey,
    AddSectionEditor,
    BuildPronunciation,
    ClearAdjustmentFeedback,
    DeleteCaption,
    EditPronunciationItem,
    NavigationAction,
    NavigationContext,
    OpenCaptionEditor,
    OpenClearCandidatesConfirmation,
    OpenDictionary,
    OpenHelp,
    OpenSettingsEditor,
    PlayCandidate,
    PreviewUtterance,
    Quit,
    RegenerateAll,
    RegenerateCandidate,
    StartGeneration,
    UpdateNavigationStatus,
)
from .tui_numbered_list import NumberedListJump
from .tui_operation_status import combined_status
from .tui_text_editing import apply_text_edit_key
from .tui_shortcuts import resolve_main_shortcut
from .tui_status import (
    EMPTY_STATUS,
    Status,
    error_status,
    info_status,
    warning_status,
)


_ENTER_KEYS = {"\n", "\r", curses.KEY_ENTER}
_ESCAPE = "\x1b"


@dataclass(frozen=True)
class BatchItemBindings:
    """Composition hooks and live app state used by Batch Item interaction."""

    actions: BatchActionBindings
    get_session: Callable[[], Any | None]
    get_settings: Callable[[], Settings]
    get_status: Callable[[], Status]


@dataclass
class ItemSpeedEdit:
    value: str
    cursor: int


class TuiBatchItemController:
    """Own Batch Item key interpretation and action-routing policy."""

    def __init__(
        self, batch: TuiBatchController, *,
        available_styles: Callable[[], Sequence[Any]] | None = None,
    ) -> None:
        self.batch = batch
        self._available_styles = available_styles or (lambda: ())
        self.speed_edit: ItemSpeedEdit | None = None
        self._pending_prepare_focus: tuple[FocusKey, FocusKey] | None = None
        self._number_jump = NumberedListJump()
        self._candidate_review = CandidateReview()

    @property
    def number_jump_active(self) -> bool:
        return self._number_jump.active

    @property
    def number_jump_value(self) -> str:
        return self._number_jump.value

    def initialize_open_item_focus(self, bindings: BatchItemBindings) -> None:
        """Choose the most useful initial focus for the currently open item."""

        self._pending_prepare_focus = None
        self.speed_edit = None
        self._number_jump.reset()
        self._candidate_review.waiting = None
        self._candidate_review.browsing_hidden = False
        session = bindings.get_session()
        actions = bindings.actions
        if session is None:
            actions.navigation.focus_key = ("caption", None)
            return

        item_id = self.batch.open_item_id
        item = (
            self.batch.batch.get_item(item_id)
            if item_id is not None
            else None
        )
        review = self.candidate_review_snapshot(bindings)
        candidate_numbers = review.visible_numbers
        preferred_take = (
            item.accepted_take_number
            if item is not None
            and item.accepted_take_number in candidate_numbers
            else candidate_numbers[0]
            if candidate_numbers
            else None
        )

        context = self.navigation_context(bindings)
        if preferred_take is not None:
            self.dispatch_navigation_actions(
                actions.navigation.focus_candidate(context, preferred_take),
                bindings,
            )
            return

        if review.hidden:
            actions.navigation.set_focus_key(context, ("candidate_end", None))
            return

        if getattr(session, "is_prepared", True) and context.pronunciation_count:
            self.dispatch_navigation_actions(
                actions.navigation.set_focus_key(
                    context,
                    ("pronunciation", 0),
                ),
                bindings,
            )
            return

        actions.navigation.focus_key = ("caption", None)
        if not getattr(session, "is_prepared", True):
            self._pending_prepare_focus = (
                ("caption", None),
                ("pronunciation", 0),
            )

    def restore_open_item_focus(
        self,
        previous_focus: FocusKey,
        bindings: BatchItemBindings,
    ) -> None:
        """Preserve the current work focus when switching Batch Items."""

        self._pending_prepare_focus = None
        self.speed_edit = None
        self._candidate_review.waiting = None
        self._candidate_review.browsing_hidden = False
        self._number_jump.reset()
        session = bindings.get_session()
        actions = bindings.actions
        if session is None:
            actions.navigation.focus_key = ("caption", None)
            return

        context = self.navigation_context(bindings)
        name, number = previous_focus

        if name == "pronunciation":
            if not getattr(session, "is_prepared", True):
                actions.navigation.focus_key = ("caption", None)
                self._pending_prepare_focus = (
                    ("caption", None),
                    previous_focus,
                )
                return
            target = (
                ("pronunciation", number)
                if number is not None and 0 <= number < context.pronunciation_count
                else ("pronunciation", 0)
                if context.pronunciation_count
                else ("caption", None)
            )
            self.dispatch_navigation_actions(
                actions.navigation.set_focus_key(context, target),
                bindings,
            )
            return

        if name == "candidate":
            if number is not None and number in context.candidate_numbers:
                self.dispatch_navigation_actions(
                    actions.navigation.focus_candidate(context, number),
                    bindings,
                )
                return
            self.initialize_open_item_focus(bindings)
            return

        if previous_focus in actions.navigation.navigation_items(context):
            self.dispatch_navigation_actions(
                actions.navigation.set_focus_key(context, previous_focus),
                bindings,
            )
            if not getattr(session, "is_prepared", True):
                self._pending_prepare_focus = (
                    previous_focus,
                    previous_focus,
                )
            return

        self.initialize_open_item_focus(bindings)

    def handle_key(self, key: Any, bindings: BatchItemBindings) -> None:
        if key == "0" or (resolve_main_shortcut(key) is not None and key != "g"):
            bindings.actions.navigation.mark_context_change()
        if self._candidate_review.waiting is not None:
            if key in (curses.KEY_DOWN, curses.KEY_RIGHT):
                return
            self._candidate_review.waiting = None
        if self.speed_edit is not None:
            self._handle_speed_edit(key, bindings)
            return
        actions = bindings.actions
        session = bindings.get_session()
        review = self.candidate_review_snapshot(bindings)
        number_jump = self._number_jump.handle_key(
            key, item_count=review.maximum_number,
        )
        if number_jump.handled:
            if number_jump.warning is not None:
                actions.set_status(warning_status(number_jump.warning))
            elif number_jump.target_number is not None:
                context = self.navigation_context(bindings)
                if review.browsing_hidden and number_jump.target_number in review.visible_numbers:
                    actions.set_status(warning_status(
                        f"Take {number_jump.target_number} is not hidden."
                    ))
                    return
                if number_jump.target_number in review.hidden_numbers and not review.browsing_hidden:
                    actions.set_status(warning_status(
                        f"Take {number_jump.target_number} is hidden. Press T to restore it."
                    ))
                    return
                self.dispatch_navigation_actions(
                    actions.navigation.focus_candidate(
                        context,
                        number_jump.target_number,
                    ),
                    bindings,
                )
            return

        if review.browsing_hidden:
            self._handle_hidden_review_key(key, bindings)
            return
        if self._handle_item_navigation_key(key, bindings):
            return
        if key in ("Q", "\x03"):
            actions.activate_quit()
            return

        context = self.navigation_context(bindings)
        if self._handle_candidate_review_key(key, bindings, review):
            return
        main_shortcut = resolve_main_shortcut(key)
        if main_shortcut is not None:
            if main_shortcut.navigation_key in {"item_style", "item_speed"}:
                self.dispatch_navigation_actions(
                    actions.navigation.set_focus_key(
                        context, (main_shortcut.navigation_key, None), moved=True
                    ),
                    bindings,
                )
            else:
                self.dispatch_navigation_actions(
                    actions.navigation.activate_item(
                        context, (main_shortcut.navigation_key, None)
                    ),
                    bindings,
                )
            return
        if key == "\t":
            self.dispatch_navigation_actions(
                actions.navigation.move_section(context, 1),
                bindings,
            )
            return
        backtab = getattr(curses, "KEY_BTAB", None)
        if backtab is not None and key == backtab:
            self.dispatch_navigation_actions(
                actions.navigation.move_section(context, -1),
                bindings,
            )
            return
        if key in (curses.KEY_LEFT, curses.KEY_RIGHT):
            direction = -1 if key == curses.KEY_LEFT else 1
            if actions.navigation.focus_key[0] in {"item_style", "item_speed"}:
                self.adjust_item_voice(direction, bindings)
            elif actions.navigation.focus_key[0] == "generate":
                self.adjust_take_count(direction, bindings)
            elif (
                actions.navigation.focus_key[0] == "pronunciation"
                and actions.navigation.focus_key[1] is not None
                and bindings.get_session() is not None
            ):
                conflict = self._item_mutation_conflict(
                    bindings,
                    action="editing pronunciation",
                )
                if conflict is not None:
                    actions.set_status(conflict)
                    return
                rows = self.pronunciation_rows(bindings)
                index = actions.navigation.focus_key[1]
                if 0 <= index < len(rows):
                    session = bindings.get_session()
                    actions.dispatch_editor_intents(
                        actions.editor_controller.adjust_pronunciation(
                            session.query,
                            rows[index],
                            direction,
                        )
                    )
            return
        if key == "r":
            self.dispatch_navigation_actions(
                actions.navigation.activate_regenerate_focused(context),
                bindings,
            )
            return
        if key == curses.KEY_UP:
            self.dispatch_navigation_actions(
                actions.navigation.move(context, -1),
                bindings,
            )
        elif key == curses.KEY_DOWN:
            self.dispatch_navigation_actions(
                actions.navigation.move(context, 1),
                bindings,
            )
        elif key == " ":
            if actions.navigation.focus_key[0] == "candidate":
                self.play_review_candidate(actions.navigation.focus_key[1], bindings)
        elif key in _ENTER_KEYS:
            if actions.navigation.focus_key == ("item_speed", None):
                conflict = self._voice_edit_conflict(bindings)
                if conflict is not None:
                    actions.set_status(conflict)
                elif session is not None:
                    value = f"{session.settings.speed:.2f}"
                    self.speed_edit = ItemSpeedEdit(value, len(value))
                    actions.set_status(EMPTY_STATUS)
            elif actions.navigation.focus_key == ("item_style", None):
                self.adjust_item_voice(1, bindings)
            else:
                self.dispatch_navigation_actions(
                    actions.navigation.activate_focused_item(context),
                    bindings,
                )

    def navigation_context(self, bindings: BatchItemBindings) -> NavigationContext:
        session = bindings.get_session()
        review = self.candidate_review_snapshot(bindings)
        context = NavigationContext.from_session(
            session,
            pronunciation_count=(
                len(self.pronunciation_rows(bindings))
                if session is not None
                else 0
            ),
            has_item_navigator=self.batch.in_item,
        )
        return replace(
            context,
            candidate_numbers=review.hidden_numbers if review.browsing_hidden else review.visible_numbers,
            candidate_end=bool(review.hidden or review.visible or review.pending_numbers),
            browsing_hidden=review.browsing_hidden,
        )

    def candidate_review_snapshot(self, bindings: BatchItemBindings) -> CandidateReviewSnapshot:
        ledger = bindings.actions.operations.generation_review
        return self._candidate_review.snapshot(
            bindings.get_session(), self.batch.open_item_accepted_take_numbers,
            pending=ledger.pending(self.batch.open_item_id),
            blocked=ledger.blocked(self.batch.open_item_id),
        )

    def _stop_candidate_playback(self, bindings: BatchItemBindings) -> None:
        bindings.actions.operations.stop_playback()
        bindings.actions.operations.clear_current_take()

    def _focus_review_candidate(
        self, number: int, bindings: BatchItemBindings,
    ) -> None:
        self.dispatch_navigation_actions(
            bindings.actions.navigation.focus_candidate(
                self.navigation_context(bindings), number,
            ),
            bindings,
        )

    def _focus_review_end(self, bindings: BatchItemBindings) -> None:
        self.dispatch_navigation_actions(
            bindings.actions.navigation.set_focus_key(
                self.navigation_context(bindings), ("candidate_end", None), moved=True,
            ),
            bindings,
        )

    def play_review_candidate(self, number: int, bindings: BatchItemBindings) -> None:
        """Bind playback to the completed recording, never an old pending slot."""
        review = self.candidate_review_snapshot(bindings)
        if bindings.actions.navigation.focus_key != ("candidate", number):
            return
        candidate = next((t for t in review.visible + review.hidden if t.number == number), None)
        if candidate is None:
            return
        session = bindings.get_session()
        self._candidate_review.remember_audition(session, candidate)
        bindings.actions.dispatch_operation_effects(bindings.actions.operations.play_take(session, number))

    def _matches_audition(self, number: int, bindings: BatchItemBindings) -> bool:
        session = bindings.get_session()
        live = next((t for t in self.candidate_review_snapshot(bindings).visible if t.number == number), None)
        if live is None or not self._candidate_review.matches_audition(session, live):
            bindings.actions.set_status(warning_status(f"Take {number} changed or is still generating; listen again first."))
            return False
        return True

    def _advance_review(self, number: int, bindings: BatchItemBindings) -> None:
        review = self.candidate_review_snapshot(bindings)
        self._stop_candidate_playback(bindings)
        following = next((n for n in sorted((*review.visible_numbers, *review.pending_numbers)) if n > number), None)
        if following in review.visible_numbers:
            self._focus_review_candidate(following, bindings)
        else:
            if following is not None:
                self._candidate_review.waiting = (bindings.get_session(), following)
            self._focus_review_end(bindings)

    def cancel_wait(self) -> None:
        self._candidate_review.waiting = None

    def reconcile_review(self, bindings: BatchItemBindings) -> None:
        """Apply completed readiness after operation effects, only at the wait row."""
        if self._number_jump.active or self.speed_edit is not None:
            return
        waiting = self._candidate_review.waiting
        if waiting is None:
            review = self.candidate_review_snapshot(bindings)
            name, number = bindings.actions.navigation.focus_key
            if self._candidate_review.browsing_hidden and not review.hidden:
                self._candidate_review.browsing_hidden = False
                self._focus_review_end(bindings)
            elif name == "candidate" and number not in (review.hidden_numbers if review.browsing_hidden else review.visible_numbers):
                self._focus_review_end(bindings)
            return
        session, number = waiting
        if session is not bindings.get_session() or bindings.actions.navigation.focus_key != ("candidate_end", None):
            self._candidate_review.waiting = None
            return
        review = self.candidate_review_snapshot(bindings)
        if number in review.pending_numbers:
            return
        self._candidate_review.waiting = None
        if number in review.visible_numbers and bindings.actions.operations.generation_review.was_ready(self.batch.open_item_id, number):
            status = bindings.get_status()
            self._focus_review_candidate(number, bindings)
            if status and not str(status).startswith("Playing take"):
                bindings.actions.set_status(status)
        elif not (review.visible or review.hidden or review.pending_numbers):
            self._focus_review_end(bindings)

    def _handle_candidate_review_key(
        self, key: Any, bindings: BatchItemBindings, review: CandidateReviewSnapshot,
    ) -> bool:
        actions = bindings.actions
        session = bindings.get_session()
        name, number = actions.navigation.focus_key
        accepted = self.batch.open_item_accepted_take_numbers
        if session is None or not (review.visible or review.hidden or review.pending_numbers):
            return False
        if key == curses.KEY_RIGHT and name == "candidate" and number is not None:
            if number in accepted:
                actions.set_status(info_status(f"Take {number} is accepted and cannot be hidden."))
                return True
            if actions.operations.worker_operation == "prepare" and actions.operations.owns_item(self.batch.open_item_id):
                actions.set_status(warning_status("Takes are unavailable during pronunciation preparation."))
                return True
            if actions.operations.saving_take == (self.batch.open_item_id, number):
                actions.set_status(warning_status(f"Take {number} is being saved and cannot be hidden."))
                return True
            if not self._matches_audition(number, bindings):
                return True
            if self._candidate_review.hide(session, number, accepted):
                self._advance_review(number, bindings)
                actions.set_status(info_status(f"Take {number} hidden. [←] Undo"))
            return True
        if key == curses.KEY_DOWN and name == "candidate" and number in review.visible_numbers:
            self._advance_review(number, bindings)
            return True
        if key == curses.KEY_HOME and name in {"candidate", "candidate_end"}:
            if review.visible:
                self._focus_review_candidate(review.visible_numbers[0], bindings)
            return True
        if key in ("u", "U") or (
            key == curses.KEY_LEFT and name in {"candidate", "candidate_end"}
        ):
            restored = self._candidate_review.restore(session, accepted, blocked=actions.operations.generation_review.blocked(self.batch.open_item_id))
            if restored is not None:
                self._focus_review_candidate(restored, bindings)
            return True
        if key in ("t", "T"):
            if review.hidden:
                if actions.operations.worker_operation == "prepare" and actions.operations.owns_item(self.batch.open_item_id):
                    actions.set_status(warning_status("Takes are unavailable during pronunciation preparation."))
                    return True
                self._candidate_review.return_focus = actions.navigation.focus_key
                self._candidate_review.browsing_hidden = True
                self._focus_review_candidate(review.hidden_numbers[0], bindings)
            return True
        return False

    def _handle_hidden_review_key(self, key: Any, bindings: BatchItemBindings) -> None:
        actions = bindings.actions
        context = self.navigation_context(bindings)
        name, number = actions.navigation.focus_key
        if key == _ESCAPE:
            self._stop_candidate_playback(bindings)
            self._candidate_review.browsing_hidden = False
            self.dispatch_navigation_actions(
                actions.navigation.set_focus_key(
                    self.navigation_context(bindings),
                    self._candidate_review.return_focus,
                    moved=True,
                ),
                bindings,
            )
        elif key in (curses.KEY_UP, curses.KEY_DOWN):
            self.dispatch_navigation_actions(
                actions.navigation.move(context, -1 if key == curses.KEY_UP else 1), bindings,
            )
        elif key == " " and name == "candidate" and number in context.candidate_numbers:
            self._focus_review_candidate(number, bindings)
        elif key in _ENTER_KEYS and name == "candidate" and number in context.candidate_numbers:
            restored = self._candidate_review.restore(
                bindings.get_session(), self.batch.open_item_accepted_take_numbers, number,
                blocked=actions.operations.generation_review.blocked(self.batch.open_item_id),
            )
            if restored is not None:
                self._candidate_review.browsing_hidden = False
                self._focus_review_candidate(restored, bindings)

    def dispatch_navigation_actions(
        self,
        navigation_actions: Sequence[NavigationAction],
        bindings: BatchItemBindings,
    ) -> None:
        actions = bindings.actions
        for action in navigation_actions:
            session = bindings.get_session()
            settings = bindings.get_settings()
            if isinstance(action, ClearAdjustmentFeedback):
                actions.dispatch_editor_intents(
                    adjustment_feedback_intents(changed=False)
                )
            elif isinstance(action, UpdateNavigationStatus):
                actions.set_status(action.status)
            elif isinstance(action, OpenSettingsEditor):
                actions.open_settings_editor(
                    action.selected_field,
                    edit=action.edit,
                )
            elif isinstance(action, OpenCaptionEditor):
                conflict = self._item_mutation_conflict(
                    bindings,
                    action="editing Caption",
                )
                if conflict is not None:
                    actions.set_status(conflict)
                    continue
                actions.open_caption_editor()
            elif isinstance(action, DeleteCaption):
                conflict = self._item_mutation_conflict(
                    bindings,
                    action="deleting Caption",
                )
                if conflict is not None:
                    actions.set_status(conflict)
                    continue
                actions.operations.stop_playback()
                self.batch.request_delete_open_item()
            elif isinstance(action, OpenClearCandidatesConfirmation):
                conflict = self._item_mutation_conflict(
                    bindings,
                    action="clearing candidates",
                )
                if conflict is not None:
                    actions.set_status(conflict)
                elif session is not None and session.candidates:
                    actions.dispatch_editor_intents(
                        actions.editor_controller.open_clear_candidates_confirmation(
                            origin=actions.navigation.focus_key
                        )
                    )
            elif isinstance(action, EditPronunciationItem):
                self.edit_selected_pronunciation(action.index, bindings)
            elif isinstance(action, PreviewUtterance):
                query = session.query if session is not None and session.is_prepared else None
                if query is None or not (query.accent_phrases or query.voicegerSegments):
                    actions.set_status(info_status(
                        "Press B to build pronunciation before Preview."
                    ))
                    continue
                actions.dispatch_operation_effects(
                    actions.operations.start_preview(
                        session, query, item_id=self.batch.open_item_id,
                    )
                )
            elif isinstance(action, AddSectionEditor):
                conflict = self._item_mutation_conflict(
                    bindings,
                    action="adding a section",
                )
                if conflict is not None:
                    actions.set_status(conflict)
                    continue
                if session is None or not getattr(session, "is_prepared", True):
                    actions.set_status(
                        info_status(
                            "Prepare pronunciation before adding a section."
                        )
                    )
                    continue
                actions.dispatch_editor_intents(
                    actions.editor_controller.open_add_section(
                        session.query,
                        pure_japanese_utterance_text=(
                            session.pure_japanese_utterance_text
                        ),
                        origin=actions.navigation.focus_key,
                        busy=False,
                    )
                )
            elif isinstance(action, StartGeneration):
                conflict = actions.operations.generation_conflict_status(
                    self.batch.batch,
                    requested_item_id=self.batch.open_item_id,
                )
                if conflict is not None:
                    actions.set_status(conflict)
                    continue
                if session is not None and not getattr(session, "is_prepared", True):
                    actions.set_status(
                        info_status(
                            "Prepare pronunciation before generating Takes."
                        )
                    )
                    continue
                effects = actions.operations.start_generation(
                    session,
                    take_count=settings.take_count,
                    navigation_revision=actions.navigation.revision,
                    item_id=self.batch.open_item_id,
                )
                if (
                    actions.operations.busy
                    and actions.operations.worker_operation == "initial"
                ):
                    self.batch.clear_open_item_acceptance()
                actions.dispatch_operation_effects(effects)
            elif isinstance(action, RegenerateAll):
                conflict = actions.operations.generation_conflict_status(
                    self.batch.batch,
                    requested_item_id=self.batch.open_item_id,
                )
                if conflict is not None:
                    actions.set_status(conflict)
                    continue
                item = self.batch.batch.get_item(self.batch.open_item_id)
                protection = (
                    {"protected_numbers": item.accepted_take_numbers}
                    if item.is_accepted else {}
                )
                actions.dispatch_operation_effects(
                    actions.operations.start_regenerate_all(
                        session,
                        take_count=settings.take_count,
                        navigation_revision=actions.navigation.revision,
                        item_id=self.batch.open_item_id,
                        **protection,
                    )
                )
            elif isinstance(action, BuildPronunciation):
                self.request_build_pronunciation(bindings)
            elif isinstance(action, AcceptCandidate):
                self.accept_open_item(
                    action.number,
                    pronunciation_index=actions.navigation.pronunciation_index,
                    bindings=bindings,
                )
            elif isinstance(action, RegenerateCandidate):
                item_id = self.batch.open_item_id
                item = self.batch.batch.get_item(item_id)
                if item.is_take_accepted(action.number):
                    actions.set_status(info_status(
                        f"Take {action.number} is accepted and cannot be regenerated."
                    ))
                    continue
                conflict = actions.operations.generation_conflict_status(
                    self.batch.batch,
                    requested_item_id=self.batch.open_item_id,
                )
                if conflict is not None:
                    actions.set_status(conflict)
                    continue
                actions.dispatch_operation_effects(
                    actions.operations.start_regeneration(
                        session,
                        action.number,
                        take_count=settings.take_count,
                        navigation_revision=actions.navigation.revision,
                        item_id=self.batch.open_item_id,
                    )
                )
                if action.number in actions.operations.generation_review.pending(item_id):
                    self._candidate_review.waiting = (session, action.number)
                    self._focus_review_end(bindings)
            elif isinstance(action, PlayCandidate):
                actions.operations.current_take = action.number
                self.play_review_candidate(action.number, bindings)
            elif isinstance(action, OpenDictionary):
                actions.dispatch_editor_intents(
                    actions.dictionary_controller.open_menu()
                )
            elif isinstance(action, OpenHelp):
                actions.open_help()
            elif isinstance(action, Quit):
                actions.activate_quit()

    def request_build_pronunciation(self, bindings: BatchItemBindings) -> None:
        session = bindings.get_session()
        if session is None:
            return
        actions = bindings.actions
        conflict = actions.operations.item_mutation_conflict_status(
            self.batch.batch,
            self.batch.open_item_id,
            action="rebuilding pronunciation",
            allow_finished_generation=True,
        )
        if conflict is not None:
            actions.set_status(conflict)
            return
        if session.utterance_manually_edited:
            actions.dispatch_editor_intents(
                actions.editor_controller.open_build_confirmation(
                    origin=actions.navigation.focus_key
                )
            )
            return
        self.start_pronunciation_preparation(bindings, rebuild=True)

    def build_pronunciation_from_caption(
        self,
        bindings: BatchItemBindings,
    ) -> str | None:
        """Compatibility route for confirmed explicit pronunciation rebuilds."""

        return self.start_pronunciation_preparation(bindings, rebuild=True)

    def start_pronunciation_preparation(
        self,
        bindings: BatchItemBindings,
        *,
        rebuild: bool,
    ) -> str | None:
        session = bindings.get_session()
        if session is None:
            return "there is no active session"
        actions = bindings.actions
        actions.dispatch_operation_effects(
            actions.operations.start_session_preparation(
                session,
                rebuild=rebuild,
                item_id=self.batch.open_item_id,
            )
        )
        return None

    def complete_preparation(
        self,
        session: Any,
        *,
        rebuild: bool,
        error: BaseException | None,
        bindings: BatchItemBindings,
        item_id: str | None = None,
        generation_status: Status | None = None,
    ) -> None:
        """Retire old candidate state on its owner and update only the open editor."""

        actions = bindings.actions

        def report(status: Status) -> None:
            actions.set_status(
                combined_status(status, generation_status) if generation_status else status
            )

        item = self.batch.batch.get_item(item_id) if item_id is not None else None
        if error is None and item is not None:
            item.clear_generation_outcome()
            if rebuild:
                item.clear_acceptance()
        if session is not bindings.get_session():
            owner = (
                f"Caption {self.batch.batch.items.index(item) + 1}"
                if item is not None else "Caption"
            )
            if error is not None:
                report(error_status(f"{owner} pronunciation preparation failed: {error}"))
            elif generation_status:
                verb = "rebuilt" if rebuild else "prepared"
                report(info_status(f"{owner} pronunciation {verb}."))
            return
        if error is not None:
            self._pending_prepare_focus = None
            label = "rebuilt" if rebuild else "prepared"
            report(
                error_status(f"Pronunciation was not {label}: {error}")
            )
            return

        actions.editor_controller.clear_groupings()
        rows = self.pronunciation_rows(bindings)
        sections = self.segments(session)
        coverage = {
            row.source_segment_index
            for row in rows
            if (
                getattr(row, "language", None) == "ja"
                and getattr(row, "phrase_index", None) is not None
                or getattr(row, "language", None) == "en"
                and getattr(row, "group_index", None) is not None
            )
        }
        grouping_error = actions.editor_controller.grouping_error
        if grouping_error or coverage != set(range(len(sections))) or (
            "".join(text for _, text, _ in sections) != session.caption
        ):
            self._pending_prepare_focus = None
            report(
                grouping_error or error_status(
                    "Pronunciation was not fully prepared: some Caption "
                    "sections have no editable pronunciation."
                )
            )
            return

        actions.operations.stop_playback()
        actions.operations.clear_current_take()
        if rebuild:
            self._pending_prepare_focus = None
            self.dispatch_navigation_actions(
                actions.navigation.reset_after_rebuild(
                    self.navigation_context(bindings)
                ),
                bindings,
            )
        else:
            pending_focus = self._pending_prepare_focus
            self._pending_prepare_focus = None
            if pending_focus is None:
                self.dispatch_navigation_actions(
                    actions.navigation.reset_after_rebuild(
                        self.navigation_context(bindings)
                    ),
                    bindings,
                )
            elif actions.navigation.focus_key == pending_focus[0]:
                self.restore_open_item_focus(
                    pending_focus[1],
                    bindings,
                )
        report(
            info_status(
                "Pronunciation rebuilt from Caption."
                if rebuild
                else "Pronunciation prepared."
            )
        )

    def adjust_take_count(
        self,
        direction: int,
        bindings: BatchItemBindings,
    ) -> None:
        actions = bindings.actions
        count = bindings.get_settings().take_count
        result = step_bounded(
            count,
            direction=direction,
            step=1,
            minimum=1,
            maximum=100,
        )
        actions.dispatch_editor_intents(
            adjustment_feedback_intents(
                changed=result.changed,
                area="navigation",
                control="generate",
                direction=direction,
            )
        )
        if not result.changed:
            return
        actions.change_settings(
            take_count=result.value,
            report_success=False,
        )
        self.dispatch_navigation_actions(
            actions.navigation.set_focus_key(
                self.navigation_context(bindings),
                ("generate", None),
            ),
            bindings,
        )

    def segments(self, session: Any | None) -> list[tuple[str, str, int | None]]:
        if session is None or not getattr(session, "is_prepared", True):
            return []
        query = session.query
        if query.voicegerSegments is None:
            return [
                ("ja", session.pure_japanese_utterance_text or "", None)
            ]
        return [
            (segment.language, segment.text, index)
            for index, segment in enumerate(query.voicegerSegments)
        ]

    def pronunciation_rows(
        self,
        bindings: BatchItemBindings,
    ) -> tuple[PronunciationRow, ...]:
        session = bindings.get_session()
        if session is None or not getattr(session, "is_prepared", True):
            return ()
        actions = bindings.actions
        previous_grouping_error = actions.editor_controller.grouping_error
        rows = actions.editor_controller.pronunciation_rows(
            session.query,
            self.segments(session),
            prepared_groups=getattr(session, "prepared_english_groups", None),
        )
        grouping_error = actions.editor_controller.grouping_error
        if grouping_error:
            actions.set_status(grouping_error)
        elif (
            previous_grouping_error
            and bindings.get_status() == previous_grouping_error
        ):
            actions.set_status(EMPTY_STATUS)
        return rows

    def edit_selected_pronunciation(
        self,
        pronunciation_index: int,
        bindings: BatchItemBindings,
    ) -> None:
        session = bindings.get_session()
        actions = bindings.actions
        if session is None or not getattr(session, "is_prepared", True):
            return
        conflict = self._item_mutation_conflict(
            bindings,
            action="editing pronunciation",
        )
        if conflict is not None:
            actions.set_status(conflict)
            return
        rows = self.pronunciation_rows(bindings)
        if not 0 <= pronunciation_index < len(rows):
            return
        actions.dispatch_editor_intents(
            actions.editor_controller.open_pronunciation_item(
                session.query,
                rows,
                pronunciation_index,
                origin=("pronunciation", pronunciation_index),
                busy=False,
                has_takes=bool(getattr(session, "candidates", ())),
            )
        )

    def accept_open_item(
        self,
        number: int,
        *,
        pronunciation_index: int,
        bindings: BatchItemBindings,
    ) -> None:
        item_id = self.batch.open_item_id
        if item_id is None:
            return
        item = self.batch.batch.get_item(item_id)
        session = item.session
        actions = bindings.actions
        if item.is_take_accepted(number):
            actions.set_status(info_status(
                f"Take {number} is already accepted; no new file was saved."
            ))
            return
        if not self._matches_audition(number, bindings):
            return
        effects = actions.operations.accept_take(
            session,
            number,
            item_id=item_id,
            pronunciation_index=pronunciation_index,
        )
        actions.dispatch_operation_effects(effects)

    def move_open_item(
        self,
        direction: int,
        bindings: BatchItemBindings,
        *,
        show_feedback: bool = False,
    ) -> None:
        index = self.batch.item_index
        actions = bindings.actions
        if index is None or direction == 0:
            actions.dispatch_editor_intents(
                adjustment_feedback_intents(changed=False)
            )
            return
        target = index + (-1 if direction < 0 else 1)
        if target < 0:
            actions.dispatch_editor_intents(
                adjustment_feedback_intents(changed=False)
            )
            actions.set_status(info_status("First Caption."))
            return
        if target >= len(self.batch.batch):
            actions.dispatch_editor_intents(
                adjustment_feedback_intents(changed=False)
            )
            actions.set_status(info_status("Last Caption."))
            return

        actions.dispatch_editor_intents(
            adjustment_feedback_intents(
                changed=show_feedback,
                area="navigation",
                control="batch_item",
                direction=direction,
            )
        )
        previous_focus = actions.navigation.focus_key
        actions.navigation.mark_context_change()
        actions.operations.stop_playback()
        actions.operations.clear_current_take()
        actions.editor_controller.clear_groupings()
        session = self.batch.open_item(target)
        actions.set_session(session)
        actions.navigation.reset_pronunciation_index()
        actions.set_status(EMPTY_STATUS)
        self.restore_open_item_focus(previous_focus, bindings)
        if not getattr(session, "is_prepared", True):
            actions.dispatch_operation_effects(
                actions.operations.start_session_preparation(
                    session,
                    rebuild=False,
                    item_id=self.batch.open_item_id,
                )
            )

    def adjust_item_voice(
        self, direction: int, bindings: BatchItemBindings
    ) -> None:
        """Adjust the focused item Style or Speed without discarding Takes."""
        actions = bindings.actions
        selected = actions.navigation.focus_key[0]
        session = bindings.get_session()
        if session is None or selected not in {"item_style", "item_speed"}:
            return
        conflict = self._voice_edit_conflict(bindings)
        if conflict is not None:
            actions.set_status(conflict)
            actions.dispatch_editor_intents(adjustment_feedback_intents(changed=False))
            return
        changed = False
        if selected == "item_style":
            styles = tuple(self._available_styles())
            index = next(
                (i for i, style in enumerate(styles)
                 if style.id == session.settings.style_id),
                None,
            )
            if index is None:
                actions.set_status(error_status("Selected Style is unavailable."))
            elif len(styles) > 1:
                target = styles[(index + direction) % len(styles)].id
                changed = self._apply_local_voice(bindings, style_id=target)
        else:
            value = Decimal(str(session.settings.speed)).quantize(Decimal("0.01"))
            result = step_bounded(
                value, direction=direction,
                step=Decimal("0.01"), minimum=Decimal("0.01"),
            )
            if result.changed:
                changed = self._apply_local_voice(
                    bindings, speed=float(result.value)
                )
        actions.dispatch_editor_intents(
            adjustment_feedback_intents(
                changed=changed, area="navigation", control=selected,
                direction=direction,
            )
        )

    def _apply_local_voice(self, bindings: BatchItemBindings, **changes: Any) -> bool:
        session = bindings.get_session()
        item_id = self.batch.open_item_id
        if session is None or item_id is None:
            return False
        intent = ApplyItemVoiceIntent(
            item_id=item_id,
            style_id=changes.get("style_id", session.settings.style_id),
            speed=changes.get("speed", session.settings.speed),
        )
        error = self.apply_item_voice(intent, bindings)
        if error is not None:
            bindings.actions.set_status(error_status(f"Item voice was not changed: {error}"))
            return False
        bindings.actions.set_status(EMPTY_STATUS)
        return True

    def _handle_speed_edit(self, key: Any, bindings: BatchItemBindings) -> None:
        edit = self.speed_edit
        if edit is None:
            return
        if key == _ESCAPE:
            self.speed_edit = None
            bindings.actions.set_status(EMPTY_STATUS)
            return
        if key in _ENTER_KEYS:
            try:
                value = Decimal(edit.value)
                if not value.is_finite() or value <= 0:
                    raise InvalidOperation
                speed = float(value)
            except (InvalidOperation, ValueError, OverflowError):
                bindings.actions.set_status(
                    error_status("Speed must be a positive finite number.")
                )
                return
            session = bindings.get_session()
            if session is None:
                self.speed_edit = None
                return
            if speed != session.settings.speed and not self._apply_local_voice(
                bindings, speed=speed
            ):
                return
            self.speed_edit = None
            bindings.actions.set_status(EMPTY_STATUS)
            return
        change = apply_text_edit_key(
            edit.value, edit.cursor, key, input_width=24
        )
        if change.handled:
            edit.value = change.value
            edit.cursor = change.cursor

    def _voice_edit_conflict(self, bindings: BatchItemBindings) -> Status | None:
        conflict = self._item_mutation_conflict(
            bindings, action="changing voice settings"
        )
        if conflict is not None:
            return conflict
        operations = bindings.actions.operations
        if operations.busy and operations.worker_operation == "preview":
            return warning_status(
                "Item voice settings cannot change while pronunciation Preview is active."
            )
        return None

    def apply_item_voice(
        self,
        intent: ApplyItemVoiceIntent,
        bindings: BatchItemBindings,
    ) -> str | None:
        """Commit a scoped synthesis change without disturbing sibling Captions."""

        if intent.item_id != self.batch.open_item_id:
            return "The selected Batch Item changed."
        conflict = self._voice_edit_conflict(bindings)
        if conflict is not None:
            return str(conflict)
        session = bindings.get_session()
        if session is None:
            return "The Batch Item is unavailable."
        if (
            session.settings.style_id == intent.style_id
            and session.settings.speed == intent.speed
        ):
            return None
        try:
            updated = replace(
                session.settings, style_id=intent.style_id, speed=intent.speed
            )
            session.replace_settings(updated, preserve_takes=True)
        except (ValueError, OSError, RuntimeError) as exc:
            return str(exc)
        return None

    def _item_mutation_conflict(
        self,
        bindings: BatchItemBindings,
        *,
        action: str,
    ) -> Status | None:
        return bindings.actions.operations.item_mutation_conflict_status(
            self.batch.batch,
            self.batch.open_item_id,
            action=action,
        )

    def _handle_item_navigation_key(
        self,
        key: Any,
        bindings: BatchItemBindings,
    ) -> bool:
        actions = bindings.actions
        if key == _ESCAPE:
            if (
                actions.operations.busy
                and actions.operations.worker_operation in {"accept", "prepare"}
            ):
                return True
            self._pending_prepare_focus = None
            self.speed_edit = None
            actions.operations.stop_playback()
            actions.operations.clear_current_take()
            actions.editor_controller.clear_groupings()
            actions.navigation.mark_context_change()
            self.batch.close_item()
            actions.set_session(None)
            actions.set_status(EMPTY_STATUS)
            return True

        direction: int | None = None
        show_adjustment_feedback = False
        if key == "[":
            direction = -1
        elif key == "]":
            direction = 1
        elif actions.navigation.focus_key == ("batch_item", None):
            if key == curses.KEY_LEFT:
                direction = -1
                show_adjustment_feedback = True
            elif key == curses.KEY_RIGHT:
                direction = 1
                show_adjustment_feedback = True
        if direction is None:
            return False
        self.move_open_item(
            direction,
            bindings,
            show_feedback=show_adjustment_feedback,
        )
        return True
