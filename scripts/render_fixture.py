"""Clearly labeled synthetic test project; no page fetching, model calls, or actual news claims."""
import asyncio
import json
import zipfile
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
from backend.contracts import ResearchReport,ContentPlan,Scene,ContentVariant,Benchmark
from backend.content.exporter import export_bundle
from backend.settings import ROOT,get_settings

async def main():
    report=ResearchReport.model_validate_json((ROOT/'tests/fixtures/research.json').read_text())
    report.summary='Synthetic fixture, not actual news or measured performance. Used to verify ten layouts and the asset bundle.'
    report.sources[0].excerpt+=' Synthetic test values: model A is 42 and model B is 40. All values are fixtures.'
    for value,name in [(42,'Test model A'),(40,'Test model B')]:
        report.benchmark_comparisons.append(Benchmark(model=name,metric='Test metric (not measured performance)',value=value,
            source_id=report.sources[0].id,model_version='fixture-v1',benchmark_version='fixture-v1',
            conditions={'dataset':'fixture','tools':False,'budget':'fixed'},retrieved_at=datetime.now(timezone.utc)))
    report=ResearchReport.model_validate(report.model_dump())
    layouts=['breaking_news','overview','comparison','core_number','technical','timeline','pricing','demo','impact','summary']
    variants={}
    for key,duration in [('60s',60),('90s',90),('5min',300)]:
        variants[key]=ContentVariant(duration_seconds=duration,scenes=[Scene(id=str(i+1),
            duration_seconds=duration/len(layouts),layout=layout,headline=f'Synthetic fixture · {layout}',
            narration='This synthetic fixture uses test value 42 and represents neither actual news nor measured performance.',
            bullets=['Traceable sources','Values are for testing only'],source_ids=[report.sources[0].id],
            fact_ids=[report.confirmed_facts[0].id]) for i,layout in enumerate(layouts)])
    plan=ContentPlan(event_id=report.event_id,report_id='fixture-report',title='Synthetic fixture · Ten layouts',
                     hook='Synthetic test project, not actual news.',variants=variants)
    output=get_settings().storage_dir/'fixture-exports'/uuid4().hex
    files=await export_bundle(plan,report,output)
    assert len({f['kind'] for f in files})==len(files),'Duplicate artifact kinds would prevent database registration'
    for file in files:
        assert Path(file['path']).is_file() and file['size']>0
    bundle=next(Path(f['path']) for f in files if f['kind']=='bundle')
    with zipfile.ZipFile(bundle) as archive:
        assert all(not Path(name).is_absolute() and '..' not in Path(name).parts for name in archive.namelist())
        assert 'signaldesk_bundle.zip' not in archive.namelist()
    print(json.dumps({'test_fixture':True,'output':str(output),'files':len(files),'bundle':str(bundle)},ensure_ascii=False))
    return output

if __name__=='__main__':
    asyncio.run(main())
