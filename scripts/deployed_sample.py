"""Bounded on-server deployment acceptance helper; operates only on the new SignalDesk instance data and public sources."""
import argparse
import asyncio
import json
import os
from pathlib import Path

from dotenv import dotenv_values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'event', 'notify', 'summary', 'restore'])
    parser.add_argument('--event')
    parser.add_argument('--env-file', default='/etc/ami/ami.env', type=Path)
    parser.add_argument('--snapshot', type=Path, help='Configuration snapshot path for prepare/restore')
    args = parser.parse_args()
    if args.action in ('prepare', 'restore') and args.snapshot is None:
        parser.error(f'{args.action} requires --snapshot')
    os.environ.update(dotenv_values(args.env_file))
    from sqlalchemy import select, func
    from backend.db import db_session
    from backend.models import Source, Event, EventArticle, Article, Job, ModelCall, Artifact
    from backend.jobs import queue
    snapshot = args.snapshot
    if args.action == 'prepare':
        with db_session() as session:
            source = session.get(Source, 'openai-news')
            assert source and source.official
            if not snapshot.exists():
                fd = os.open(snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'w') as output:
                    json.dump(source.options, output)
            source.options = {**source.options, 'limit': 1, 'semantic_clustering': False, 'semantic_scoring': False}
            job = queue.enqueue(session, 'collect', {'source_id': source.id}, f'deploy-sample:{Path.cwd().name}:openai')
            print(json.dumps({'collect_job_id': job.id, 'source_id': source.id}))
        return
    if args.action == 'restore':
        with db_session() as session:
            source = session.get(Source, 'openai-news')
            assert source.options.get('limit') == 1 and source.options.get('semantic_clustering') is False
            source.options = json.loads(snapshot.read_text())
        print(json.dumps({'source_options': 'Configuration restored to its pre-acceptance state'}))
        return
    if args.action == 'event':
        with db_session() as session:
            pair = session.execute(select(Event, Article).join(EventArticle, EventArticle.event_id == Event.id)
                .join(Article, Article.id == EventArticle.article_id).where(Article.source_id == 'openai-news')
                .order_by(Event.first_seen_at.desc()).limit(1)).first()
            assert pair, 'No event was collected from an actual official source; fixtures will not be substituted'
            event, article = pair
            research_count = session.scalar(select(func.count()).select_from(Job).where(Job.kind == 'research'))
            print(json.dumps({'event_id': event.id, 'event_title': event.title, 'source_url': article.url, 'research_jobs_before_confirmation': research_count}, ensure_ascii=False))
        return
    assert args.event
    if args.action == 'notify':
        from backend.notifications.ntfy import notify
        with db_session() as session:
            event = session.get(Event, args.event)
            payload = {'id': event.id, 'title': '[Deployment acceptance]' + event.title, 'summary': event.summary,
                'score': event.score, 'score_coverage': event.score_coverage, 'first_seen_at': event.first_seen_at.isoformat(),
                'factors': event.factors}
            urls = list(session.scalars(select(Article.url).join(EventArticle, EventArticle.article_id == Article.id).where(EventArticle.event_id == event.id)))
            revision = event.revision
        print(json.dumps(asyncio.run(notify(payload, urls, revision)), ensure_ascii=False))
        return
    with db_session() as session:
        event = session.get(Event, args.event)
        calls = list(session.scalars(select(ModelCall).order_by(ModelCall.created_at)))
        result = {
            'event_status': event.status,
            'model_calls': [{key: getattr(call, key) for key in ('billing_mode', 'requested_model', 'provider', 'model', 'task', 'input_tokens', 'output_tokens', 'estimated_cost', 'elapsed_seconds', 'status')} for call in calls],
            'artifact_count': session.scalar(select(func.count()).select_from(Artifact).where(Artifact.event_id == event.id)),
        }
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
