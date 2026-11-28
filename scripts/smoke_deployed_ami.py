"""驱动真实公网 API 和远端 Worker 的单事件验收；不发布视频、不新增账号。"""
import argparse
import io
import json
from pathlib import Path
import re
import shlex
import subprocess
import threading
import tempfile
import time
import zipfile

import httpx

try:
    from scripts.access_key import read_access_key
except ModuleNotFoundError:
    from access_key import read_access_key


def resume_plan(client, state, job_id, csrf, checkpoint):
    """只恢复调用者明确指定、且属于此事件的 plan，不触碰成功研究和通知。"""
    response = client.get(f"/api/events/{state['event_id']}")
    response.raise_for_status()
    detail = response.json()
    if detail['event']['id'] != state['event_id']:
        raise RuntimeError('恢复事件不匹配')
    job = next((item for item in detail['jobs'] if item['id'] == job_id), None)
    if not job or job['kind'] != 'plan' or job.get('event_id') != state['event_id']:
        raise RuntimeError('仅允许重试当前事件的明确 plan 任务')
    before = {key: job.get(key) for key in ('id', 'kind', 'status', 'attempts', 'error')}
    state.setdefault('resume_checks', []).append(before)
    checkpoint()
    if job['status'] in ('queued', 'running', 'retry_wait', 'succeeded'):
        return
    if job['status'] not in ('failed', 'blocked'):
        raise RuntimeError(f"不支持恢复的任务状态：{job['status']}")
    result = client.post(f'/api/jobs/{job_id}/retry', headers=csrf)
    result.raise_for_status()
    retried = result.json()
    if result.status_code != 200 or retried.get('id') != job_id or retried.get('status') != 'queued':
        raise RuntimeError(f'plan retry 响应不符合契约，HTTP {result.status_code}')
    state.setdefault('retries', []).append({'before': before, 'http_status': result.status_code,
                                           'after': {key: retried.get(key) for key in before}})
    checkpoint()


def download_bundle(client, detail, state_dir):
    bundle = next(a for a in detail['artifacts'] if a['kind'] == 'bundle' and not a['stale'])
    response = client.get(f"/api/artifacts/{bundle['id']}/download")
    response.raise_for_status()
    if response.status_code != 200:
        raise RuntimeError(f'下载响应非 200：{response.status_code}')
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        if archive.testzip() is not None:
            raise RuntimeError('素材 ZIP 校验失败')
        names = set(archive.namelist())
        required = ['presentation/landscape.pptx', 'presentation/portrait.pptx', 'sources.md']
        required += [f'script/{variant}.md' for variant in ('60s', '90s', '5min')]
        required += [f'variants/{variant}/presentation/{ratio}.pptx'
                     for variant in ('60s', '5min') for ratio in ('landscape', 'portrait')]
        if not set(required).issubset(names):
            raise RuntimeError('素材 ZIP 缺少三时长六份 PPT 或脚本/来源')
    destination = Path(tempfile.mkdtemp(prefix='remote-download-', dir=state_dir)) / 'signaldesk_bundle.zip'
    destination.write_bytes(response.content)
    return {'bundle_id': bundle['id'], 'download': str(destination),
            'download_http_status': response.status_code, 'download_bytes': len(response.content),
            'zip_integrity': 'passed'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', required=True, help='已授权 AMI API base URL')
    parser.add_argument('--ssh-target', required=True, help='已授权 SSH target, for example root@example.test')
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--release', required=True)
    parser.add_argument('--remote-root', default='/opt/ami/releases')
    parser.add_argument('--env-file', default='/etc/ami/ami.env')
    parser.add_argument('--snapshot', required=True, help='远端验收配置快照路径')
    parser.add_argument('--proxy', help='可选 HTTP proxy；默认直连')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--retry-plan', help='仅在恢复模式明确重试此事件的失败 plan')
    args = parser.parse_args()
    assert re.fullmatch(r'\d{8}T\d{6}Z', args.release)
    password = read_access_key()
    state = json.loads(args.state.read_text()) if args.resume else {'stages': {}, 'release': args.release}
    assert args.resume or not args.state.exists(), '已有验收状态，请显式恢复'
    if args.resume:
        assert state.get('release') == args.release, '恢复 release 不匹配'
        assert state.get('event_id') and state.get('claim_job_id'), '恢复须有已采集并认领的事件，拒绝重跑准备/通知'
    if args.retry_plan:
        assert args.resume and re.fullmatch(r'[0-9a-f-]{36}', args.retry_plan), '重试须显式恢复并指定 plan UUID'
    def checkpoint():
        args.state.write_text(json.dumps(state, ensure_ascii=False, indent=2))
    def remote(action, event=None):
        assert action in ('prepare', 'event', 'notify', 'summary', 'restore')
        event_args = []
        if event:
            assert re.fullmatch(r'[0-9a-f-]{36}', event)
            event_args = ['--event', shlex.quote(event)]
        command = ' '.join([
            'cd', shlex.quote(f'{args.remote_root}/{args.release}'), '&&',
            '.venv/bin/python -m scripts.deployed_sample',
            '--env-file', shlex.quote(args.env_file),
            '--snapshot', shlex.quote(args.snapshot), action, *event_args,
        ])
        result = subprocess.run(['ssh', '-T', '-n', '-o', 'BatchMode=yes',
            '-o', 'StrictHostKeyChecking=yes', '-o', 'UpdateHostKeys=no', args.ssh_target, command],
            text=True, capture_output=True, timeout=45)
        if result.returncode:
            raise RuntimeError(f'远端辅助 {action} 退出 {result.returncode}：{result.stderr[-500:]}')
        return json.loads(result.stdout)
    with httpx.Client(base_url=args.base_url, proxy=args.proxy, trust_env=False, timeout=30) as client:
        login = client.post('/api/auth/key', json={'key': password})
        login.raise_for_status()
        assert login.status_code == 200, f'密钥登录失败，HTTP {login.status_code}'
        csrf = {'X-CSRF-Token':login.json()['csrf_token']}
        def wait_job(job_id):
            end = time.monotonic()+180
            while time.monotonic()<end:
                response = client.get('/api/jobs')
                response.raise_for_status()
                jobs = response.json()['items']
                job = next((j for j in jobs if j['id']==job_id),None)
                if job and job['status']=='succeeded':
                    return job
                if job and job['status'] in ('failed','blocked'):
                    raise RuntimeError(f"{job['kind']} {job['status']}: {job.get('error')}")
                threading.Event().wait(4)
            raise TimeoutError('采集任务未在有界时间内完成')
        try:
            if args.retry_plan:
                resume_plan(client, state, args.retry_plan, csrf, checkpoint)
            if 'event_id' not in state:
                prepared = remote('prepare')
                state.update(prepared)
                checkpoint()
                state['stages']['collect'] = wait_job(prepared['collect_job_id'])
                event = remote('event')
                assert event['research_jobs_before_confirmation']==0
                state.update(event)
                checkpoint()
                observed = client.post(f"/api/events/{state['event_id']}/decision",headers=csrf,json={'action':'observe'})
                assert observed.status_code==200
                state['stages']['ntfy_submission'] = remote('notify',state['event_id'])
                checkpoint()
            if 'claim_job_id' not in state:
                confirmed = client.post(f"/api/events/{state['event_id']}/claim",headers=csrf)
                assert confirmed.status_code==200
                repeated = client.post(f"/api/events/{state['event_id']}/claim",headers=csrf)
                assert repeated.json()['job_id']==confirmed.json()['job_id']
                state['claim_job_id']=confirmed.json()['job_id']
                checkpoint()
            end=time.monotonic()+780
            while time.monotonic()<end:
                response=client.get(f"/api/events/{state['event_id']}")
                response.raise_for_status()
                detail=response.json()
                state['jobs']=[{k:j.get(k) for k in ('id','kind','status','attempts','error','result')} for j in detail['jobs']]
                checkpoint()
                failed=[j for j in detail['jobs'] if j['kind'] in ('research','plan','render') and j['status'] in ('failed','blocked')]
                if failed:
                    raise RuntimeError(f"{failed[0]['kind']} {failed[0]['status']}: {failed[0].get('error')}")
                if detail['event']['status']=='ready':
                    break
                threading.Event().wait(5)
            else:
                raise TimeoutError('远端单事件生产未在有界时间内完成')
            state.update(download_bundle(client, detail, args.state.parent))
            state.update(project_id=detail['project']['id'], artifact_count=len(detail['artifacts']))
            checkpoint()
            state['production_summary']=remote('summary',state['event_id'])
            if not args.resume:
                state['source_restore']=remote('restore')
            state['complete']=True
            state.pop('failure',None)
            checkpoint()
            print(json.dumps({'remote_pipeline':'passed','event_id':state['event_id'],'artifacts':state['artifact_count'],'download':state['download']},ensure_ascii=False))
        except Exception as error:
            state['failure']={'type':type(error).__name__,'message':str(error).replace(password,'[REDACTED]')[:1000]}
            checkpoint()
            print(json.dumps({'remote_pipeline':'incomplete','failure':state['failure']},ensure_ascii=False))
            raise SystemExit(1) from None


if __name__=='__main__':
    main()
