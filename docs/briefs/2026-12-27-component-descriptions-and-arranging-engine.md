---
id: brief-2026-12-27-component-descriptions-and-arranging-engine
kind: brief
track: T2
status: done
closed_by: graphkit-core@ce4714e
read_first:
  - CLAUDE.md
  - ~/src/drafts/requirements-shaping-tools/next-step/term-sheet-3.md
  - ~/src/drafts/requirements-shaping-tools/next-step/design-target-1.md
  - ~/src/drafts/requirements-shaping-tools/next-step/slice-1.md
  - ~/src/drafts/requirements-shaping-tools/next-step/components/README.md
  - ~/src/drafts/requirements-shaping-tools/next-step/components/mechanisms.yaml
  - ~/src/drafts/sketch/engine.py
  - ~/src/drafts/sketch/components.yaml
  - ~/src/drafts/sketch/test_engine.py
  - src/graphkit_core/mwidget/spec.py
  - src/graphkit_core/mwidget/desk.py
  - src/graphkit_core/presence.py
  - src/graphkit_core/space.py
  - src/graphkit_core/live/rules.py
---
# Brief: components described in their spec, and an engine that arranges them

**Acting repository:** graphkit-core. **Goes first.** Two briefs follow and are not written yet: one in qt-graphkit (panels and
cards follow the patterns), one in qt-graphkit-app (the window's rules between components become operations). They are written
when this one has settled the description's form. Nothing in the hosts has to change for this brief to be done.

## Why
The components grew piece by piece. A scan of them (`read_first`: the component scan) found:
- **Fourteen ways** in this repository to declare something about a component, in two families that never meet: cards, bars and
  menus in YAML with layers; panels registered in Python with other words. For 56 of 118 components nothing is declared.
- **Nine sets of words** for how much of a component shows. "Resting" means out of sight in one place and small but showing in another.
- **What the person set by hand** is held in five or six unlike ways, and no value records who set it. An agent's attention
  operation on the desk writes what the code calls the person's layer.
- **The same arranging rule coded again and again** inside widgets: twelve clamps, ten polling timers, nine glide lengths.

A slice in the drafts then ran four panels of the sketch pad on six operations over what each panel declares, in place of a
table that named each panel. It gave the table's answer in every run of events, and the owner used it. The slice's record
(`read_first`) says what was meant. **This is a rewrite from that record, not a copy of the draft's code.**

## Decided by the owner, 2026-12-27
Not to be reopened here (the programme's decision tree has them under these ids):
- **`cards-and-panels-one-kind`:** cards and panels are one kind of component.
- **`component-description-inside-the-mwidget-spec`:** what the engine reads about a component is a block inside its MWidget spec file.
- **`first-cut-all-panels-and-cards`:** the first cut is all panels and cards: the desk, cards, the room maker, the bottom.
- **`rules-as-python-operations`:** operations are Python; no rule language.
- **`a-term-only-when-another-component-depends-on-it`:** what one widget reads to fill itself gets no term.
- **`content-states-and-lineage-later`:** this is about arranging attention and room only.
- **`words-borrowed-from-wai-aria`:** WAI-ARIA's words where it has them, as vocabulary only.
- **What the person set by hand** (the ideas journal, "What the person set by hand, and what lets go of it"): a value set by hand
  carries what releases it; until then nobody else changes it; a script ranks as an agent; what follows from the person's act is
  set by the rule; a refused change is said.
- **Attention** is a term of its own and says only how strongly a component stands out.

## Before writing
Go through these with the owner, once. Each changes a file format or drops something, so none is Claude's to settle alone.
1. **The block's words.** The term sheet's names are proposals (`holds work`, `wants room`, `shows`, `lets go`, `until`). They
   become a file format here: confirm or rename them first.
2. **One unit for sizes.** Pixels, lines, characters, shares of the window and a zoom factor are all in use for least and wished sizes.
3. **What is declared and never read.** No widget and no part of the app reads these: whether a panel opens over the others or
   makes room, and what it always shows (`presence.Traits`); three of the four presence types; `space.Pin`;
   `forms.least_lines`; `Desk.intent`, `Desk.layouts`, `Desk.prefs`; `card.kept_state`; `state.PLACEMENTS`. For each: wire it
   into the description, or drop it.
4. **Two engines share the window** (`space.decide` in pixels with forms; `Desk.docked` in shares with weights), and the app
   runs both. Which is the base for "gives way" and "shares the room"?
5. **The levels the sheet added** (*away*: out of sight but kept; *small*: a small form that stays): do they match what the desk
   calls held and shrunk, and what the room maker calls part?

## The task
All of it without a UI toolkit, as the rules of this repository say. Existing names and behaviour stay until a host's brief
changes them: this brief adds, and moves nothing out from under qt-graphkit or the app.

1. **The description block.** A spec gains a block that says, in the term sheet's words: the component's role; whether one works
   in it and whether it wants room; the levels of showing it can take and the one it starts at; the ways it can stand and where;
   its least and wished size and where its bands end; what it opens on and after how long it goes back; whether what is asked
   for in it lets go when the work moves on; what it says more about; the verbs it takes and the events it tells of. Read and
   checked as the spec is today, with an error that names the file and the word. A spec without the block gets what today's
   code implies for its shape, so every existing spec file still loads.
2. **One kind.** A panel has the same description as a card: the desk registers a panel from a spec, or builds the spec from
   what `register` is given today. The one bridge between the two families that exists has no caller; this replaces it.
3. **One set of words for how much shows.** One place maps the sheet's levels to and from the words in use (the card's four,
   presence's four, the desk's shown, shrunk and held, the room maker's forms, unfolding's numbered levels). The old words stay
   as what a host is told until its own brief; no rule here reads them.
4. **Values that know who set them.** A value a rule can change carries who set it (rule, script, agent, hand) and, when the
   person set it, what releases it (the activity ends, the work moves on, asked again, let go). The order is the one agreed
   above. The desk's operations gain who they are by; the tools an agent uses say "agent". The desk's attention layers and the
   MWidget's layers are this in other words: say how each maps, and change neither file format.
5. **The situation:** which component the person works in and how, who leads, and the focus window (that component and what
   says more about its current thing).
6. **Events in one shape:** what happened, in which component, by whom, through what. The kinds are on the term sheet. A press on
   a component's own controls (close, float, shrink) is told as that, not as work in it: the slice got this wrong once, and what
   the person had asked for elsewhere let go when they closed a panel.
7. **The engine and its first operations.** An operation says what it needs and what it gives, as `live/rules.py` already does
   for how nodes look. The first six are the slice's: the work moves, opens what is needed, keeps a way back, details follow,
   gives way, one at a time. No operation names a component. The engine answers an event with verbs for the host, with which
   operation gave each, and with what must be said because it was refused.
8. Record it as the next free decision in `../qt-graphkit/docs/decisions.md` (D88 when this was written, or D89 if the
   script-control brief has taken that).

## Done when
- **The slice's own test runs here:** four panels and nine events as in the drafts' `components.yaml` and `fold.yaml`, kept as
  a fixture, and the engine gives the table's answer in every run of up to five events from the start.
- **The agreed order is tested** as in the drafts' `test_engine.py`: what the person asked for is not undone by an agent; it lets
  go when the work moves on; what follows is the rule's; a refused change is said.
- **A check on source** shows that no operation names a component or an event.
- **Every spec file of the app loads,** with the block and without it, and each of the desk's panels has a description.
- **The existing tests pass,** with `lint-imports`, `ruff check` and `ruff format --check`; and qt-graphkit's and
  qt-graphkit-app's tests pass against this core unchanged.
- **Of the 25 recurring rules that are the acceptance list** (`~/src/drafts/requirements-shaping-tools/next-step/harvest-1.md`),
  say which this brief makes possible in logic (3, 10, 16, 18, 19, 22 and 23 are meant) and which wait for the hosts.

## Not in this brief
- Anything with Qt, and any change a host must make at the same time.
- The rules that need components to tell of events first: standing clear and keeping inside the window, following a target,
  gliding, answering after the event at hand, and nothing moving under a pressed mouse. They are in the design target, for the
  briefs that follow.
- Saying a state that needs content; lineage and provenance; the inside of the graph view; a language for writing rules.
- Removing any of the fourteen mechanisms. What is no longer read is dropped only after the hosts have moved, in their briefs.
