"""The rules of the speaking box (no Qt; units 6 and 7 of the live reviews): the box that goes
along with a guide script, stands near what it speaks of and points at it with a line of its own.

| Module | Holds |
|---|---|
| ``stand`` | where the box stands: the weights, the corners and distances, staying put |
| ``lines`` | where a line leaves and meets, the bracket, the end that fits, what it keeps off |
| ``travel`` | pace and way: how long it takes to the next place, and what is seen meanwhile |
| ``forms`` | full or small, when it may shrink, the bars that follow the voice |
| ``referred`` | secondary targets and their three kinds, where labels stand, what is dimmed |
| ``settings`` | every spread of these units |
| ``notes`` | the answer box: how high it is, when it folds, and the button that reads Save |
| ``offers`` | answers a step offers to its question: where, what a click does, the pencil |
| ``selecting`` | a question that asks to select nodes: which, how many, their letters |

Nothing here knows a store, a tool or a sequence; the options (``graphkit_core.options``) know
nothing of the speaking box.
"""
