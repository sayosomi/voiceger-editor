"""UI-neutral state and lifecycle for one editable utterance."""

from __future__ import annotations

from copy import deepcopy
import json
from types import MappingProxyType
from typing import Any, Iterator, Mapping

from .mixed_language import build_mixed_audio_query, japanese_dictionary_pitch_options
from .output import SavedOutput
from .settings import Settings
from .styles import VoicegerStyle, get_style
from .synthesis import synthesize_audio_query
from .takes import TakeBatch, TakeCandidate
from .voiceger_adapter import VoicegerAdapter
from .voicevox_api_models import AudioQuery


EnglishWordGroups = tuple[tuple[str, tuple[str, ...]], ...]


def _validate_caption(caption: str) -> None:
    if not isinstance(caption, str):
        raise TypeError("caption must be a string")
    if not caption or not caption.strip():
        raise ValueError("caption must not be empty")
    if "\n" in caption or "\r" in caption:
        raise ValueError(
            "Only one utterance per request is supported; newlines are not supported"
        )


def _validate_settings(settings: Settings) -> None:
    if not isinstance(settings, Settings):
        raise TypeError("settings must be a Settings instance")


def _validate_query(query: AudioQuery) -> None:
    if not isinstance(query, AudioQuery):
        raise TypeError("query must be an AudioQuery instance")


_EDITOR_PREVIEW_SAMPLING = (1, 1.0, 1.0)
_PreviewCacheKey = tuple[str, int, str, str, str, str, tuple[int, float, float]]


def _preview_cache_key(
    *,
    adapter: VoicegerAdapter,
    query: AudioQuery,
    style: VoicegerStyle,
    sampling: tuple[int, float, float],
) -> _PreviewCacheKey:
    serialized_query = json.dumps(
        query.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return (
        serialized_query,
        style.id,
        style.name,
        style.filename,
        style.prompt_text,
        str(style.reference_path(adapter.voiceger_root)),
        sampling,
    )


class UtteranceSession:
    """Own one user-facing Caption, its synthesized query, settings, and takes."""

    def __init__(
        self,
        *,
        adapter: VoicegerAdapter,
        caption: str,
        query: AudioQuery | None,
        settings: Settings,
        pure_japanese_utterance_text: str | None = None,
    ) -> None:
        _validate_caption(caption)
        if query is not None:
            _validate_query(query)
        _validate_settings(settings)

        style = get_style(adapter.voiceger_root, settings.style_id)

        self._adapter = adapter
        self._caption = caption
        self._query: AudioQuery | None = None
        self._prepared_english_groups: dict[str, EnglishWordGroups] = {}
        self._pure_japanese_utterance_text = None
        if query is not None:
            owned_query = deepcopy(query)
            owned_query.speedScale = settings.speed
            self._query = owned_query
            if owned_query.voicegerSegments is None:
                actual_text = (
                    pure_japanese_utterance_text
                    if pure_japanese_utterance_text is not None
                    else caption
                )
                _validate_caption(actual_text)
                self._pure_japanese_utterance_text = actual_text
        self._settings = settings
        self._style = style
        self._active_batch: TakeBatch | None = None
        self._preview_cache: dict[_PreviewCacheKey, dict[str, Any]] = {}
        self._utterance_manually_edited = False

    @classmethod
    def from_caption(
        cls,
        *,
        adapter: VoicegerAdapter,
        caption: str,
        settings: Settings,
    ) -> UtteranceSession:
        """Create a lightweight Caption session without preparing its query."""

        _validate_caption(caption)
        _validate_settings(settings)
        return cls(
            adapter=adapter,
            caption=caption,
            query=None,
            settings=settings,
        )

    @classmethod
    def from_text(
        cls,
        *,
        adapter: VoicegerAdapter,
        caption: str,
        settings: Settings,
    ) -> UtteranceSession:
        """Create the initial query from the supplied Caption."""

        _validate_caption(caption)
        adapter.ensure_japanese_dictionary_active()
        query = build_mixed_audio_query(
            caption,
            english_g2p=adapter.english_phonemes,
            output_sampling_rate=32000,
            **japanese_dictionary_pitch_options(adapter),
        )
        _validate_query(query)
        return cls(
            adapter=adapter,
            caption=caption,
            query=query,
            settings=settings,
            pure_japanese_utterance_text=(
                caption if query.voicegerSegments is None else None
            ),
        )

    @property
    def is_prepared(self) -> bool:
        """Whether pronunciation/query preparation has completed successfully."""

        return self._query is not None

    @property
    def caption(self) -> str:
        """The current editable Caption, which may differ from the query."""

        return self._caption

    @property
    def pure_japanese_utterance_text(self) -> str | None:
        """Actual source text for a pure-Japanese query, when applicable."""

        if self._query is None or self._query.voicegerSegments is not None:
            return None
        return self._pure_japanese_utterance_text

    @property
    def synthesis_source_text(self) -> str:
        """Return the source text represented by the current synthesis query."""

        query = self._require_prepared_query()
        if query.voicegerSegments is not None:
            return "".join(
                segment.text for segment in query.voicegerSegments
            )
        return self._pure_japanese_utterance_text or ""

    @property
    def utterance_manually_edited(self) -> bool:
        return self._utterance_manually_edited

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def style(self) -> VoicegerStyle:
        return self._style

    @property
    def has_active_batch(self) -> bool:
        return self._active_batch is not None

    @property
    def candidates(self) -> tuple[TakeCandidate, ...]:
        if self._active_batch is None:
            return ()
        return self._active_batch.candidates

    @property
    def active_candidate_count(self) -> int:
        """Return the number of generated slots in the active batch."""

        return len(self.candidates)

    @property
    def query(self) -> AudioQuery:
        """Return a copy so callers cannot mutate session-owned query state."""

        return deepcopy(self._require_prepared_query())

    def replace_caption(self, caption: str) -> None:
        """Replace only Caption, leaving query state and active takes untouched."""

        _validate_caption(caption)
        self._caption = caption

    def replace_query(
        self,
        query: AudioQuery,
        *,
        pure_japanese_utterance_text: str | None = None,
    ) -> None:
        """Install a committed query edit and invalidate takes from the old one."""

        _validate_query(query)
        replacement = deepcopy(query)
        replacement.speedScale = self._settings.speed
        actual_pure_japanese_text = self._pure_japanese_utterance_text
        if replacement.voicegerSegments is None:
            if pure_japanese_utterance_text is not None:
                _validate_caption(pure_japanese_utterance_text)
                actual_pure_japanese_text = pure_japanese_utterance_text
        else:
            actual_pure_japanese_text = None

        self.discard_takes()
        self._prepared_english_groups = {}
        self._query = replacement
        self._pure_japanese_utterance_text = actual_pure_japanese_text
        self._utterance_manually_edited = True

    @property
    def prepared_english_groups(self) -> Mapping[str, EnglishWordGroups]:
        """Word boundaries from the last preparation, outside the durable query."""

        return MappingProxyType(self._prepared_english_groups)

    def prepare_from_caption(self, *, retain_english_groups: bool = False) -> None:
        """Prepare and atomically install a fresh complete query from Caption."""

        word_groups: dict[str, EnglishWordGroups] = {}

        def grouped_phonemes(text: str) -> list[str]:
            if text not in word_groups:
                word_groups[text] = self._adapter.english_word_phoneme_groups(text)
            return [phone for _, phones in word_groups[text] for phone in phones]

        self._adapter.ensure_japanese_dictionary_active()
        replacement_query = build_mixed_audio_query(
            self._caption,
            english_g2p=(
                grouped_phonemes if retain_english_groups else self._adapter.english_phonemes
            ),
            output_sampling_rate=32000,
            **japanese_dictionary_pitch_options(self._adapter),
        )
        _validate_query(replacement_query)
        replacement_query = deepcopy(replacement_query)
        replacement_query.speedScale = self._settings.speed
        pure_japanese_text = (
            self._caption if replacement_query.voicegerSegments is None else None
        )

        self.discard_takes()
        self._prepared_english_groups = word_groups
        self._query = replacement_query
        self._pure_japanese_utterance_text = pure_japanese_text
        self._utterance_manually_edited = False

    def build_pronunciation_from_caption(self) -> None:
        """Rebuild pronunciation/query from the current Caption."""

        self.prepare_from_caption()

    def stage_output_settings(self, settings: Settings):
        """Validate an Output-only change and stage a no-fail memory commit.

        Output format/path/sidecars do not change the synthesis query, Style,
        Take generation or historical candidates. In particular, they must
        not revalidate a reference WAV that may disappear after generation.
        The caller persists the configuration before invoking the commit.
        """
        _validate_settings(settings)
        synthesis_fields = (
            "style_id", "speed", "top_k", "top_p", "temperature", "take_count",
        )
        if any(getattr(settings, key) != getattr(self._settings, key)
               for key in synthesis_fields):
            raise ValueError("Output update cannot change synthesis settings")

        def commit() -> None:
            self._settings = settings

        return commit

    def stage_generation_settings(self, settings: Settings):
        """Preflight synthesis changes before disk persistence."""
        _validate_settings(settings)
        style = get_style(self._adapter.voiceger_root, settings.style_id)
        query = deepcopy(self._query) if self._query is not None else None
        if query is not None:
            query.speedScale = settings.speed
        changed = any(
            getattr(settings, key) != getattr(self._settings, key)
            for key in ("style_id", "speed", "top_k", "top_p", "temperature")
        )
        batch_commit = None
        if changed and self._active_batch is not None:
            if query is None:
                raise RuntimeError("pronunciation/query is not prepared")
            synthesizer = self._take_synthesizer(query, style, settings)
            batch_commit = self._active_batch.stage_generation(
                synthesizer, style_name=style.name, query=query,
            )

        def commit():
            if batch_commit is not None:
                batch_commit()
            self._settings = settings
            self._style = style
            self._query = query

        return commit

    def replace_settings(self, settings: Settings, *, preserve_takes: bool = False) -> None:
        """Apply settings; optionally retain historical candidates for item voice edits."""

        _validate_settings(settings)
        style = get_style(self._adapter.voiceger_root, settings.style_id)
        replacement_query = (
            deepcopy(self._query) if self._query is not None else None
        )
        if replacement_query is not None:
            replacement_query.speedScale = settings.speed

        synthesis_fields = ("style_id", "speed", "top_k", "top_p", "temperature")
        synthesis_changed = any(
            getattr(settings, name) != getattr(self._settings, name)
            for name in synthesis_fields
        )
        if synthesis_changed and preserve_takes and self._active_batch is not None:
            # Reconfigure future regenerations, without rewriting old candidates.
            if replacement_query is None:
                raise RuntimeError("pronunciation/query is not prepared")
            synthesizer = self._take_synthesizer(
                replacement_query, style, settings
            )
            self._active_batch.set_generation(
                synthesizer, style_name=style.name, query=replacement_query
            )
        elif synthesis_changed:
            self.discard_takes()
        self._settings = settings
        self._style = style
        self._query = replacement_query

    def preview_synthesis(
        self, query: AudioQuery, *, use_session_sampling: bool = False,
    ) -> dict[str, Any]:
        """Preview an utterance with item sampling or a deterministic editor draft."""

        _validate_query(query)
        self._require_prepared_query()
        query_snapshot = AudioQuery.model_validate(query.model_dump())
        style_snapshot = deepcopy(self._style)
        adapter = self._adapter
        settings = self._settings
        query_snapshot.speedScale = settings.speed
        sampling = (
            (settings.top_k, settings.top_p, settings.temperature)
            if use_session_sampling else _EDITOR_PREVIEW_SAMPLING
        )
        cache_key = _preview_cache_key(
            adapter=adapter,
            query=query_snapshot,
            style=style_snapshot,
            sampling=sampling,
        )
        cached = self._preview_cache.get(cache_key)
        if cached is not None:
            return dict(cached)

        top_k, top_p, temperature = sampling
        result = synthesize_audio_query(
            adapter=adapter,
            query=query_snapshot,
            style=style_snapshot,
            top_k=top_k,
            top_p=top_p,
            temperature=temperature,
        )
        self._preview_cache[cache_key] = dict(result)
        return dict(result)

    def _take_synthesizer(
        self,
        query: AudioQuery,
        style: VoicegerStyle,
        settings: Settings,
        *,
        top_k: int | None = None,
        top_p: float | None = None,
        temperature: float | None = None,
    ):
        """Capture a fresh immutable synthesis recipe for future Take operations."""
        query_snapshot = deepcopy(query)
        style_snapshot = style
        adapter = self._adapter
        resolved_top_k = settings.top_k if top_k is None else top_k
        resolved_top_p = settings.top_p if top_p is None else top_p
        resolved_temperature = (
            settings.temperature if temperature is None else temperature
        )

        def synthesize_one():
            synthesis_kwargs = {
                "adapter": adapter,
                "query": deepcopy(query_snapshot),
                "style": style_snapshot,
                "top_k": resolved_top_k,
                "top_p": resolved_top_p,
                "temperature": resolved_temperature,
            }
            if (
                query_snapshot.voicegerSegments
                and {
                    segment.language
                    for segment in query_snapshot.voicegerSegments
                }
                == {"ja", "en"}
            ):
                synthesis_kwargs["capture_mixed_lab_provenance"] = True
            return synthesize_audio_query(**synthesis_kwargs)

        return synthesize_one

    def generate_takes(
        self,
        *,
        take_count: int | None = None,
        top_k: int | None = None,
        top_p: float | None = None,
        temperature: float | None = None,
    ) -> Iterator[TakeCandidate]:
        """Start a take batch using a fixed snapshot of synthesis conditions."""

        if self._active_batch is not None:
            raise RuntimeError("a take batch is already active")

        query_snapshot = deepcopy(self._require_prepared_query())
        style_snapshot = self._style
        settings_snapshot = deepcopy(self._settings)
        source_text_snapshot = self.synthesis_source_text
        adapter = self._adapter
        resolved_take_count = (
            settings_snapshot.take_count if take_count is None else take_count
        )
        resolved_top_k = settings_snapshot.top_k if top_k is None else top_k
        resolved_top_p = settings_snapshot.top_p if top_p is None else top_p
        resolved_temperature = (
            settings_snapshot.temperature if temperature is None else temperature
        )

        synthesize_one = self._take_synthesizer(
            query_snapshot, style_snapshot, settings_snapshot,
            top_k=resolved_top_k, top_p=resolved_top_p,
            temperature=resolved_temperature,
        )

        batch = TakeBatch(
            take_count=resolved_take_count,
            synthesize_one=synthesize_one,
            style_name=style_snapshot.name,
            source_text=source_text_snapshot,
            query=query_snapshot,
        )
        try:
            iterator = batch.generate_all()
        except BaseException:
            batch.close()
            raise

        self._active_batch = batch
        return iterator

    def regenerate_take(
        self, take_number: int, *, protected_numbers: frozenset[int] = frozenset()
    ) -> TakeCandidate:
        batch = self._require_active_batch()
        if protected_numbers:
            return batch.regenerate(
                take_number, protected_numbers=protected_numbers
            )
        return batch.regenerate(take_number)

    def regenerate_all_takes(
        self,
        *,
        take_count: int | None = None,
        protected_numbers: frozenset[int] = frozenset(),
    ) -> Iterator[TakeCandidate]:
        resolved_take_count = (
            self._settings.take_count if take_count is None else take_count
        )
        batch = self._require_active_batch()
        if protected_numbers:
            return batch.regenerate_all(
                resolved_take_count, protected_numbers=protected_numbers
            )
        return batch.regenerate_all(resolved_take_count)

    def accept_take(self, take_number: int) -> SavedOutput:
        batch = self._require_active_batch()
        if self._settings.output_format == "wav":
            output_encoding = self._settings.wav_encoding
        elif self._settings.output_format == "flac":
            output_encoding = self._settings.flac_encoding
        else:
            output_encoding = self._settings.mp3_bitrate
        accept_kwargs = {
            "caption": self._caption,
            "output_dir": self._settings.output_dir,
            "save_text": self._settings.save_text,
            "filename_template": self._settings.filename_template,
            "output_format": self._settings.output_format,
            "output_encoding": output_encoding,
        }
        if self._settings.save_lab:
            accept_kwargs["save_lab"] = True
        return batch.accept(
            take_number,
            **accept_kwargs,
        )

    def discard_takes(self) -> None:
        batch = self._active_batch
        if batch is None:
            return
        batch.close()
        self._active_batch = None

    def close(self) -> None:
        self.discard_takes()

    def __enter__(self) -> UtteranceSession:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def _require_prepared_query(self) -> AudioQuery:
        if self._query is None:
            raise RuntimeError("pronunciation/query is not prepared")
        return self._query

    def _require_active_batch(self) -> TakeBatch:
        if self._active_batch is None:
            raise RuntimeError("no take batch is active")
        return self._active_batch
