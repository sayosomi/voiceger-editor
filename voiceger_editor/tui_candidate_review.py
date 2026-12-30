"""Transient, reversible candidate exclusions for Batch Item auditioning."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from weakref import WeakKeyDictionary


@dataclass(frozen=True)
class CandidateReviewSnapshot:
    visible: tuple[Any, ...] = ()
    hidden: tuple[Any, ...] = ()
    browsing_hidden: bool = False
    waiting_number: int | None = None
    pending_numbers: tuple[int, ...] = ()

    @property
    def maximum_number(self) -> int:
        return max((take.number for take in self.visible + self.hidden), default=0)

    @property
    def visible_numbers(self) -> tuple[int, ...]:
        return tuple(take.number for take in self.visible)

    @property
    def hidden_numbers(self) -> tuple[int, ...]:
        return tuple(take.number for take in self.hidden)


class CandidateReview:
    """Own exclusion history by live session and exact candidate identity.

    Reusing a Take number after regeneration never inherits an exclusion.
    No candidate files, session metadata or batch data are modified.
    """

    def __init__(self) -> None:
        self._history: WeakKeyDictionary[Any, list[Any]] = WeakKeyDictionary()
        self._auditioned: WeakKeyDictionary[Any, dict[int, Any]] = WeakKeyDictionary()
        self.waiting: tuple[Any, int] | None = None
        self.browsing_hidden = False
        self.return_focus: tuple[str, int | None] = ("candidate_end", None)

    def remember_audition(self, session: Any, candidate: Any) -> None:
        self._auditioned.setdefault(session, {})[candidate.number] = candidate

    def matches_audition(self, session: Any, candidate: Any) -> bool:
        previous = self._auditioned.get(session, {}).get(candidate.number)
        return previous is None or previous is candidate

    def snapshot(
        self, session: Any | None, accepted: frozenset[int],
        *, pending: tuple[int, ...] = (), blocked: frozenset[int] = frozenset(),
    ) -> CandidateReviewSnapshot:
        if session is None:
            return CandidateReviewSnapshot()
        candidates = tuple(session.candidates)
        live = {take.number: take for take in candidates}
        history = self._history.get(session, [])
        # Keep only exact, live, unaccepted candidate objects.
        history[:] = [
            take for take in history
            if live.get(take.number) is take and take.number not in accepted
        ]
        if not history:
            self._history.pop(session, None)
        hidden_numbers = {take.number for take in history}
        return CandidateReviewSnapshot(
            visible=tuple(
                take for take in candidates
                if take.number not in hidden_numbers and take.number not in blocked
            ),
            hidden=tuple(
                take for take in candidates
                if take.number in hidden_numbers and take.number not in blocked
            ),
            waiting_number=self.waiting[1] if self.waiting and self.waiting[0] is session else None,
            pending_numbers=pending,
            browsing_hidden=self.browsing_hidden,
        )

    def hide(self, session: Any, number: int, accepted: frozenset[int]) -> bool:
        snapshot = self.snapshot(session, accepted)
        if number in accepted:
            return False
        take = next((take for take in snapshot.visible if take.number == number), None)
        if take is None:
            return False
        self._history.setdefault(session, []).append(take)
        return True

    def restore(
        self, session: Any, accepted: frozenset[int], number: int | None = None,
        *, blocked: frozenset[int] = frozenset(),
    ) -> int | None:
        self.snapshot(session, accepted)
        history = self._history.get(session, [])
        if not history:
            return None
        index = next((
            i for i in range(len(history) - 1, -1, -1)
            if history[i].number not in blocked
            and (number is None or history[i].number == number)
        ), None)
        if index is None:
            return None
        return history.pop(index).number
