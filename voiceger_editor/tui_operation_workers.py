"""Background operation work builders; no shared lifecycle state is owned here."""

from __future__ import annotations

from contextlib import ExitStack, redirect_stderr, redirect_stdout
import os
from threading import Event, Lock
from typing import TYPE_CHECKING, Any, Callable, Iterable

from .caption_batch import CaptionBatchItem
from .session import UtteranceSession
from .tui_operation_contracts import (
    BatchCandidateReadyEvent,
    BatchGenerationCancelledEvent,
    BatchGenerationFailedEvent,
    BatchGenerationProgressEvent,
    DictionaryOperationCompletedEvent,
    GenerationCandidateEvent,
    GenerationFailedEvent,
    OperationDoneEvent,
    PreviewFailedEvent,
    PreviewReadyEvent,
    SessionPreparationCompletedEvent,
)
from .voicevox_api_models import AudioQuery

if TYPE_CHECKING:
    from .tui_dictionary_operations import DictionaryOperationIntent


class _QuietWorkerOutput:
    """Share process-wide stream redirection across overlapping TUI workers."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._users = 0
        self._stack = ExitStack()

    def __enter__(self) -> None:
        with self._lock:
            if not self._users:
                sink = self._stack.enter_context(open(os.devnull, "w", encoding="utf-8"))
                self._stack.enter_context(redirect_stdout(sink))
                self._stack.enter_context(redirect_stderr(sink))
            self._users += 1

    def __exit__(self, *exc_info: Any) -> None:
        with self._lock:
            self._users -= 1
            if not self._users:
                self._stack.close()


quiet_worker_output = _QuietWorkerOutput()


def make_batch_generation_work(
    plan: tuple[tuple[CaptionBatchItem, int, tuple[int, ...], frozenset[int]], ...],
    *,
    overall_total: int,
    cancellation_event: Event,
    emit_event: Callable[[Any], None],
) -> Callable[[], None]:
    """Build background work from call-time inputs; emit events without owning lifecycle state."""

    def work() -> None:
        overall_completed = 0
        try:
            with quiet_worker_output:
                for caption_number, (item, take_total, numbers, protected) in enumerate(
                    plan, start=1
                ):
                    if cancellation_event.is_set():
                        break
                    with ExitStack() as cleanup:
                        try:
                            if not item.session.is_prepared:
                                item.session.prepare_from_caption(retain_english_groups=True)
                            replacing_existing = item.session.has_active_batch
                            if replacing_existing:
                                if protected:
                                    values = item.session.regenerate_all_takes(
                                        take_count=take_total,
                                        protected_numbers=protected,
                                    )
                                else:
                                    values = item.session.regenerate_all_takes(
                                        take_count=take_total
                                    )
                            else:
                                values = item.session.generate_takes(
                                    take_count=take_total
                                )
                            iterator = iter(values)
                            close = getattr(iterator, "close", None)
                            if callable(close):
                                cleanup.callback(close)
                        except BaseException as exc:
                            emit_event(
                                BatchGenerationFailedEvent(
                                    item_id=item.item_id,
                                    caption_number=caption_number,
                                    caption_total=len(plan),
                                    take_number=1,
                                    take_total=take_total,
                                    error=exc,
                                )
                            )
                            return

                        for take_number in numbers:
                            if cancellation_event.is_set():
                                emit_event(
                                    BatchGenerationCancelledEvent(
                                        item_id=item.item_id
                                    )
                                )
                                return
                            emit_event(
                                BatchGenerationProgressEvent(
                                    item_id=item.item_id,
                                    caption_number=caption_number,
                                    caption_total=len(plan),
                                    take_number=take_number,
                                    take_total=take_total,
                                    overall_completed=overall_completed,
                                    overall_total=overall_total,
                                )
                            )
                            try:
                                next(iterator)
                            except StopIteration:
                                emit_event(
                                    BatchGenerationFailedEvent(
                                        item_id=item.item_id,
                                        caption_number=caption_number,
                                        caption_total=len(plan),
                                        take_number=take_number,
                                        take_total=take_total,
                                        error=RuntimeError(
                                            "take generation ended before the requested count"
                                        ),
                                    )
                                )
                                return
                            except BaseException as exc:
                                emit_event(
                                    BatchGenerationFailedEvent(
                                        item_id=item.item_id,
                                        caption_number=caption_number,
                                        caption_total=len(plan),
                                        take_number=take_number,
                                        take_total=take_total,
                                        error=exc,
                                    )
                                )
                                return

                            overall_completed += 1
                            ready = BatchCandidateReadyEvent(
                                item_id=item.item_id,
                                caption_number=caption_number,
                                caption_total=len(plan),
                                take_number=take_number,
                                take_total=take_total,
                                overall_completed=overall_completed,
                                overall_total=overall_total,
                                replacing_existing=replacing_existing,
                                item_finished=take_number == numbers[-1],
                            )
                            if ready.item_finished:
                                # Finish any resize before allowing a save of this Caption.
                                cleanup.close()
                            emit_event(ready)
        finally:
            emit_event(OperationDoneEvent())

    return work


def make_preview_work(
    session: UtteranceSession,
    query_snapshot: AudioQuery,
    *,
    emit_event: Callable[[Any], None],
    use_session_sampling: bool = False,
) -> Callable[[], None]:
    """Build background work from call-time inputs; emit events without owning lifecycle state."""

    def work() -> None:
        try:
            with quiet_worker_output:
                if use_session_sampling:
                    result = session.preview_synthesis(
                        query_snapshot, use_session_sampling=True,
                    )
                else:
                    result = session.preview_synthesis(query_snapshot)
            emit_event(
                PreviewReadyEvent(
                    audio=result["audio"],
                    sampling_rate=int(result["sampling_rate"]),
                )
            )
        except BaseException as exc:
            emit_event(PreviewFailedEvent(exc))
        finally:
            emit_event(OperationDoneEvent())

    return work


def make_preparation_work(
    session: UtteranceSession,
    *,
    rebuild: bool,
    emit_event: Callable[[Any], None],
) -> Callable[[], None]:
    """Build background work from call-time inputs; emit events without owning lifecycle state."""

    def work() -> None:
        try:
            with quiet_worker_output:
                session.prepare_from_caption(retain_english_groups=True)
        except BaseException as exc:
            emit_event(
                SessionPreparationCompletedEvent(
                    session=session,
                    rebuild=rebuild,
                    error=exc,
                )
            )
        else:
            emit_event(
                SessionPreparationCompletedEvent(
                    session=session,
                    rebuild=rebuild,
                )
            )

    return work


def make_dictionary_work(
    intent: DictionaryOperationIntent,
    *,
    emit_event: Callable[[Any], None],
) -> Callable[[], None]:
    """Build background work from call-time inputs; emit events without owning lifecycle state."""

    def work() -> None:
        try:
            with quiet_worker_output:
                value = intent.work()
        except BaseException as exc:
            emit_event(
                DictionaryOperationCompletedEvent(
                    request=intent.request,
                    error=exc,
                )
            )
        else:
            emit_event(
                DictionaryOperationCompletedEvent(
                    request=intent.request,
                    value=value,
                )
            )

    return work


def make_generation_work(
    make_values: Callable[[], Iterable[Any]],
    *,
    cancellation_event: Event,
    emit_event: Callable[[Any], None],
) -> Callable[[], None]:
    """Build background work from call-time inputs; emit events without owning lifecycle state."""

    def work() -> None:
        try:
            with quiet_worker_output, ExitStack() as cleanup:
                values = iter(make_values())
                close = getattr(values, "close", None)
                if callable(close):
                    cleanup.callback(close)
                while not cancellation_event.is_set():
                    try:
                        candidate = next(values)
                    except StopIteration:
                        break
                    emit_event(GenerationCandidateEvent(candidate))
        except BaseException as exc:
            emit_event(GenerationFailedEvent(exc))
        finally:
            emit_event(OperationDoneEvent())

    return work

