from concurrent.futures import ThreadPoolExecutor
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from backend.api.main import app,claim_event
from backend.api.auth import passwords
from backend.db import db_session
from backend.models import User,Event,Job

def create_user(username,role='editor'):
    with db_session() as s:
        user=User(username=username,password_hash=passwords.hash('fixture-password-123'),role=role)
        s.add(user)
        s.flush()
        return user.id

def test_claim_atomic_and_repeat(postgres):
    u1,u2=create_user('one'),create_user('two')
    with db_session() as s:
        event=Event(title='Synthetic test event, not real news')
        s.add(event)
        s.flush()
        eid=event.id
    def attempt(user_id):
        try:
            with db_session() as s:
                return claim_event(s,eid,user_id)
        except HTTPException as exc:
            return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(attempt,[u1,u2]))
    assert sum(isinstance(r,dict) for r in results)==1 and 409 in results
    with db_session() as s:
        event=s.get(Event,eid)
        repeated=claim_event(s,eid,event.owner_id)
        assert repeated['job_id']==next(r['job_id'] for r in results if isinstance(r,dict))
        assert s.scalar(select(func.count()).select_from(Job))==1

def test_login_csrf_and_viewer(postgres):
    create_user('viewer','viewer')
    client=TestClient(app)
    assert client.get('/api/events').status_code==401
    login=client.post('/api/auth/login',json={'username':'viewer','password':'fixture-password-123'})
    assert login.status_code==200
    assert 'HttpOnly' in login.headers['set-cookie']
    assert client.get('/api/auth/me').json()['user']['role']=='viewer'
    assert client.post('/api/events/missing/claim').status_code==403
    assert client.post('/api/events/missing/claim',headers={'X-CSRF-Token':login.json()['csrf_token']}).status_code==403
    assert client.post('/api/auth/logout',headers={'X-CSRF-Token':login.json()['csrf_token']}).status_code==200
    assert client.get('/api/auth/me').status_code==401
