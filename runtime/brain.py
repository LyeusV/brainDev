"""brain CLI.

From brainDev:
  python runtime/brain.py init <dir>     create a new brain from template/, then deploy
  python runtime/brain.py deploy <dir> [--check] [--trial [F] [--keep]]
                                     back up the brain, then update its runtime code and agent files
From a brain (python <brain>/.brain/brain.py ...), or from brainDev with --brain <dir>:
  link [<project>] [--name N] [--agents A]  use the brain in a project folder (default: current folder, all agents)
  unlink [<project>] [--trash|--archive]  undo link; the brain's projects/<p>/ stays, or goes to trash/ or archive/
                                     (<project>: the folder, or the project name when it is unlinked already)
  links                              list linked folders
  path on|off|status                 put <brain>/.brain on the user PATH, so `brain ...` works anywhere (in new terminals)
  capture [<url|file|text>] [--note N] [--ask]  put it into inbox/ (no value: clipboard; --ask: the window)
  hotkey on|off|status [--key K]     Ctrl+Alt+B opens the capture window (Windows, background listener)
  update [--check] [--to <version>]  install the newest GitHub release, or that one
  rollback [--list] [--from NAME] [--all]  put back system files from a backup (notes stay; --all: whole brain)
  search <words> [--limit N] [--folder F] [--private] [--json]
                                     ranked search of the notes (BM25, English stemming; private/ only with --private)
  related [<note>...] [--all] [--preview] [--remove]
                                     ## Related block: links to notes about the same things (also after each session)
  moc <folder> [--preview]           ## Contents block in the folder's hub note (<folder>/<name>.md)
  task add <title> [--project P] [--due D] [--doneWhen W] | task list [--all] [--status S] [--project P]
       | task done <task> [--proof P] | task move <task> <status> | task show <task>
                                     task notes (status, due, doneWhen proof); small todos stay checkboxes
  undo [<session>] [--apply] [--diff] [--force] | undo --list
                                     preview (default) or undo one agent session's changes in the brain
  recall on|off|status               each message: up to 3 fitting notes for the agent (this machine; default on)
  status                             a few lines: version, health, today's plan and tasks, inbox, sync
  doctor [--fix] [--all] [--json]    check the brain's health; --fix repairs what is safe
  doctor --tokenReport [--days N] [--json]  tokens brain adds to sessions, feature by feature (+ real use from logs)
  cards [--preview]                  move due session cards to diary/ (+ Open -> threads, Decision -> project note)
  trash <path>... | trash empty      move notes to trash/ (kept until empty)
  restore [<path>]                   list the trash or put a path back (never overwrites)
  web [--port N] [--readOnly] [--noBrowser] | web --status | web --stop | web --server [--host H]
                                     web view: notes, tasks, capture, search, sync ... (local: this computer only;
                                     --server: behind Cloudflare Access, brainDev README, server section)
  feature list | on <name> | off <name>   everything that goes on and off
  connect <https address> [--name N] | connect status | connect off
                                     this computer and your page on a server (Cloudflare service token)
  device add | list | remove <name>  phones that may give this computer's agents work (a code, once)
  sessions [<word>...] [--json]      the sessions of Claude Code, Codex and Antigravity in one list; Enter opens one
  agent status | folder              this computer's agents on the web page: folders they may work in
  notify after <minutes> | test | status   when an agent's work is worth a notification
  setup                              write this machine's agent hook files (after copying or cloning a brain)
  sync [now] | init <remote> | on | off | status [--json] | mode live|interval|manual | interval <min>
       | service on|off|status | drive set <remote:folder>|off|test|now|check|status
                                     optional git sync with a private repo (+ Drive copy); off by default

Notes and memory are never touched by deploy.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

if sys.version_info < (3, 10):  # before the imports below, which an older Python cannot read
    sys.exit("error: brain needs Python 3.10 or newer; this is " + sys.version.split()[0])
sys.path.insert(0, str(Path(__file__).resolve().parent))  # runtime folder; also under python -I


def again(*runtime: str) -> int:
    """This command once more in a new process: the files it was loaded from are another version's now."""
    return subprocess.run([sys.executable, *(runtime or (__file__, *sys.argv[1:]))], stdout=sys.stderr if runtime else None).returncode


def finishRollback() -> None:
    """A `rollback --all` was cut short. The copy it made of the brain before has a complete runtime and finishes it."""
    brain = Path(__file__).resolve().parent.parent
    try:
        plan = json.loads((brain / ".btRollback.tmp" / "plan.json").read_text(encoding="utf-8"))  # core/paths.py: ROLLING
        runtime = Path(plan["before"]) / ".brain" / "brain.py"
    except (OSError, ValueError, KeyError, TypeError):
        return
    if Path(__file__).resolve().parent.name == ".brain" and runtime.is_file():  # else main() does it with these files
        code = again("-B", str(runtime), "rollback", "--brain", str(brain))
        sys.exit(code if code or sys.argv[1:2] == ["rollback"] else again())


def incomplete(error: Exception) -> None:
    """The program files around this one do not fit together: an update was killed, or one is missing. brain update and brain
    rollback still work: they run with the files of the newest backup, which are complete (install/swap.py)."""
    brain = Path(__file__).resolve().parent.parent
    text = (f"error: brain's program files in {brain / '.brain'} are not complete ({type(error).__name__}: {error}). "
            "Your notes are not touched.\n")
    try:
        from install import update  # noqa: PLC0415
        runtime = next(r for b in update.backups(brain) if (r := b / ".brain" / "brain.py").is_file())
    except Exception:
        sys.exit(text + "Repair: unpack the newest release (github.com/LyeusV/brainDev/releases) and run in its folder: "
                 f"python runtime/brain.py deploy \"{brain}\"")
    if sys.argv[1:2] not in (["update"], ["rollback"]):
        sys.exit(text + "Repair: brain update --force   (without internet: brain rollback)")
    args = [] if "--brain" in sys.argv else ["--brain", str(brain)]
    sys.exit(subprocess.run([sys.executable, "-B", str(runtime), *sys.argv[1:], *args]).returncode)


finishRollback()
try:
    from capture import capture, hotkey
    from clients import agents, link as links
    from core import features, fsUtil, lock, paths, pythonCheck
    from doctor import doctor, tokenReport
    from install import deploy, init, obsidian, pathSetup, rollback, update
    from memory import cards
    from trash import trash
    from search import cli as searchCli
    from links import cli as linksCli
    from tasks import cli as taskCli
    from undo import cli as undoCli
    from sync import cli as syncCli
    from web import control as web
    if paths.DEPLOYED and update.unfinished(paths.ROOT):  # they load, but a command could still fail or do harm half way
        raise RuntimeError("an update or a rollback runs right now or was cut short")
except Exception as e:  # not only ImportError: any two versions can meet
    if Path(__file__).resolve().parent.name != ".brain":
        raise  # brainDev
    incomplete(e)

DEPLOYED = paths.DEPLOYED  # running from a brain, not from brainDev
DEV_ROOT = paths.ROOT
RUNTIME_DIR = paths.RUNTIME_DIR


def resolveBrain(arg: Path | None) -> Path:
    brain = arg.resolve() if arg else (paths.ROOT if DEPLOYED else None)
    if brain is None:
        sys.exit("error: give --brain <dir> (or run from <brain>/.brain/brain.py).")
    if not paths.isBrain(brain):
        sys.exit(f"error: {brain} is not a brain.")
    return brain


def main() -> None:
    for stream in (sys.stdout, sys.stderr):  # a pipe (an agent reads one) may have a code page without some letters
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="brain", description="brain CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", help="create a new brain")
    p.add_argument("dir", type=Path, help="brain folder")
    p = sub.add_parser("deploy", help="update runtime of a brain (backs it up first)")
    p.add_argument("dir", type=Path, help="brain folder")
    p.add_argument("--check", action="store_true", help="only show the version and what would change")
    p.add_argument("--trial", nargs="?", const="", metavar="FOLDER",
                   help="deploy into a copy (default: testBrain next to the brain), check it, delete it")
    p.add_argument("--keep", action="store_true", help="with --trial: keep the copy for manual tests")
    p = sub.add_parser("rollback", help="put back the system files of the last backup")
    p.add_argument("--list", action="store_true", help="list backups")
    p.add_argument("--from", dest="name", help="backup name from --list (default: newest)")
    p.add_argument("--all", dest="whole", action="store_true",
                   help="put back the whole brain, notes too (the current state is backed up first)")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("trash", help="move notes to trash/ (never deleted); 'trash empty' deletes for good")
    p.add_argument("paths", nargs="+", help="note files or folders, or the word empty")
    p.add_argument("--yes", action="store_true", help="with empty: do not ask")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("delete", help="delete a whole brain and everything it wrote on this computer (asks for its name)")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("restore", help="list the trash, or put a trashed path back")
    p.add_argument("path", nargs="?", help="path as listed (stamp/old path) or the old path")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("search", allow_abbrev=False,  # Claude asks before "--private" (clients/agents.py): "--priv" would pass by
                       help="ranked search of the notes (private/ only with --private)")
    p.add_argument("words", nargs="*", help="words; \"a phrase\" in double quotes")
    p.add_argument("--reindex", action="store_true", help="only bring the index up to date (no search)")
    p.add_argument("--limit", type=int, default=10, help="most hits (default 10)")
    p.add_argument("--folder", help="only these top folders, comma list (e.g. projects,knowledge)")
    p.add_argument("--private", action="store_true", help="also private/ (for the user; agents never)")
    p.add_argument("--json", dest="asJson", action="store_true", help="hits as JSON")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("task", help="task notes: add, list, done (with proof), move, show")
    p.add_argument("action", choices=["add", "list", "done", "move", "show"])
    p.add_argument("values", nargs="*", help="add: the title; done/move/show: the task (name, path, part of title); "
                   "move: then the status")
    p.add_argument("--project", help="add: put it in projects/<P>/ ; list: only this project")
    p.add_argument("--due", help="add: YYYY-MM-DD")
    p.add_argument("--doneWhen", help="add: what must be true to close it (then done needs --proof)")
    p.add_argument("--owner", help="add: who does it")
    p.add_argument("--status", help="add: start status (default inbox); list: only this status")
    p.add_argument("--proof", help="done: what shows it is done (commit, file, link, test)")
    p.add_argument("--all", dest="everything", action="store_true", help="list: also done and cancelled")
    p.add_argument("--json", dest="asJson", action="store_true", help="list: JSON")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("undo", help="preview (default) or undo one agent session's changes in the brain")
    p.add_argument("session", nargs="?", help="session from --list, or its 8-character id (default: the newest)")
    p.add_argument("--list", dest="listAll", action="store_true", help="recorded sessions, newest first")
    p.add_argument("--apply", dest="doIt", action="store_true", help="undo it (the session's versions go to trash/)")
    p.add_argument("--diff", action="store_true", help="with the preview: the lines that would change")
    p.add_argument("--force", action="store_true", help="also files somebody else changed later or may have changed")
    p.add_argument("--tidy", action="store_true", help=argparse.SUPPRESS)  # internal: the background part of recording
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("related", help="## Related block: links to notes about the same things")
    p.add_argument("notes", nargs="*", help="note files (default with --all: every note)")
    p.add_argument("--all", dest="everything", action="store_true", help="every note in projects, knowledge, "
                   "resources, areas, plans, diary")
    p.add_argument("--preview", action="store_true", help="only show what would change")
    p.add_argument("--remove", action="store_true", help="take every block brain wrote out of the notes")
    p.add_argument("--after", action="store_true", help=argparse.SUPPRESS)  # the pass after a session (internal)
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("moc", help="## Contents block (list of the folder's notes) in the folder's hub note")
    p.add_argument("folder", help="folder, e.g. projects/shop")
    p.add_argument("--preview", action="store_true", help="only show what would change")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("recall", help="each message: up to 3 fitting notes for the agent (default on)")
    p.add_argument("action", choices=["on", "off", "status"])
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("doctor", help="check the brain's health; --fix repairs what is safe")
    p.add_argument("--fix", action="store_true", help="repair safe problems")
    p.add_argument("--all", dest="showAll", action="store_true", help="list every item (info too), not only the first 5")
    p.add_argument("--json", dest="asJson", action="store_true", help="all items as JSON")
    p.add_argument("--tokenReport", action="store_true",
                   help="tokens brain adds to agent sessions, feature by feature (estimate + Claude session logs)")
    p.add_argument("--days", type=int, help=f"with --tokenReport: session logs of the last N days (default {tokenReport.DAYS})")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("cards", help="move due session cards out of lastSessions/ (diary, threads, projects)")
    p.add_argument("--preview", action="store_true", help="only show what would move where; write nothing")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("update", help="check for a new version and deploy it")
    p.add_argument("--check", action="store_true", help="only check and show what would change")
    p.add_argument("--force", action="store_true", help="deploy even if the version is the same")
    p.add_argument("--to", metavar="VERSION", help="this release instead of the newest (never older than the installed one)")
    p.add_argument("--notice", choices=["on", "off"], help="the new-version line in new sessions and on the page")
    p.add_argument("--look", action="store_true", help=argparse.SUPPRESS)  # a session start whose look took too long
    p.add_argument("--brain", type=Path, help="brain folder")
    for name, helpText in [("link", "use the brain in a project folder"), ("unlink", "undo link")]:
        p = sub.add_parser(name, help=helpText)
        p.add_argument("project", type=Path, nargs="?", default=Path.cwd(),
                       help="project folder" + (", or the project's name in the brain" if name == "unlink" else ""))
        p.add_argument("--brain", type=Path, help="brain folder")
        if name == "unlink":
            where = p.add_mutually_exclusive_group()
            where.add_argument("--trash", action="store_const", const="trash", dest="move",
                               help="also move the brain's projects/<p>/ to trash/")
            where.add_argument("--archive", action="store_const", const="archive", dest="move",
                               help="also move the brain's projects/<p>/ to archive/")
        if name == "link":
            p.add_argument("--name", help="project name in the brain (default: folder name)")
            p.add_argument("--agents", default=",".join(agents.AGENTS),
                           help="comma list: claude,codex,antigravity (default: all)")
    p = sub.add_parser("links", help="list linked folders")
    p.add_argument("--brain", type=Path, help="only the folders linked to this brain")
    p = sub.add_parser("path", help="put the brain command on the user PATH (Windows)")
    p.add_argument("action", choices=["on", "off", "status"])
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("capture", help="put a link, file or text into inbox/ (default: clipboard)")
    p.add_argument("value", nargs="?", help="url, file path or text")
    p.add_argument("--note", "--why", dest="note", default="", help="one line: why you keep it")
    p.add_argument("--ask", action="store_true", help="the capture window: sources, note, Enter saves, Esc closes")
    p.add_argument("--yes", action="store_true", help="capture files over 20 MB")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("hotkey", help="Ctrl+Alt+B opens the capture window (Windows)")
    p.add_argument("action", choices=["on", "off", "status", "run"], help="run: the listener itself (internal)")
    p.add_argument("--key", default=hotkey.DEFAULT_KEY, help="e.g. ctrl+alt+b")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("web", help="local web view of the brain (this computer only)")
    p.add_argument("--port", type=int, help="port (default: first free of 7373-7393)")
    p.add_argument("--readOnly", action="store_true", help="no writes from the page")
    p.add_argument("--noBrowser", action="store_true", help="do not open the browser; print the one-time link")
    p.add_argument("--status", action="store_true", help="is it running?")
    p.add_argument("--stop", action="store_true", help="stop the running server")
    p.add_argument("--server", action="store_true", help="server mode behind Cloudflare Access (brainDev README, server section)")
    p.add_argument("--host", help="with --server: listen address (container: 0.0.0.0)")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("feature", help="everything that goes on and off (list); on|off panel, notify, agent")
    p.add_argument("action", nargs="?", default="list", choices=["on", "off", "list"])
    p.add_argument("name", nargs="?", help="which one: brain feature list")
    p.add_argument("--brain", type=Path, help="brain folder")
    if features.there("notify") or features.there("agent"):
        p = sub.add_parser("connect", help="connect this computer to your brain's web page on a server (notifications)")
        p.add_argument("address", nargs="?", help="https address of the page | status | off")
        p.add_argument("--name", help="this computer's name on the page (default: its host name)")
        p.add_argument("--brain", type=Path, help="brain folder")
        p = sub.add_parser("device", help="which phones may give this computer's agents work")
        p.add_argument("action", nargs="?", default="list", choices=["add", "list", "remove"])
        p.add_argument("name", nargs="?", help="with remove: its name or id")
        p.add_argument("--brain", type=Path, help="brain folder")
    if features.there("notify"):
        p = sub.add_parser("notify", help="notifications: after <minutes>, test, status")
        p.add_argument("action", nargs="?", default="status", choices=["status", "after", "test", "send"])
        p.add_argument("value", nargs="?", help="with after: how many minutes of work are worth a notification")
        p.add_argument("--brain", type=Path, help="brain folder")
    if features.there("agent"):
        p = sub.add_parser("sessions", help="the sessions of all agents on this computer; the chosen one opens in its own program")
        p.add_argument("words", nargs="*", help="only those with these words in the name, the agent or the folder")
        p.add_argument("--json", action="store_true")
        p.add_argument("--brain", type=Path)
        p = sub.add_parser("agent", help="this computer's agents on the web page: status, folder [add|remove <path>]")
        p.add_argument("action", nargs="?", default="status", choices=["status", "folder", "run", "ensure"])
        p.add_argument("values", nargs="*")
        p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("title", help="the brain's name on the web page and the capture window (no name: show it)")
    p.add_argument("name", nargs="?", help="new name, e.g. \"Ali's Brain\" (\"\": the default, Brain)")
    p.add_argument("--brain", type=Path, help="brain folder")
    sub.add_parser("status", help="a few lines: version, health, plan, tasks, inbox, sync").add_argument(
        "--brain", type=Path, help="brain folder")
    sub.add_parser("setup", help="write this machine's agent hook files (after copying or cloning a brain)").add_argument(
        "--brain", type=Path, help="brain folder")
    p = sub.add_parser("sync", help="optional git sync with a private repo, and a Drive copy (off by default)")
    p.add_argument("action", nargs="?", default="now", choices=syncCli.ACTIONS)
    p.add_argument("values", nargs="*", help="remote url, mode, minutes, on|off|status, drive action ...")
    p.add_argument("--json", dest="asJson", action="store_true", help="with status / drive test / drive check: JSON")
    p.add_argument("--brain", type=Path, help="brain folder")
    args = parser.parse_args()

    here = getattr(args, "brain", None) or getattr(args, "dir", None) or (paths.ROOT if DEPLOYED else None)
    if here and paths.rollingBack(here.resolve()):
        rollback.resume(here.resolve())
        if args.command == "rollback":
            return
        if DEPLOYED and here.resolve() == paths.ROOT:
            sys.exit(again())

    if args.command == "sync":
        sys.exit(syncCli.run(resolveBrain(args.brain), args.action, args.values, args.asJson))
    if args.command == "setup":
        brain = resolveBrain(args.brain)
        try:
            written = agents.writeBrainFiles(brain)
        except OSError as e:
            sys.exit(f"error: {e.filename2 or e.filename} could not be written ({e.strerror}). Close the program that uses it, then run it again.")
        print(f"setup: {', '.join(written) if written else 'agent hook files already right for this machine'}")
        if done := obsidian.apply(brain):
            print(f"Obsidian settings: {', '.join(done)}")
        if text := pythonCheck.warning():
            print(text)
        return

    if args.command == "status":
        from doctor import status  # noqa: PLC0415
        print("\n".join(status.lines(resolveBrain(args.brain))))
        return

    if args.command == "sessions":
        from agent import sessions  # noqa: PLC0415
        sys.exit(sessions.run(resolveBrain(args.brain), args.words, args.json))
    if args.command == "feature":
        sys.exit(features.run(resolveBrain(args.brain), args.action, args.name))
    if args.command == "connect":
        from devices import connect  # noqa: PLC0415
        sys.exit(connect.run(resolveBrain(args.brain), args.address, args.name))
    if args.command == "device":
        from devices import codes  # noqa: PLC0415
        sys.exit(codes.run(resolveBrain(args.brain), args.action, args.name))
    if args.command == "agent":
        from agent import service as agentService  # noqa: PLC0415
        sys.exit(agentService.run(resolveBrain(args.brain), args.action, args.values))
    if args.command == "notify":
        from notify import cli as notifyCli  # noqa: PLC0415
        sys.exit(notifyCli.run(resolveBrain(args.brain), args.action, args.value))
    if args.command == "title":
        from core import settings  # noqa: PLC0415
        brain = resolveBrain(args.brain)
        if args.name is None:
            print(settings.title(brain) + ("" if settings.titleSet(brain) else " (not set: brain title \"<name>\")"))
            return
        try:
            print(f"title: {settings.setTitle(brain, args.name)}")
        except settings.SettingsError as e:
            sys.exit(f"error: {e}")
        return
    if args.command == "task":
        sys.exit(taskCli.run(resolveBrain(args.brain), args.action, args.values, vars(args)))
    if args.command == "undo" and args.tidy:
        from undo import journal  # noqa: PLC0415
        journal.tidy(resolveBrain(args.brain))
        return
    if args.command == "undo":
        sys.exit(undoCli.run(resolveBrain(args.brain), args.session, args.doIt, args.force, args.listAll, args.diff))
    if args.command == "related":
        sys.exit(linksCli.related(resolveBrain(args.brain), args.notes, args.everything, args.preview, args.remove,
                                  args.after))
    if args.command == "moc":
        sys.exit(linksCli.moc(resolveBrain(args.brain), args.folder, args.preview))
    if args.command == "recall":
        sys.exit(searchCli.recallCommand(args.action))
    if args.command == "search" and args.reindex:
        sys.exit(searchCli.reindex(resolveBrain(args.brain)))
    if args.command == "search" and not args.words:
        sys.exit("error: give words to search for")
    if args.command == "search":
        sys.exit(searchCli.run(resolveBrain(args.brain), " ".join(args.words), max(1, args.limit), args.private,
                               args.asJson, args.folder))
    if args.command == "web":
        sys.exit(web.run(resolveBrain(args.brain), args.port, args.readOnly, not args.noBrowser, args.status, args.stop,
                         args.server, args.host))

    if args.command == "trash":
        brain = resolveBrain(args.brain)
        trash.empty(brain, args.yes) if args.paths == ["empty"] else trash.move(brain, args.paths)
        return
    if args.command == "delete":
        from install import remove  # noqa: PLC0415
        remove.run(resolveBrain(args.brain))
        return
    if args.command == "restore":
        trash.restore(resolveBrain(args.brain), args.path)
        return
    if args.command == "doctor" and args.tokenReport:
        if args.days is not None and args.days < 1:
            sys.exit("error: --days must be 1 or more.")
        if args.fix or args.showAll:
            print("note: --fix and --all are not used with --tokenReport", file=sys.stderr)
        sys.exit(tokenReport.run(resolveBrain(args.brain), args.days or tokenReport.DAYS, args.asJson))
    if args.command == "doctor" and args.days is not None:
        print("note: --days is used only with --tokenReport", file=sys.stderr)
    if args.command == "doctor":
        sys.exit(doctor.run(resolveBrain(args.brain), args.fix, args.showAll, args.asJson))
    if args.command == "cards":
        cards.run(resolveBrain(args.brain), args.preview)
        return
    if args.command == "rollback":
        rollback.rollback(resolveBrain(args.brain), args.name, args.list, args.whole)
        return
    if args.command == "update" and args.look:
        update.look()
        return
    if args.command == "update":
        update.run(resolveBrain(args.brain), args.check, args.force, args.notice, args.to)
        return
    if args.command == "capture":
        capture.run(resolveBrain(args.brain), args.value, args.note, args.ask, args.yes)
        return
    if args.command == "hotkey":
        hotkey.run(args.action, resolveBrain(args.brain), args.key)
        return
    if args.command == "links":
        links.listLinks(resolveBrain(args.brain) if args.brain else None)
        return
    if args.command == "path":
        pathSetup.run(args.action, resolveBrain(args.brain) / RUNTIME_DIR)
        return
    if args.command in ("link", "unlink"):
        brain = resolveBrain(args.brain)
        project = args.project.resolve()
        move = getattr(args, "move", None)
        folders = [project]
        if args.command == "unlink" and str(project) not in links.loadLinks():  # a project's name in the brain
            folders = links.named(brain, str(args.project)) or folders
            if len(folders) > 1 and not move:
                sys.exit(f"error: {len(folders)} folders are linked as {args.project}, name one: {', '.join(map(str, folders))}")
        if folders == [project] and not project.is_dir():
            if move:  # unlinked already
                links.moveProject(brain, str(args.project), move)
                return
            sys.exit(f"error: {project} is not a folder.")
        if any(p == brain or brain in p.parents for p in folders):
            sys.exit("error: the brain itself needs no link.")
        if args.command == "link" and (why := links.refused(project, brain)):
            sys.exit(f"error: will not link {project}: {why}.")
        if args.command == "link":
            chosen = [a.strip() for a in args.agents.split(",") if a.strip()]
            bad = [a for a in chosen if a not in agents.AGENTS]
            if bad:
                sys.exit(f"error: unknown agent {', '.join(bad)}; use {', '.join(agents.AGENTS)}")
        try:
            if args.command == "link":
                links.link(project, brain, args.name, chosen)
            else:
                entry = links.loadLinks().get(str(folders[0]), {})
                name = entry.get("name") if isinstance(entry.get("name"), str) else project.name
                for folder in folders:
                    links.unlink(folder, brain)
                if move:
                    links.moveProject(brain, name, move)
        except fsUtil.WriteRefused as e:  # e.g. a settings file that is a symlink (dotfiles)
            sys.exit(f"error: {e}")
        return

    if DEPLOYED:
        sys.exit("error: init and deploy run from brainDev (python runtime/brain.py ...).")
    target = args.dir.resolve()
    if target == DEV_ROOT or DEV_ROOT in target.parents:
        sys.exit("error: target must be outside brainDev.")
    if args.command == "init":
        init.init(target)
    elif args.trial is not None:
        deploy.trial(target.resolve(), Path(args.trial) if args.trial else None, args.keep)
    else:
        deploy.deploy(target, check=args.check)


def guarded() -> None:
    """A file that is held, read-only or not UTF-8, and a question nobody can answer: one line, no traceback."""
    try:
        main()
    except EOFError:
        sys.exit("error: this asks a question and there is no terminal to answer in; nothing more was done.")
    except UnicodeDecodeError:
        sys.exit("error: a note is not UTF-8; `brain doctor` names it, `brain doctor --fix` repairs it.")
    except trash.TrashError as e:
        sys.exit(f"error: {e}")
    except lock.Busy:
        sys.exit("error: another program of brain is writing at this moment; run it again.")
    except PermissionError as e:
        sys.exit(f"error: {e.filename2 or e.filename}: {e.strerror}. Read-only, or open in another program: close that, then run it again.")


if __name__ == "__main__":
    guarded()
