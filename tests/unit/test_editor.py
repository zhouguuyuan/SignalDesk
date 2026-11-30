import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from backend.contracts import ResearchReport,ContentPlan,ContentVariant,Scene
from backend.api.main import validate_plan
from backend.content.exporter import _srt_time

@pytest.fixture
def report_plan():
    report=ResearchReport(event_id='fixture',summary='固定测试报告',sources=[
        {'id':'s','url':'https://example.org','title':'测试来源','excerpt':'确认数字为 42'}],confirmed_facts=[
        {'id':'f','text':'确认数字为 42','source_ids':['s'],'quotes':{'s':'确认数字为 42'},'status':'confirmed'}])
    plan=ContentPlan(event_id='fixture',report_id='fixture-report',title='固定测试',hook='有来源的数字',variants={
        key:ContentVariant(duration_seconds=duration,scenes=[Scene(id='one',duration_seconds=duration,
            layout='overview',headline='确认数字',narration='数字为 42',source_ids=['s'],fact_ids=['f'])])
        for key,duration in [('60s',60),('90s',90),('5min',300)]})
    return report,plan

def test_manual_edit_uses_same_factual_validator(report_plan):
    report,plan=report_plan
    validate_plan(plan,report)
    plan.variants['90s'].scenes[0].narration='数字为 9999'
    with pytest.raises(HTTPException,match='9999'):
        validate_plan(plan,report)

def test_unconfirmed_number_cannot_leak_into_confirmed_scene(report_plan):
    report,plan=report_plan
    from backend.contracts import Fact
    report.unconfirmed_claims.append(Fact(id='claim',text='未经确认的数字为 9999'))
    plan.variants['90s'].scenes[0].narration='数字为 9999'
    with pytest.raises(HTTPException):
        validate_plan(plan,report)

def test_fact_ids_are_unique(report_plan):
    report,_=report_plan
    data=report.model_dump()
    data['confirmed_facts'].append(data['confirmed_facts'][0])
    with pytest.raises(ValidationError,match='事实 ID'):
        ResearchReport.model_validate(data)

def test_subtitle_millisecond_carries():
    assert _srt_time(1.9996)=='00:00:02,000'
    assert _srt_time(60.001)=='00:01:00,001'
