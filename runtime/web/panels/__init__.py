"""Panels of the web view, in menu order. Each module has NAME, data(store, query) -> dict and
ACTIONS {action: fn(store, body) -> dict}. To add a panel: write its module, list it here, add its texts to
static/i18n.json and its view to static/app.js; the server needs no change."""

from web.panels import files, memory, overview, review, search, sessions, tasks, usage

MODULES = (overview, tasks, review, search, sessions, usage, files, memory)
PANELS = {m.NAME: m for m in MODULES}
