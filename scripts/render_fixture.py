"""明确标注的固定测试工程，不抓取网页、不调用模型、不表示真实新闻。"""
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
    report.summary='固定测试夹具，不是真实新闻或真实性能数据。用于验证十种版式与素材包。'
    report.sources[0].excerpt+=' 固定测试数字：测试模型甲为 42，测试模型乙为 40。所有数字均为测试夹具。'
    for value,name in [(42,'测试模型甲'),(40,'测试模型乙')]:
        report.benchmark_comparisons.append(Benchmark(model=name,metric='测试指标（非真实性能）',value=value,
            source_id=report.sources[0].id,model_version='fixture-v1',benchmark_version='fixture-v1',
            conditions={'dataset':'fixture','tools':False,'budget':'fixed'},retrieved_at=datetime.now(timezone.utc)))
    report=ResearchReport.model_validate(report.model_dump())
    layouts=['breaking_news','overview','comparison','core_number','technical','timeline','pricing','demo','impact','summary']
    variants={}
    for key,duration in [('60s',60),('90s',90),('5min',300)]:
        variants[key]=ContentVariant(duration_seconds=duration,scenes=[Scene(id=str(i+1),
            duration_seconds=duration/len(layouts),layout=layout,headline=f'固定测试 · {layout}',
            narration='这是固定测试夹具，测试数字为 42，不是真实新闻或真实性能。',
            bullets=['来源可追溯','此处数字仅供测试'],source_ids=[report.sources[0].id],
            fact_ids=[report.confirmed_facts[0].id]) for i,layout in enumerate(layouts)])
    plan=ContentPlan(event_id=report.event_id,report_id='fixture-report',title='固定测试 · 十种版式',
                     hook='固定测试工程，不代表真实新闻。',variants=variants)
    output=get_settings().storage_dir/'fixture-exports'/uuid4().hex
    files=await export_bundle(plan,report,output)
    assert len({f['kind'] for f in files})==len(files),'产物类型重复会导致数据库登记失败'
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
