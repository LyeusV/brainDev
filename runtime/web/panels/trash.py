"""Trash: what was moved to trash/ (the page's deletes, `brain trash`, undo's copies). Put a file back, or delete it
for good: one file or everything, each only with confirm: true from the page after the user said yes (K17: deleting
for good is the user's own act, only here). private/ entries follow the store (hidden when it hides private/)."""

from core import names
from tasks import planItems
from trash import trash
from web.panels.base import PanelError

NAME = "trash"
LOCK = "notes"


def data(store, query: dict) -> dict:
    items = [e for e in trash.entries(store.brain) if not store.hiddenRel(e["path"])]
    return {"items": items, "count": len(items), "size": sum(e["size"] for e in items)}


def refusal(e: trash.TrashError) -> PanelError:
    return PanelError({"notFound": 404, "exists": 409}.get(e.code, 403),
                      {"notFound": "notFound", "exists": "exists"}.get(e.code, "notAllowed"))


def ident(store, body: dict) -> str:
    value = body.get("id")
    if not isinstance(value, str):
        raise PanelError(400, "badInput")
    if store.hiddenRel(value.partition("/")[2]):
        raise PanelError(403, "notAllowed")
    return value


def restore(store, body: dict) -> dict:
    from core import lock  # noqa: PLC0415
    value = ident(store, body)
    try:
        with lock.held(store.brain, LOCK), lock.held(store.brain, "plans"):  # plans: a plan item goes back into its day
            rel = value.partition("/")[2]
            item = planItems.TRASHED.match(rel)
            store.journal([names.dayRel("plans", item.group(1)) if item else rel])  # brain undo can take it back
            rel = trash.restoreOne(store.brain, value)
    except trash.TrashError as e:
        raise refusal(e) from None
    return {**data(store, {}), "restored": rel}


def deleteForever(store, body: dict) -> dict:
    if body.get("confirm") is not True:
        raise PanelError(400, "needConfirm")
    from core import lock  # noqa: PLC0415
    value = ident(store, body)
    try:
        with lock.held(store.brain, LOCK):
            trash.deleteOne(store.brain, value)
    except trash.TrashError as e:
        raise refusal(e) from None
    return data(store, {})


def emptyAll(store, body: dict) -> dict:
    """Delete every shown trashed file for good; count must be what the page showed (nothing new goes unseen)."""
    shown = data(store, {})
    if body.get("confirm") is not True or body.get("count") != shown["count"]:
        raise PanelError(409 if body.get("confirm") is True else 400,
                         "changedMeanwhile" if body.get("confirm") is True else "needConfirm")
    from core import lock  # noqa: PLC0415
    with lock.held(store.brain, LOCK):
        for e in shown["items"]:
            try:
                trash.deleteOne(store.brain, e["id"])
            except trash.TrashError:
                pass
    return data(store, {})


ACTIONS = {"restore": restore, "deleteForever": deleteForever, "emptyAll": emptyAll}
