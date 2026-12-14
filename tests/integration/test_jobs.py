from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import pytest
from sqlalchemy import select,func
from backend.db import db_session
from backend.models import Job,now
from backend.jobs.queue import enqueue,claim,finish,heartbeat,StaleAttempt

def test_enqueue_idempotent(postgres):
    with db_session() as s:
        a=enqueue(s,'collect',{'source_id':'fixture'},'same')
        b=enqueue(s,'collect',{'source_id':'fixture'},'same')
        assert a.id==b.id
        assert s.scalar(select(func.count()).select_from(Job))==1

def test_parallel_claim_and_recovery(postgres):
    with db_session() as s:
        for i in range(6):
            enqueue(s,'collect',{},f'parallel:{i}')
    with ThreadPoolExecutor(max_workers=3) as executor:
        tasks=list(executor.map(claim,['w1','w2','w3']))
    assert len({j['id'] for j in tasks})==3
    old=tasks[0]
    with db_session() as s:
        s.get(Job,old['id']).lease_until=now()-timedelta(seconds=1)
        # Defer other queued jobs so the next claim reclaims this lease.
        for job in s.scalars(select(Job).where(Job.status=='queued')):
            job.run_after=now()+timedelta(hours=1)
    new=claim('restarted-worker')
    assert new['id']==old['id'] and new['attempt_token']>old['attempt_token']
    with pytest.raises(StaleAttempt):
        finish(old['id'],old['attempt_token'],{'wrong':True})
    assert not heartbeat(old['id'],old['attempt_token'])
    finish(new['id'],new['attempt_token'],{'recovered':True})
    with db_session() as s:
        assert s.get(Job,new['id']).result=={'recovered':True}

def test_apply_failure_rolls_back(postgres):
    with db_session() as s:
        enqueue(s,'collect',{},'rollback')
    job=claim('test-worker')
    def fail(s,j):
        j.result={'should_not_commit':True}
        raise ValueError('Deterministic failure fixture')
    with pytest.raises(ValueError):
        finish(job['id'],job['attempt_token'],{},fail)
    with db_session() as s:
        row=s.get(Job,job['id'])
        assert row.status=='running' and row.result=={}
