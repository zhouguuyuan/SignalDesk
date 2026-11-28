import argparse
import asyncio
import getpass
import json
from sqlalchemy import select
from backend.db import db_session
from backend.models import User
from backend.api.auth import passwords


def main():
    parser = argparse.ArgumentParser(description="SignalDesk 管理入口")
    commands = parser.add_subparsers(dest="command", required=True)
    user = commands.add_parser("user").add_subparsers(dest="user_command", required=True)
    create = user.add_parser("create")
    create.add_argument("--username")
    create.add_argument("--role", choices=["admin", "editor", "viewer"], default="editor")
    bind = user.add_parser("bind-feishu")
    bind.add_argument("--username", required=True)
    bind.add_argument("--open-id", required=True)
    bind.add_argument("--tenant-key", required=True)
    collect = commands.add_parser("collect")
    collect.add_argument("--source", required=True)
    commands.add_parser("seed")
    args = parser.parse_args()
    if args.command == "user":
        if args.user_command == "create":
            username = args.username or input("用户名：").strip()
            if not username or len(username) > 100:
                parser.error("用户名长度必须在 1—100 字符")
            password = getpass.getpass("密码（至少 12 位）：")
            if len(password) < 12:
                parser.error("密码至少 12 位")
            if password != getpass.getpass("再次输入密码："):
                parser.error("两次密码不一致")
            with db_session() as session:
                if session.scalar(select(User).where(User.username == username)):
                    parser.error("用户名已存在")
                session.add(User(username=username, password_hash=passwords.hash(password), role=args.role))
            print("账号已创建。")
        else:
            with db_session() as session:
                user = session.scalar(select(User).where(User.username == args.username))
                if not user:
                    parser.error("用户不存在")
                user.feishu_open_id = args.open_id
                user.feishu_tenant_key = args.tenant_key
            print("飞书成员绑定已更新。")
    elif args.command == "seed":
        from backend.events.service import seed_sources

        seed_sources()
        print("来源配置已导入，已有运行状态保留。")
    elif args.command == "collect":
        from backend.events.service import collect_and_ingest

        print(json.dumps(asyncio.run(collect_and_ingest(args.source)), ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
