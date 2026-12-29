"""What the phone may ask of this computer. An order is a text (JSON) signed by the key of a device; only a device that was approved here
with a code (devices/codes.py) counts, whatever the server says. {id, machine, since, at, kind, ...};
since: journal.Journal.since of that computer, so an order runs once for ever:

  send    {session, text, files?, model, effort, mode, new?: {agent, cwd}, now?}   a message; while the agent works it waits in line (now: it gets it while it works)
  now     {session, order}               a waiting one goes to the agent while it works
  goOn    {session, orders}              what waits since a stop goes on: these messages
  unsend  {session, order}               takes a waiting one out again
  answer  {session, ask, option?, answers?, message?}
  stop    {session}
  look    {agent, cwd, what?}            the sessions made there in the terminal; what "commands": what can be written after "/", "servers": its MCP servers, "limits": what is used of the subscription
  open    {session, agent, cwd, native}  goes on with one of them
  again   {session, turn}               the last message once more; an agent that says nothing is ended first
  routine {text (its key), routine}       a routine is switched on, or is another one now (routines.py)
  routineOff {text, gone?}               off; gone: forgotten
  routineNow {text, routine}             begins now, once
  name    {session, title}              its name; "": found by itself again
  forget  {session}                      off the list; the agent keeps its own copy"""

import json
import time
from pathlib import Path

from agent.journal import ID
from core.fsUtil import wellFormed
from devices import codes, p256

LIFE = 7 * 86400  # an order that waited longer is not done any more (journal.KEEP_DONE is longer: none is done twice)
AHEAD = 86400  # a phone whose clock is wrong


class Refused(Exception):
    """code: for the page (web/src/features/agent/texts.ts)."""


def check(brain: Path, machine: str, since: str, sent, now: float | None = None, conn: dict | None = None) -> tuple[dict, str]:
    """(the order and with it the device, the device's name). Refused: not signed by an approved device, for another computer, too old."""
    now = now or time.time()
    if not isinstance(sent, dict) or not all(isinstance(sent.get(k), str) for k in ("device", "order", "sig")):
        raise Refused("badInput")
    device = codes.approved(brain, now, conn).get(sent["device"])
    if not device:
        raise Refused("notApproved")
    if not p256.verify(device["pub"], f"brain-agent|{sent['order']}".encode(), sent["sig"]):
        raise Refused("notApproved")
    try:
        order = wellFormed(json.loads(sent["order"]))
    except (ValueError, RecursionError):
        order = None
    if not isinstance(order, dict) or order.get("machine") != machine or not isinstance(order.get("id"), str) or not ID.fullmatch(order["id"]) \
            or not isinstance(order.get("at"), int) or "session" in order and not (isinstance(order["session"], str) and ID.fullmatch(order["session"])):
        raise Refused("badInput")
    if order.get("since") != since or not -LIFE < order["at"] - now < AHEAD:
        raise Refused("tooOld")
    if now - device.get("used", 0) > 3600:
        used = sent["device"]
        codes.save(brain, lambda c: c["approved"].get(used, {}).update(used=int(now)))
    return {**order, "device": sent["device"]}, device["name"]
