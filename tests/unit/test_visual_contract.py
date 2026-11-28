import pytest
from pydantic import ValidationError

from backend.contracts import ContentPlan, Scene


def test_model_schema_describes_real_visual_types():
    visual = ContentPlan.model_json_schema()['$defs']['VisualSpec']
    choices = visual['properties']['type']['enum']
    assert set(choices) == {None, 'none', 'text', 'chart', 'benchmark', 'official_screenshot', 'asset'}
    assert 'timeline' not in choices
    assert visual['additionalProperties'] is True


def test_visual_schema_rejects_layout_as_asset_type():
    with pytest.raises(ValidationError):
        Scene(id='fixture', duration_seconds=60, layout='timeline', headline='测试', narration='测试', visual={'type':'timeline'})


def test_visual_schema_preserves_existing_layout_payload():
    visual = {'type':'text','custom':{'labels':['测试']},'note':'固定夹具'}
    scene = Scene(id='fixture',duration_seconds=60,layout='overview',headline='测试',narration='测试',visual=visual)
    assert scene.visual == visual
    assert scene.model_dump()['visual'] == visual
