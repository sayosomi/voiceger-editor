"""UI-thread ledger of slots still owned by a generation plan."""

from __future__ import annotations

from typing import Iterable


class GenerationReviewLedger:
    """Only consumed Ready events release a replacement slot for review.

    The worker can replace old WAVs before its Ready event is consumed. Keep
    all planned replacement and shrink slots unavailable until their ownership
    is retired. An already released slot is never generated again by this plan.
    """

    def __init__(self) -> None:
        self._pending: dict[str | None, set[int]] = {}
        self._ready: dict[str | None, set[int]] = {}
        self._shrinking: dict[str | None, set[int]] = {}

    def begin(self) -> None:
        self.clear()
        self._ready.clear()

    def start(self, item_id: str | None, numbers: Iterable[int], *, shrinking: Iterable[int] = ()) -> None:
        self._ready[item_id] = set()
        self._pending[item_id] = set(numbers)
        self._shrinking[item_id] = set(shrinking)

    def ready(self, item_id: str | None, number: int) -> None:
        self._pending.get(item_id, set()).discard(number)
        self._ready.setdefault(item_id, set()).add(number)

    def finish(self, item_id: str | None) -> None:
        self._pending.pop(item_id, None)
        self._shrinking.pop(item_id, None)

    def clear(self) -> None:
        self._pending.clear()
        self._shrinking.clear()

    def was_ready(self, item_id: str | None, number: int) -> bool:
        return number in self._ready.get(item_id, ())

    def owns(self, item_id: str | None) -> bool:
        return item_id in self._pending

    def pending(self, item_id: str | None) -> tuple[int, ...]:
        return tuple(sorted(self._pending.get(item_id, ())))

    def blocked(self, item_id: str | None) -> frozenset[int]:
        return frozenset(self._pending.get(item_id, ())) | frozenset(self._shrinking.get(item_id, ()))
