import argparse
import asyncio
import getpass
import json
from sqlalchemy import delete, select
from backend.db import db_session
from backend.models import Session, User
from backend.api.auth import passwords


def main():
    parser = argparse.ArgumentParser(description="SignalDesk management CLI")
    commands = parser.add_subparsers(dest="command", required=True)
    user = commands.add_parser("user").add_subparsers(dest="user_command", required=True)
    create = user.add_parser("create")
    create.add_argument("--username")
    create.add_argument("--role", choices=["admin", "editor", "viewer"], default="editor")
    bind = user.add_parser("bind-feishu")
    bind.add_argument("--username", required=True)
    bind.add_argument("--open-id", required=True)
    bind.add_argument("--tenant-key", required=True)
    set_password = user.add_parser("set-password")
    set_password.add_argument("--username", required=True)
    commands.add_parser("registration-key-hash", help="Read a registration key without echoing it and print its Argon2 hash")
    collect = commands.add_parser("collect")
    collect.add_argument("--source", required=True)
    commands.add_parser("seed")
    commands.add_parser("pipeline-config", help="Show effective pipeline configuration with secrets redacted")
    stage = commands.add_parser("stage", help="Debug a stage independently without starting collection or scheduling").add_subparsers(dest="stage_command", required=True)
    stage_run = stage.add_parser("run")
    stage_run.add_argument("stage", choices=["ppt", "narration", "export", "video"])
    stage_run.add_argument("--input", required=True, help="Clearly labeled plan/report or video input JSON")
    stage_run.add_argument("--out", required=True)
    stage_run.add_argument("--plugin", default="builtin")
    stage_run.add_argument("--variant", choices=["60s", "90s", "5min"], default="90s")
    stage_run.add_argument("--outputs", default="scripts,subtitles")
    stage_run.add_argument("--prompt-file")
    stage_run.add_argument("--audio")
    stage_run.add_argument("--live", action="store_true", help="Explicitly allow calls to the selected external model within the existing budget")
    reassess = commands.add_parser("selection-reassess", help="Reassess story metadata only, without collection, inference, or notifications")
    reassess.add_argument("--dry-run", action="store_true")
    reassess.add_argument("--batch-size", type=int, default=100)
    reassess.add_argument("--limit", type=int)
    reassess.add_argument("--after", default="")
    commands.add_parser("tags-seed", help="Initialize missing tags without overwriting manual edits")
    backfill = commands.add_parser("tags-backfill", help="Backfill tags from existing content without inference or notifications")
    backfill.add_argument("--dry-run", action="store_true")
    backfill.add_argument("--batch-size", type=int, default=100)
    backfill.add_argument("--limit", type=int)
    backfill.add_argument("--after", default="")
    backfill.add_argument("--reclassify", action="store_true", help="Reclassify existing tags (also changes attribution of historical feedback)")
    args = parser.parse_args()
    if args.command == "user":
        if args.user_command == "create":
            username = args.username or input("Username:").strip()
            if not username or len(username) > 100:
                parser.error("Username must contain 1–100 characters")
            password = getpass.getpass("Password (at least 12 characters):")
            if len(password) < 12:
                parser.error("Password must contain at least 12 characters")
            if password != getpass.getpass("Confirm password:"):
                parser.error("The passwords do not match")
            with db_session() as session:
                if session.scalar(select(User).where(User.username == username)):
                    parser.error("Username already exists")
                session.add(User(username=username, password_hash=passwords.hash(password), role=args.role))
            print("Account created.")
        elif args.user_command == "bind-feishu":
            with db_session() as session:
                user = session.scalar(select(User).where(User.username == args.username))
                if not user:
                    parser.error("User not found")
                user.feishu_open_id = args.open_id
                user.feishu_tenant_key = args.tenant_key
            print("Feishu member mapping updated.")
        elif args.user_command == "set-password":
            password = getpass.getpass("New password (at least 12 characters):")
            if len(password) < 12 or len(password) > 1024:
                parser.error("Password must contain 12–1024 characters")
            if password != getpass.getpass("Confirm new password:"):
                parser.error("The passwords do not match")
            with db_session() as session:
                user = session.scalar(select(User).where(User.username == args.username))
                if not user:
                    parser.error("User not found")
                user.password_hash = passwords.hash(password)
                session.execute(delete(Session).where(Session.user_id == user.id))
            print("Password updated; old sessions invalidated.")
    elif args.command == "registration-key-hash":
        registration_key = getpass.getpass("Registration key:")
        if not registration_key or len(registration_key) > 1024:
            parser.error("Registration key must contain 1–1024 characters")
        if registration_key != getpass.getpass("Confirm registration key:"):
            parser.error("The registration keys do not match")
        print(passwords.hash(registration_key))
    elif args.command == "pipeline-config":
        from backend.pipeline.config import public_config
        print(json.dumps(public_config(), ensure_ascii=False, indent=2))
    elif args.command == "stage":
        from pathlib import Path
        from backend.contracts import ContentPlan, ResearchReport
        from backend.content.planner import validate_plan_against_report
        from backend.content.exporter import export_bundle
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        out = Path(args.out).resolve()
        instruction = Path(args.prompt_file).read_text(encoding="utf-8") if args.prompt_file else ""
        if len(instruction) > 8000:
            parser.error("Additional prompts must not exceed 8000 characters")
        if args.stage == "video":
            from backend.content.video import compose_video
            out.parent.mkdir(parents=True, exist_ok=True)
            result = compose_video([Path(p) for p in payload["frames"]], payload["durations"],
                                   Path(args.audio or payload["audio"]), out)
        else:
            plan = ContentPlan.model_validate(payload["plan"])
            report = ResearchReport.model_validate(payload["report"])
            validate_plan_against_report(plan, report)
            if out.exists() and any(out.iterdir()):
                parser.error("Output directory must be empty; user files will not be overwritten")
            out.mkdir(parents=True, exist_ok=True)
            if args.stage == "ppt":
                from backend.plugins import render_presentation
                result = {"files": render_presentation(args.plugin, plan, report, out, args.variant,
                                                       options={"instruction": instruction})}
            elif args.stage == "narration":
                if args.plugin == "builtin":
                    if not args.live:
                        parser.error("Built-in narration rewriting calls a model; explicitly pass --live and configure a budget, or choose a local command plugin")
                    from backend.pipeline.narration import rewrite_narration
                    updated = asyncio.run(rewrite_narration(plan, report, instruction))
                else:
                    from backend.plugins import rewrite_narration
                    updated = rewrite_narration(args.plugin, plan, report, instruction)
                target = out / "content_plan.json"
                target.write_text(updated.model_dump_json(indent=2), encoding="utf-8")
                result = {"path": str(target)}
            else:
                options = {"outputs": args.outputs.split(","), "plugins": {"ppt": args.plugin},
                           "variant": args.variant, "instruction": instruction}
                if args.audio:
                    options["audio_path"] = str(Path(args.audio).resolve())
                result = {"files": asyncio.run(export_bundle(plan, report, out, options=options))}
        print(json.dumps(result, ensure_ascii=False, default=str))
    elif args.command == "seed":
        from backend.events.service import seed_sources

        seed_sources()
        print("Source configuration imported; existing runtime state preserved.")
    elif args.command == "selection-reassess":
        from backend.scoring.reassess import reassess_selection

        try:
            result = reassess_selection(dry_run=args.dry_run, batch_size=args.batch_size,
                                        limit=args.limit, after=args.after)
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps(result, ensure_ascii=False))
    elif args.command == "tags-seed":
        from backend.preferences.service import seed_tags

        with db_session() as session:
            seed_tags(session)
        print("Missing tags initialized; manual edits preserved.")
    elif args.command == "tags-backfill":
        from backend.events.tagging import backfill_tags

        try:
            result = backfill_tags(dry_run=args.dry_run, batch_size=args.batch_size, limit=args.limit,
                                   after=args.after, reclassify=args.reclassify)
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps(result, ensure_ascii=False))
    elif args.command == "collect":
        from backend.events.service import collect_and_ingest

        print(json.dumps(asyncio.run(collect_and_ingest(args.source)), ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
