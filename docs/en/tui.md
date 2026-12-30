# TUI

Voiceger Editor provides a keyboard-first terminal interface.

Start it with:

```bash
voiceger-editor
```

Or provide the first Caption:

```bash
voiceger-editor "このずんだ餅はvery sweetなのだ。"
```

## Basic workflow

Voiceger Editor starts at the top-level `BATCH LIST`.

```text
BATCH LIST
→ Enter a Caption
→ BATCH ITEM n/m
→ check or edit pronunciation
→ Generate
→ listen to Takes
→ accept preferred Takes
```

English-only Captions are supported alongside Japanese and mixed Japanese-English
Captions. Opening an unprepared Caption starts pronunciation preparation for that
Caption; when preparation succeeds, the normal Japanese or English pronunciation
rows become available.

On `BATCH LIST`, Space toggles whether the focused Caption is selected for
outer batch generation. Left / Right on `Takes` changes the batch default Take
count. Open a Caption to use its visible Batch Item actions, including Caption
deletion. `Generate selected` is the entry point for the sequential multi-Caption
generation workflow. Open the generating Caption to review and save its completed Takes while the remaining Takes continue generating. Esc returns to BATCH LIST without stopping generation.

`Add captions` accepts multiple lines at once. Paste a multiline block directly,
or press Ctrl+N to insert a line break manually. Enter finishes text editing;
then activate `Apply`. Each non-empty line becomes one independent Caption in
the same order, while blank-only lines are ignored. The normal editor for an
existing Caption still uses Enter to finish editing and never splits that
Caption into multiple items.

When an individual Caption is still generating in the background, `Add captions`
remains available from BATCH LIST and does not cancel or retarget that generation.
Editing an existing Caption remains unavailable until its synthesis-affecting work
is finished.

## Read and Write batch recipes

The Batch List exposes `[R] Read batch` and `[W] Write batch` for logical
batch recipe files. The recommended suffix is `.voiceger.json`.

Write uses the same saved Output directory used elsewhere in the TUI.
`[F] Output` edits that shared `Settings.output_dir` in place. The recipe
file name defaults to `batch.voiceger.json` and is edited separately; Write
always resolves that file name under the current Output directory.

Read accepts a temporary filesystem path, including paths that begin with
`~`. Its initial File path is the saved Output directory, ready for a file
name to be entered, but changing the Read path does not change Output. The
recipe core expands and validates the complete file before the active Batch
List is changed. If the current batch is non-empty, Voiceger Editor asks for
explicit replacement confirmation first. Cancelling the confirmation or
reading an invalid file leaves the current batch unchanged.

The recipe stores the logical batch needed to reconstruct prepared Captions,
including explicit pronunciation/source sections and synthesis settings. A
Caption must therefore have prepared pronunciation before it can be written.

Recipe files are intended to be human-readable working files. For example, you
can Write a `.voiceger.json` file, edit it in VS Code, then Read it back into
the Batch List.

Recipes are not runtime-resume snapshots. Generated candidate Takes, accepted
Take state, playback state, and generation progress are not written and are not
resumed by Read. After Read, the reconstructed Captions are immediately
editable and can generate new Takes.

## Main controls

- Up / Down: move through selectable rows.
- Enter: open the focused Batch List Caption or activate the selected Batch Item row.
- Left / Right: adjust Batch List Takes or a supported Batch Item value.
- Tab / Shift+Tab: move between major areas inside a Batch Item.
- Space: toggle Batch List inclusion, or replay the selected Take inside a Batch Item.
- Esc: go back one level. Active Take generation continues in the background.
- Ctrl+C: cancel active cancellable Take generation; otherwise quit.
- `?`: Help.
- `q`: Quit explicitly, including while generation is active.

The TUI uses one vertical navigation flow. Editing opens a focused editor instead of changing values accidentally during normal navigation.

## Numbered-list navigation

Batch List Captions, Dictionary words, and Batch Item Take candidates share the
same numbered-list convention:

- items 1 through 9 show bracketed shortcuts such as `[1]` and can be opened or
  focused directly with that number key;
- when a list has 10 or more items, `[0]` opens an explicit number entry;
- type the target number and press Enter to jump;
- Esc cancels number entry;
- an out-of-range number reports a Warning and keeps number entry active.

For Batch List, the jump opens the requested Caption. For Dictionary lists, it
opens the requested word. For Take candidates, it focuses and plays the requested
Take; that jump Enter does not Accept it.

## Caption

From `BATCH LIST`, select a Caption and press Enter to open its `BATCH ITEM n/m`
screen. Inside the Batch Item, select the Caption row and press Enter, or press
`e` from anywhere on the screen, to edit the source text.

Example:

```text
今日は雨なのだ。
```

English-only text is supported:

```text
Caption 01
```

Mixed Japanese-English text is also supported:

```text
このずんだ餅はvery sweetなのだ。
```

After changing the Caption, apply the edit before continuing.

Use `[X] Delete caption` from the Batch Item action menu to remove the current
Caption. The confirmation is a normal two-row modal: Up/Down selects
`[D] Delete caption` or `[Esc] Cancel`, Enter activates the selected row,
`D` confirms directly, and Esc cancels directly and returns to the same Batch
Item.

## Preview the entire Batch Item

Press `p` or select `[P] Preview` below the last pronunciation row and press
Enter. Preview reads all prepared sections using the item's current Style,
Speed and sampling settings. It includes applied pronunciation edits even
when the Caption text differs. It leaves candidate Takes, acceptance markers
and saved files untouched and creates no new Take.

## Build pronunciation

`Build pronunciation` rebuilds pronunciation from the current Caption.

Shortcut:

```text
b
```

When a Batch Item has not been prepared yet, opening it automatically starts the
same preparation pipeline and shows preparation Status until it completes. This
includes English-only Captions, which use Voiceger's English G2P.

You can open an unprepared Caption or press `b` to rebuild its pronunciation
while another Caption is generating. During batch generation, this works for
completed Captions and Captions outside the batch. Preparation and Take saving
share one worker, so finish one before starting the other. English pronunciation
may wait for Voiceger to finish using the shared runtime.

If manual pronunciation edits already exist, the TUI asks for confirmation before replacing them.

Rebuilding pronunciation clears existing candidate Takes and any acceptance state tied to them.

## Japanese pronunciation

A Japanese pronunciation row shows the current reading and accent.

- Left / Right moves the accent by one mora.
- Enter opens the Japanese pronunciation editor.

The editor can:

- edit the reading;
- preview the draft;
- apply the draft;
- save the pronunciation to the Japanese dictionary;
- edit the section text.

Preview generates temporary audio from the draft. Preview does not apply the edit and does not create a normal Take batch.

Applying a pronunciation change clears existing candidate Takes.

See [Pronunciation](pronunciation.md).

## English pronunciation

English text is edited by word group.

- Left / Right moves primary stress between stress-bearing vowels when possible.
- Enter opens the ARPAbet editor.

The editor can:

- edit phoneme tokens;
- preview the draft;
- apply the draft;
- save the pronunciation to the English dictionary;
- edit the section text.

See [Pronunciation](pronunciation.md).

## Sections

Mixed text is stored as Japanese and English sections.

Use `Add section` or shortcut:

```text
a
```

In the Add Section editor:

- Left / Right changes the language;
- Enter edits the text;
- Apply adds the section.

Existing section text can also be edited from a pronunciation editor.

## Generate Takes

Select `Generate` and press Enter, or press:

```text
g
```

The default number of Takes is 4.

The Generate row can adjust the Take count with Left / Right.

If Takes already exist, Generate replaces only unaccepted candidate slots. Accepted Takes retain their original audio, generation-time settings, and acceptance markers. When every Take is accepted, regeneration does nothing. A smaller Take count cannot delete an accepted numbered slot; increase the count or explicitly clear candidates first.

During cancellable Take generation, Esc keeps its normal Back meaning. You can return from a generating Batch Item to BATCH LIST and generation continues for that Caption in the background.

While an individual Generate or regenerate-all operation remains active, the originating Caption row in BATCH LIST shows live completed-Take progress as a percentage, including `[0%]` before the first Take completes. When that operation ends, the row returns to the normal candidate-state display.

Voiceger Editor keeps a single synthesis slot and does not queue another Generate request behind active work. When another Batch Item is open during generation, its Generate row remains visible but is marked `[busy]` and does not show the other Caption's progress. BATCH LIST similarly marks `Generate selected` as `[busy]`. Activating either action does not start, replace, or queue work; Status identifies the active Caption or batch generation and tells you to finish or cancel it first. Busy Generate rows omit adjustable angle brackets because the Take count is not currently actionable.

Batch List also summarizes per-Caption review state: `[✓]` means a Take has
been accepted, `[!]` means generation completed and still needs review, and
`[⚠]` marks a cancelled or failed generation outcome. Active generation
temporarily replaces that marker with percentage progress.

Active Take generation has its own persistent footer line, separate from ordinary Status. For example:

```text
Generating: Caption 1 · 2/4 (50%) · [Ctrl+C] Cancel generation
Warning: Generate Caption 2 is unavailable while generation is active.
```

Generation progress continues to update without erasing the Warning response to a blocked Generate action. Unrelated Status messages likewise do not hide the active generation indicator. The extra progress row disappears when generation ends.

Press Ctrl+C to request generation cancellation. Cancellation occurs at a safe Take boundary rather than interrupting synthesis in the middle of one Take, so any completed Takes are preserved and the application remains open. While cancellation is available, the generation progress line shows `[Ctrl+C] Cancel generation`.

If generation finishes at the same moment you press Ctrl+C, Voiceger Editor keeps a completion guard so that Ctrl+C does not accidentally quit or discard the finished results. Repeated Ctrl+C remains harmless until another non-Ctrl+C interaction restores the normal idle Ctrl+C Quit meaning. The `q` shortcut remains the explicit Quit action at all times.

## Listen to Takes

Moving focus onto a Take plays it for review. Use:

- Space to replay the focused Take;
- number keys `1` through `9` to focus and play that Take directly;
- when Take numbers reach 10, `0` → number → Enter to focus and play a visible Take;
- Right Arrow to hide an unaccepted Take and immediately play the next visible one;
- Down/Up to keep the current Take and listen to the next/previous visible one;
- Home from the Candidates list or its end row to restart from the first remaining Take;
- Left Arrow (or `u`) from the Candidates list or its end/waiting row to undo
  the most recent exclusion and replay the restored Take;
- `t` to audition Hidden Takes; Enter restores the focused Take and Esc returns;
- `r` to regenerate only the focused Take when that action is available.

Candidate numbers are not renumbered. Hidden Takes cannot be selected by a
normal number jump or accepted while hidden. The end row is safe even when all
Takes are hidden; Undo and Hidden remain available. Exclusion is temporary per
Caption and does not save or delete any audio. Clearing or invalidating Takes
also clears the exclusion history. A regenerated replacement is visible.
The compact `Candidates (N)` heading counts completed, visible Takes.
The `[T] Hidden (N)` count appears only when there are exclusions; see `?` Help
for the full shortcuts.

You can review completed Takes during individual or batch generation, including
the Caption currently generating. During regeneration, a replacement is only
available for review after its new audio is ready, and inherits no exclusion.
When Right or Down reaches the next unfinished Take, the focused
`Waiting for Take N…` row automatically plays it once when it is ready.
Move away, open Hidden, or enter a Take number to cancel the automatic playback.
New Takes otherwise appear without interrupting your review.

Regenerating one unaccepted Take leaves the other candidates unchanged. Pressing
`r` on an accepted Take does not regenerate it, replace its WAV, or remove its
acceptance marker. BATCH LIST generation also skips accepted Take slots.

## Accept a Take

Focus a Take and press Enter. Repeat for any other Takes you want to accept.
You can save one completed Take at a time even while the same Caption is
generating, individually or in a batch. Saving does not interrupt generation or
prevent you from reviewing other completed Takes. A Take being saved cannot be
hidden or replaced; if saving fails, retry with Enter. Saved files remain when
generation is cancelled.

Each newly accepted Take is saved independently in the configured audio format
(WAV or FLAC, or MP3 when ffmpeg is available).

After a successful save, the accepted candidate shows `✓`. The corresponding Batch List Caption
shows `[✓]` for one accepted Take, `[✓2]` for two, and so on.

Pressing Enter on an already accepted Take does not create another output file.
When filenames collide, the existing `-2`, `-3`, etc. suffix handling keeps
each saved Take separate, including its enabled TXT and LAB sidecars.

Acceptance does not discard the candidate set. You can continue reviewing and
regenerating unaccepted candidates after acceptance.

## Clear candidates

Use `Clear candidates` or shortcut:

```text
c
```

The TUI asks for confirmation before deleting the current candidate set.

Candidate clearing is not available while synthesis is actively running.

## Changes that preserve or clear Takes

Changing shared Style, Speed, Top K, Top P, or Temperature, or changing a Caption's individual Style/Speed, **preserves existing candidate Takes and their acceptance markers**. Future generation and regeneration use the new settings. Previous Takes keep their original audio and generation-time properties; accepted Takes remain protected.

Changing the configured Take count or output settings also preserves existing candidates. Output settings apply when a Take is accepted.

Changes to the spoken content still clear candidates and associated acceptance state where required. These include:

- Japanese pronunciation or accent;
- English phonemes or stress;
- section text or section structure;
- rebuilt pronunciation.

Explicitly clearing candidates or deleting a Caption also removes its temporary candidate state; already saved output files are not deleted.

## Batch List shortcuts

| Key | Action |
| --- | --- |
| Space | Toggle focused Caption `[x] / [ ]` |
| Enter | Open focused Caption |
| `1`–`9` | Open the matching Caption directly |
| `0` | With 10+ Captions, enter an arbitrary Caption number |
| Left / Right | Change batch default Takes when `Takes` is focused |
| `a` | Add captions |
| `g` | Generate selected |
| `r` | Read batch recipe |
| `w` | Write batch recipe |
| `s` | Settings |
| `d` | Dictionary |
| `?` | Help |
| `q` | Quit |

## Batch Item shortcuts

| Key | Action |
| --- | --- |
| `[` / `]` | Previous / next Batch Item |
| Left / Right on `BATCH ITEM n/m` | Previous / next Batch Item |
| `1`–`9` | Focus and play the matching Take |
| `0` | With 10+ Takes, enter an arbitrary Take number |
| Right Arrow on a candidate | Hide an unaccepted Take and advance |
| Left Arrow on Candidates / `u` | Undo the most recent exclusion and replay the restored Take |
| Up / Down on Candidates | Keep the Take and audition the previous / next visible Take |
| Home on Candidates | Listen from the first visible Take |
| `t` | Browse Hidden Takes; Enter restores the focused Take, Esc returns |
| Space on a candidate | Replay the focused Take |
| Enter on a candidate | Accept and save the completed Take |
| `f` | Edit Output path |
| `e` | Caption |
| `b` | Build pronunciation |
| `p` | Preview the entire Batch Item |
| `a` | Add section |
| `g` | Generate / regenerate all Takes |
| `c` | Clear candidates |
| `x` | Delete caption (with confirmation) |
| `s` | Settings |
| `d` | Dictionary |
| `?` | Help |
| `q` | Quit |

Press `f` from Batch Item to jump directly into Output path editing.
The `[` and `]` shortcuts move between Batch Items without wrapping; focusing
the `BATCH ITEM n/m` navigator exposes the same movement on Left / Right.
Other Settings-local shortcuts are available after opening Settings.

## Settings and dictionary

Settings contain style, speed, Take count, output, sidecars, and sampling controls.

See [Settings](settings.md).

The Dictionary screen contains separate Japanese and English dictionaries.

See [User Dictionary](dictionary.md).

## Quit

Press `q` from Batch List or Batch Item to quit.

If synthesis is running, Voiceger Editor performs safe cleanup. A cancellable batch stops at a supported boundary rather than leaving partial application state.
