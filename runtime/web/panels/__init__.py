"""Panels of the web view, in menu order. Each module has NAME, data(store, query) -> dict and
ACTIONS {action: fn(store, body) -> dict}. To add a panel: write its module, list it here, add its texts to
the frontend's texts (web/src/lib/i18n.ts) and its view (web/src/views/); the server needs no change."""

from web.panels import (capture, files, graph, memory, notes, offline, overview, plans, review, search, sessions, settings, sync,
                        tasks, trash, usage)

MODULES = (overview, plans, tasks, notes, capture, review, search, sessions, sync, usage, files, memory, graph, trash, settings, offline)
PANELS = {m.NAME: m for m in MODULES}
