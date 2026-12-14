import test from 'node:test';
import assert from 'node:assert/strict';
import { LAYOUT_NAMES, buildSlideModel, sceneDurationTotal, selectVariant, truncateForSlide } from '../render.mjs';

test('All ten layouts have explicit names and scenes can be modeled', () => {
  assert.equal(LAYOUT_NAMES.length, 10);
  const report = { event_id: 'event-1', summary: 'Summary', sources: [], timeline: [], benchmark_comparisons: [] };
  for (const layout of LAYOUT_NAMES) {
    const model = buildSlideModel({ id: layout, layout, duration_seconds: 9, headline: layout, narration: 'narration', bullets: [] }, report);
    assert.equal(model.layout, layout);
    assert.equal(model.id, layout);
  }
});

test('Variant selection defaults to 90s and rejects missing variants', () => {
  const plan = { variants: { '60s': { duration_seconds: 60, scenes: [{ id: 'a' }] }, '90s': { duration_seconds: 90, scenes: [{ id: 'b' }] } } };
  assert.equal(selectVariant(plan).duration_seconds, 90);
  assert.throws(() => selectVariant(plan, '5min'), /Missing 5min/);
});

test('Long text shows a visible note rather than silent truncation', () => {
  // Deliberate Unicode input coverage; the visible folding note is English.
  const result = truncateForSlide('一'.repeat(80), 30);
  assert.equal(result.overflow, true);
  assert.ok(result.text.length <= 30);
  assert.match(result.text, /See notes/);
  assert.equal(sceneDurationTotal([{ duration_seconds: 1.5 }, { duration_seconds: 2 }]), 3.5);
});
