---
id: brief-2026-12-22-popups-in-panels-read
kind: brief
track: T2
status: in-progress
read_first:
  - src/graphkit_core/mwidget/design.py
  - ../qt-graphkit/src/qt_graphkit/widgets/mpanels.py
  - ../qt-graphkit/tests/test_card_readable.py
  - ../qt-graphkit-app/tests/test_popups_readable.py
---
# Brief: popups opened inside a desk panel read (design rules for menus and dialogs)

**Asked by:** qt-graphkit-app (the owner, 2026-12-22). **Acting repository:** graphkit-core. **Goes first;** then
qt-graphkit's `brief-2026-12-22-popups-in-panels-check`.

## Why

The owner, 2026-12-22: right-clicking to paste into the chat box, the menu's text is invisible until an item is
hovered; it happened in other dialogs too. Measured in qt-graphkit-app (light theme, the desk's panels in their
default dark scheme):

- the chat box's context menu: text `#eef1f5` on `#ffffff`;
- a message box opened from the chat panel (as the approval question is): the message invisible, light text on
  light grey; only its OK button reads (styled by the panel);
- an input dialog opened from the work items panel: the label invisible, its field and buttons dark (the
  panel's), the dialog's ground light.

## The cause

A panel's sheet is `chrome_qss` + `content_qss` (qt-graphkit's `Panel` sets it on the `QFrame#mpanel`).
`chrome_qss` gives `QFrame#mpanel` a `color`, and `content_qss` has `QFrame#mpanel QWidget { color: ... }`. With
style sheet propagation (the app sets `AA_UseStyleSheetPropagationInWidgetStyles`), and because an ancestor's
sheet applies to every descendant widget, a menu, dialog or message box parented to a widget inside the panel
takes the panel's text colour and its button and input rules, while its own ground stays the application
palette's. A nearer sheet beats the application's, so a host cannot fix it from its own app-wide sheet; the rule
has to be in the panel's sheet. qt-graphkit fixed the same for its floating card (885e32b) by giving the card's
content a sheet of its own.

## The task

1. **Popup rules** in `design.py` (Qt-free, as the other sheets), scoped under `QFrame#mpanel` and more specific
   than `QFrame#mpanel QWidget`: `QMenu` (with its items, selected and disabled, as `app_qss` draws the menu
   bar's menus), `QDialog` and `QMessageBox` (ground, text, and what sits in them: labels, check and radio
   buttons, group boxes, inputs, item views, buttons), so a popup opened inside a panel wears that panel's
   scheme's popup look: readable, and like the menu bar's menus in the same scheme.
2. **Always in the panel's sheet:** a plain panel gets `chrome_qss` only, and its `color` reaches popups too,
   so the rules ride with `chrome_qss` (or a `popup_qss` that every caller of `chrome_qss` appends; say which).
3. **Tests** (Qt-free where they can be): the rules exist for every scheme and density; each rule's text and
   ground colours stand at least WCAG 4.5:1 apart.

## Done when

- The tests pass, and qt-graphkit's check brief and qt-graphkit-app's `tests/test_popups_readable.py` pass
  with its light-theme expected failures (`IN_PANEL`, strict) turned into passes, which the app then drops.

## Not in this brief

Tooltips (top-level windows, not under the panel; `app_qss` covers them where it is applied). The app's own
dialogs opened from the main window (they read today). The message bubble stack.
