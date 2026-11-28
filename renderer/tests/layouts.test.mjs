import test from 'node:test';
import assert from 'node:assert/strict';
import { LAYOUT_NAMES, buildSlideModel, sceneDurationTotal, selectVariant, truncateForSlide } from '../render.mjs';

test('十种版式均有明确名称且分镜可建模', () => {
  assert.equal(LAYOUT_NAMES.length, 10);
  const report = { event_id: 'event-1', summary: '摘要', sources: [], timeline: [], benchmark_comparisons: [] };
  for (const layout of LAYOUT_NAMES) {
    const model = buildSlideModel({ id: layout, layout, duration_seconds: 9, headline: layout, narration: 'narration', bullets: [] }, report);
    assert.equal(model.layout, layout);
    assert.equal(model.id, layout);
  }
});

test('变体选择默认 90s，并拒绝缺少的变体', () => {
  const plan = { variants: { '60s': { duration_seconds: 60, scenes: [{ id: 'a' }] }, '90s': { duration_seconds: 90, scenes: [{ id: 'b' }] } } };
  assert.equal(selectVariant(plan).duration_seconds, 90);
  assert.throws(() => selectVariant(plan, '5min'), /缺少 5min/);
});

test('长文本留下可见折叠标记而不是静默裁切', () => {
  const result = truncateForSlide('一'.repeat(80), 30);
  assert.equal(result.overflow, true);
  assert.match(result.text, /内容过长/);
  assert.equal(sceneDurationTotal([{ duration_seconds: 1.5 }, { duration_seconds: 2 }]), 3.5);
});
