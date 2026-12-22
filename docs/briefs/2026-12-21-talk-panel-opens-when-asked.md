---
id: brief-2026-12-21-talk-panel-opens-when-asked
kind: brief
track: T2
status: done
closed_by: graphkit-core@eedea7d
read_first:
  - src/graphkit_core/presence.py
  - tests/test_presence.py
  - ../qt-graphkit/src/qt_graphkit/widgets/card.py
  - ../qt-graphkit/src/qt_graphkit/widgets/receding.py
---
# Brief: the talk panel opens when asked, never because the pointer passes by

**Acting repository:** graphkit-core (the rule; ADR 0006). **Goes first;** the qt-graphkit brief
`brief-2026-12-21-talk-chip-click-and-readable-card` (its `docs/briefs/`) builds the click on it.

**Origin:** the owner, 2026-12-21, in a qt-graphkit-app session: "we need to make the SnL panel only
pop up when you click on something in the bottom window bar because it keeps popping up from the
mouse swooshing by and this is not working." (SnL panel = the Speak & Listen panel, the talk panel.)

## What happens now

`presence.TALK` takes the "tool" type's `wakes_by = {POINTER, GUIDE, KEY}`. qt-graphkit's
`MWidgetCard.look()` asks `Presence.look(near, ...)` every 80 ms, and a pointer within `CLOSE`
(40 px) of the resting chip opens the panel. The chip rests at the right end of the status bar, so a
pointer crossing the bottom of the window opens it.

## To build

1. **`TALK` is not woken by the pointer.** Its `wakes_by` is `{GUIDE, KEY}` plus a new waker
   **`CLICK`** ("click": the person clicked its label). Leave `TYPES["tool"]` and other panels as they
   are; this is the talk panel's own trait. (If more cards should follow later, that is the owner's
   call; don't change them here.)
2. **`Presence.click()`**: open, like `key()`, when `CLICK` is in `wakes_by`. Whether it should toggle
   (a second click on the label of an open panel rests it) is a choice: propose toggle in the reply,
   build open-only unless the owner says toggle. *The owner, 2026-12-22: **toggle**: a second click on the chip of an
   open panel rests it.*
3. **The pointer still holds an open panel.** Today `look()` keeps the panel open only through
   `wakes` (which needs `POINTER`) or `held_by`. Without `POINTER` in `wakes_by`, a panel opened by a
   click would recede 1.5 s later even with the pointer on it. Separate the two: the pointer being
   near *holds* an open panel (it does not *open* a resting one). Add `POINTER` to what holds it (or
   an equivalent rule in `look()`), so: resting + pointer near -> stays resting; open + pointer near
   -> stays open; open + pointer gone -> recedes after `recedes_after` as now.
4. **Module docstring:** "near: the person is at it (the pointer comes close, ...)" gets the new rule
   for panels without `POINTER`: a click, a key or its pin opens it; the pointer only keeps it open.

## Tests (`tests/test_presence.py`)

- A resting `TALK` panel with the pointer near stays resting, at every `look()`.
- `click()` opens it; with the pointer near it stays open past `recedes_after`; with the pointer gone
  it rests after `recedes_after`; `held_by` (button, menu, keyboard) still holds it.
- `key()`, `present()` and `pin()` behave as before.
- A panel of `TYPES["tool"]` other than `TALK` is unchanged (pointer still wakes it).

## Not here

The chip's click handler and the card's look (qt-graphkit brief). The app's bottom-bar item (shows or
hides the chip) stays as it is unless the owner asks otherwise.

## Done when

The tests pass, `uv run lint-imports`, `ruff check` and `ruff format --check` pass, and the
qt-graphkit brief can call `presence.click()`.
