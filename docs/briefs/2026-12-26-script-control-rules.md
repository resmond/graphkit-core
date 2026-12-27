---
id: brief-2026-12-26-script-control-rules
kind: brief
track: T2
status: open
read_first:
  - CLAUDE.md
  - ~/src/drafts/sketch/promotion-script-control.md
  - src/graphkit_core/sequence/run.py
  - src/graphkit_core/guide.py
  - src/graphkit_core/sequence/answers.py
  - ../qt-graphkit/docs/sequences.md
---
# Brief: the script control - its rules

**Acting repository:** graphkit-core. **Goes first;** then qt-graphkit's `brief-2026-12-26-script-control-drawing`, then
qt-graphkit-app's `brief-2026-12-26-script-control-in-the-bar`. One session may do all three, in this order.
The owner signed off the promotion on 2026-12-26.

## Why
While a guide script leads, its moves are spread over a box at the top (Pause, Stop) and the callout (Next, and more when
paused). A draft put the moves in one control in the bottom bar and left only the way on in the narrative; it was used,
corrected and used again. The draft's record (`read_first`) says what was meant and what just happened. This is a rewrite
from that record, not a copy of the draft's code.

## Before writing
Go through the record's table "Meant, or just happened" with the owner, once, for all three briefs. Ask with it:
1. Is every skip kept, or only one with a reason? Also the skip of a step that only tells something?
2. Does "Continue" replace "Next" everywhere a guide asks (an agent's `guide_ask` too), or only in scripts? The word is part
   of the tool's contract and of the spoken answers ("next").
3. The words for the place: "introduction, 5 of 19", "step 1 of 3", "the end".

## The task
1. **What the control shows**, as data and with no toolkit: the place in words, long and short; which moves there are now;
   what the button that goes on is called, or that there is none, for a step that waits (`until`, a press, a verdict), for
   the last step, and with the narrative off.
2. **Skip** as a move of `ScriptRun`: on to the next step whose `only_if` holds, without counting the step as done; not
   offered on the last one.
3. **What was skipped** is kept: script, step, title, time, what the host says was open, and the reason if one is given
   later. Lines of JSON like `AnswerLog`: nothing is rewritten, the last line of an id counts. The host says where.
4. **The narrative's part:** with a voice the text, then the rest while that is being said; without one both. Whether it is
   shown at all: always without a voice.
5. **A fault to mend:** going back to a step whose `until` is already there leaves it at once (`_look_out`). A step gone back
   to waits until it is done again, or the person moves on. Decide how the host tells "done again" from "done before".
6. **Paused:** the moves the control has are no longer among the callout's choices for a host that shows the control. A host
   without it keeps them.
7. **`Display`** gets what a host needs to draw the control, with a default, so that other displays and the tests' own keep
   working. Taken up again, a script says that it runs before the marker is shown.
8. The settings (narrative wanted, follows the pointer, pointer blinks) are read and written tolerantly, as others are.
9. Record it as the next free decision in `../qt-graphkit/docs/decisions.md` (D88 when this was written).

## Done when
- Tests without a window cover the draft's `test_steer.py`, points 2 and 5, and a display that has no control.
- The existing guide, script and sequence tests pass, or a changed word is changed on purpose (question 2).

## Not in this brief
Guided choices, the pointer's palette (the whiteboarding-stylus), and anything about the drafts' own panels.
