"""What a person can choose while something is found out (no Qt; unit 8 of the live reviews).

| Module | Holds |
|---|---|
| ``rounds`` | ``Spread``: one thing with its options; ``Choices``: what is picked, in rounds |
| ``fold`` | where a fold-out stands beside what it belongs to (``fold.fold``) |
| ``showing`` | "Show me" and "Compare": what is shown, in which order and for how long |
| ``entries`` | the kinds of entry the options can hold; settings and offered answers are built |

Nothing here knows the speaking box.
"""

from graphkit_core.options.rounds import AT_ONCE, SETTLED, Choices, Spread

__all__ = ["AT_ONCE", "SETTLED", "Choices", "Spread"]
