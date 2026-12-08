import argparse
import json
from pathlib import Path
import sys

from .agents import FactoryError
from .core import Factory, ROOT, git, lock


def parser():
    p = argparse.ArgumentParser(description="Multi-repo AI product factory powered by Codex and Claude Code")
    p.add_argument("--state-dir", default=str(ROOT / ".factory"), help="Registry and run artifacts; outside target repos")
    sub = p.add_subparsers(dest="command", required=True)
    reg = sub.add_parser("register", help="Register a work repo without changing its files")
    reg.add_argument("name")
    reg.add_argument("path")
    reg.add_argument("--check", action="append", required=True, help="Required command; repeat for multiple checks")
    reg.add_argument("--setup", action="append", default=[], help="Worktree setup command, e.g. npm ci; repeatable")
    reg.add_argument("--eval", action="append", default=[], help="Behavior eval command; repeatable")
    sub.add_parser("repos", help="List registered repos")
    cfg = sub.add_parser("providers", help="Set stage providers")
    for stage in ("planner", "builder", "reviewer"):
        cfg.add_argument("--" + stage, choices=["codex", "claude"])
    doc = sub.add_parser("doctor", help="Check CLI availability and run checks on existing checkouts")
    doc.add_argument("--repos", nargs="+")
    run = sub.add_parser("run", help="Execute one ticket across selected repos")
    run.add_argument("--ticket", required=True, type=Path)
    run.add_argument("--repos", required=True, nargs="+")
    show = sub.add_parser("show", help="Print a run's report")
    show.add_argument("run_id")
    cleanup = sub.add_parser("cleanup", help="Remove clean run worktrees, retaining branches and evidence")
    cleanup.add_argument("run_id")
    sub.add_parser("runs", help="List runs and statuses")
    merge = sub.add_parser("merge", help="Approve, recheck combined changes and merge locally")
    merge.add_argument("run_id")
    merge.add_argument("--accept-risk", action="store_true", help="Acknowledge escalations after reviewing the diff")
    demo = sub.add_parser("demo", help="Create and register a disposable example repo")
    demo.add_argument("--path", type=Path, default=ROOT / ".factory" / "demo-target")
    return p


def main():
    p = parser()
    args = p.parse_args()
    f = Factory(args.state_dir, progress=lambda message: print(message, file=sys.stderr, flush=True))
    try:
        with lock(f.state):
            if args.command == "register":
                print(json.dumps(f.register(args.name, args.path, args.check, args.eval, args.setup), indent=2))
            elif args.command == "repos":
                print(json.dumps(f.config()["repos"], indent=2))
            elif args.command == "providers":
                config = f.config()
                for stage in ("planner", "builder", "reviewer"):
                    if getattr(args, stage):
                        config[stage] = getattr(args, stage)
                from .core import write
                write(f.config_path, config)
                print(json.dumps({s: config[s] for s in ("planner", "builder", "reviewer")}, indent=2))
            elif args.command == "doctor":
                result = f.doctor(args.repos)
                print(json.dumps(result, indent=2))
                config = f.config()
                if any(c["exit_code"] for c in result["checks"]) or any(not result["providers"][config[s]] for s in ("planner", "builder", "reviewer")):
                    return sys.exit(1)
            elif args.command == "run":
                result = f.run(args.ticket.read_text(), args.repos)
                print(json.dumps({"id": result["id"], "status": result["status"],
                                  "error": result.get("error"),
                                  "report": str(f.state / "runs" / result["id"] / "report.md")}, indent=2))
                if result["status"] != "awaiting_approval":
                    return sys.exit(1)
            elif args.command == "show":
                run = f.load_run(args.run_id)
                print((f.state / "runs" / run["id"] / "report.md").read_text())
            elif args.command == "cleanup":
                result = f.cleanup(args.run_id)
                print(f"Cleaned worktrees for {result['id']}; branches and evidence retained")
            elif args.command == "runs":
                for path in sorted((f.state / "runs").glob("*/run.json")):
                    from .core import read
                    run = read(path)
                    print(f"{run['id']}  {run['status']}  {', '.join(run['repos'])}")
            elif args.command == "merge":
                result = f.merge(args.run_id, args.accept_risk)
                print(json.dumps({"id": result["id"], "status": result["status"]}, indent=2))
            elif args.command == "demo":
                import shutil
                path = args.path.resolve()
                if path.exists():
                    raise FactoryError("Demo path already exists; choose a fresh --path")
                if path == f.state or path in f.state.parents or f.state in path.parents:
                    # Keep the demo outside runtime state, as required for every registered target.
                    if args.path == ROOT / ".factory" / "demo-target":
                        path = f.state.parent / (f.state.name + "-demo")
                    else:
                        raise FactoryError("Demo target must be outside state directory")
                if path.exists():
                    raise FactoryError(f"Demo path already exists: {path}")
                shutil.copytree(ROOT / "examples" / "support-agent", path)
                git(path, "init", "-b", "main")
                git(path, "add", ".")
                git(path, "-c", "user.name=AI Product Factory", "-c", "user.email=factory@localhost",
                    "commit", "-m", "Initialize support agent example")
                f.register("demo", path, ["{python} -m unittest discover -s tests -v"],
                           ["{python} {factory_root}/evaluations/support_agent.py"])
                print(f"Demo ready: {path}\nRun: python -m factory run --repos demo --ticket examples/tenant-safe-ticket.md")
    except (FactoryError, OSError, ValueError, KeyError) as exc:
        print(f"factory: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
