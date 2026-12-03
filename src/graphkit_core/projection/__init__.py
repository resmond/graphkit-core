"""Projections (proposal B, step B3): the core describes its panels as data, hosts draw them.

A host (the VS Code extension today, qt-graphkit-app later) asks for a panel's tree with
``describe.tree`` and draws each ``Node`` as it comes: label, description, icon, tooltip,
decoration, the file a click opens and the actions on offer. It knows nothing of work items or
materials. What the person does comes back as events (``events.select``, ``events.action``),
and the core decides what each means.

- ``tree``: the node and action types, as plain data.
- ``session``: the state the projections share (its version number, the target work item).
- ``work_items``: the Work Items panel: work items, their charter, iterations and materials.

This package knows the stores, not the transport: ``graphkit_core.sidecar`` registers the
methods on the editor link.
"""
