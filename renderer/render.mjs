#!/usr/bin/env node
/**
 * SignalDesk editable presentation renderer.
 * Treat input only as data: never access external URLs or execute text from reports.
 */
import { promises as fs } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const FONT_CN = 'Noto Sans SC';
const FONT_LATIN = 'Inter';
const COLORS = Object.freeze({
  navy: '11243A',
  ink: '191919',
  muted: '666666',
  paper: 'FFFFFF',
  canvas: 'F8FAFC',
  line: 'D9E1EA',
  blue: '257DE0',
  orange: 'F47230',
  aqua: '00B894',
  violet: '6A4CE2',
  red: 'EC4647',
  softBlue: 'EAF3FE',
  softOrange: 'FFF0E9',
  softAqua: 'E9FAF5',
  softViolet: 'F0EDFF',
  dark: '0B1727',
});

export const LAYOUT_NAMES = Object.freeze([
  'breaking_news', 'overview', 'comparison', 'core_number', 'technical',
  'timeline', 'pricing', 'demo', 'impact', 'summary',
]);

const MEDIA = Object.freeze({
  pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  png: 'image/png',
});

const hasCjk = (text) => /[㐀-鿿]/u.test(String(text));
const fontFor = (text) => hasCjk(text) ? FONT_CN : FONT_LATIN;

/** Never silently truncate long text; show a visible note when content is folded. */
export function truncateForSlide(value, maxChars = 120) {
  const text = String(value ?? '').replace(/\s+/gu, ' ').trim();
  if (text.length <= maxChars) return { text, overflow: false };
  const suffix = '…\n(See notes)';
  const keep = Math.max(12, maxChars - suffix.length);
  return { text: `${text.slice(0, keep)}${suffix}`, overflow: true };
}

export function sceneDurationTotal(scenes = []) {
  return scenes.reduce((sum, scene) => sum + Number(scene?.duration_seconds || 0), 0);
}

export function selectVariant(plan, requested = '90s') {
  const variants = plan?.variants ?? {};
  const variant = variants[requested];
  if (!variant) {
    const available = Object.keys(variants).join(', ') || 'none';
    throw new Error(`Missing ${requested} variant; available variants: ${available}`);
  }
  if (!Array.isArray(variant.scenes) || variant.scenes.length === 0) {
    throw new Error(`${requested} variant has no scenes`);
  }
  return variant;
}

export function resolveOutputFile(outDir, relativePath) {
  const root = path.resolve(outDir);
  const target = path.resolve(root, relativePath);
  if (target !== root && !target.startsWith(`${root}${path.sep}`)) {
    throw new Error(`Output path escapes the export directory: ${relativePath}`);
  }
  return target;
}

function validateInput(input) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    throw new Error('Input must be a JSON object');
  }
  if (!input.plan || typeof input.plan !== 'object') throw new Error('Input is missing plan');
  if (!input.report || typeof input.report !== 'object') throw new Error('Input is missing report');
  if (typeof input.plan.title !== 'string' || !input.plan.title.trim()) throw new Error('plan.title must not be empty');
  if (typeof input.report.event_id !== 'string') throw new Error('report.event_id must not be empty');
  return input;
}

function readSceneData(scene, report) {
  const visual = scene?.visual && typeof scene.visual === 'object' ? scene.visual : {};
  const timeline = Array.isArray(visual.timeline) ? visual.timeline : (Array.isArray(report.timeline) ? report.timeline : []);
  const benchmarks = Array.isArray(report.benchmark_comparisons) ? report.benchmark_comparisons : [];
  const facts = Array.isArray(report.confirmed_facts) ? report.confirmed_facts : [];
  return {
    visual,
    timeline,
    benchmarks,
    facts,
    sources: Array.isArray(report.sources) ? report.sources : [],
    market: Array.isArray(report.market_impact) ? report.market_impact : [],
    audience: Array.isArray(report.audience_impact) ? report.audience_impact : [],
  };
}

export function buildSlideModel(scene, report, variantName = '90s') {
  const layout = LAYOUT_NAMES.includes(scene?.layout) ? scene.layout : 'overview';
  const data = readSceneData(scene, report);
  const headline = truncateForSlide(scene?.headline || report?.summary || 'SignalDesk', 72).text;
  const narration = truncateForSlide(scene?.narration || '', 180).text;
  return {
    layout,
    id: String(scene?.id || 'scene'),
    duration: Number(scene?.duration_seconds || 0),
    headline,
    narration,
    bullets: (Array.isArray(scene?.bullets) ? scene.bullets : []).map((item) => truncateForSlide(item, 96).text),
    data,
    variantName,
  };
}

/** Comparison charts require at least two observations of the same metric with complete source and version information. */
export function comparableBenchmarks(report) {
  const raw = Array.isArray(report?.benchmark_comparisons) ? report.benchmark_comparisons : [];
  const valid = raw.filter((item) => Number.isFinite(Number(item?.value))
    && item?.model && item?.metric && item?.source_id
    && item?.model_version && item?.benchmark_version
    && item?.conditions && typeof item.conditions === 'object');
  const groups = new Map();
  for (const item of valid) {
    const list = groups.get(String(item.metric)) ?? [];
    list.push(item);
    groups.set(String(item.metric), list);
  }
  return [...groups.values()].sort((a, b) => b.length - a.length)[0]?.length >= 2
    ? [...groups.values()].sort((a, b) => b.length - a.length)[0]
    : [];
}

function shapeType(ShapeType, name) {
  return ShapeType?.[name] ?? name;
}

function optionsForText(text, options = {}) {
  return {
    fontFace: fontFor(text),
    color: COLORS.ink,
    margin: 0,
    breakLine: false,
    fit: 'shrink',
    valign: 'mid',
    ...options,
  };
}

function addText(slide, text, box, options = {}) {
  slide.addText(String(text ?? ''), { ...optionsForText(text, options), ...box });
}

function addBox(slide, ShapeType, x, y, w, h, fill = COLORS.paper, radius = false, line = COLORS.line) {
  slide.addShape(slide.__shapeType(ShapeType, radius ? 'roundRect' : 'rect'), {
    x, y, w, h,
    rectRadius: radius ? 0.08 : undefined,
    fill: { color: fill },
    line: { color: line, width: 0.7 },
  });
}

function addLine(slide, ShapeType, x, y, w, h, color = COLORS.line, width = 1.2) {
  slide.addShape(slide.__shapeType(ShapeType, 'line'), {
    x, y, w, h, line: { color, width },
  });
}

function addHeader(slide, ShapeType, model, vertical = false) {
  const title = model.variantName === '90s' ? 'SIGNALDESK / 90S' : `SIGNALDESK / ${model.variantName.toUpperCase()}`;
  addText(slide, title, { x: vertical ? 0.45 : 0.65, y: vertical ? 0.38 : 0.34, w: vertical ? 3.2 : 3.2, h: 0.2 }, {
    fontSize: 8, bold: true, color: COLORS.blue, charSpacing: 1.2,
  });
  addText(slide, `${String(model.id).slice(0, 24)} · ${Math.round(model.duration)}s`, {
    x: vertical ? 5.15 : 10.2, y: vertical ? 0.38 : 0.34, w: vertical ? 1.9 : 2.45, h: 0.2,
  }, { fontSize: 8, color: COLORS.muted, align: 'right' });
  addLine(slide, ShapeType, vertical ? 0.45 : 0.65, vertical ? 0.72 : 0.68, vertical ? 6.6 : 12.0, 0, COLORS.line, 0.7);
}

function addFooter(slide, ShapeType, model, vertical = false) {
  addLine(slide, ShapeType, vertical ? 0.45 : 0.65, vertical ? 12.66 : 7.08, vertical ? 6.6 : 12.0, 0, COLORS.line, 0.7);
  addText(slide, 'Evidence first · Unknowns stay unknown', { x: vertical ? 0.45 : 0.65, y: vertical ? 12.78 : 7.16, w: 2.4, h: 0.18 }, { fontSize: 7, color: COLORS.muted });
  addText(slide, model.data.sources.length ? `Sources: ${model.data.sources.length}` : 'No sources provided', { x: vertical ? 5.0 : 10.0, y: vertical ? 12.78 : 7.16, w: vertical ? 2.05 : 2.65, h: 0.18 }, { fontSize: 7, color: COLORS.muted, align: 'right' });
}

function addTitle(slide, text, vertical = false, y = 0.98) {
  addText(slide, text, { x: vertical ? 0.45 : 0.65, y, w: vertical ? 6.6 : 8.4, h: vertical ? 0.72 : 0.66 }, {
    fontSize: vertical ? 25 : 28, bold: true, color: COLORS.navy, breakLine: true,
  });
}

function addBullets(slide, bullets, box, options = {}) {
  const items = bullets.length ? bullets : ['No verifiable content yet'];
  const text = items.map((item) => `• ${item}`).join('\n');
  addText(slide, text, box, { fontSize: options.fontSize ?? 13, breakLine: true, valign: 'top', paraSpaceAfterPt: 10, color: options.color ?? COLORS.ink });
}

function addUnknown(slide, ShapeType, box, label = 'Unknown · No comparable observed data') {
  addBox(slide, ShapeType, box.x, box.y, box.w, box.h, COLORS.canvas, true, COLORS.line);
  addText(slide, label, { x: box.x + 0.18, y: box.y + box.h / 2 - 0.18, w: box.w - 0.36, h: 0.36 }, { fontSize: 13, bold: true, color: COLORS.muted, align: 'center' });
}

function addStatCard(slide, ShapeType, x, y, w, h, label, value, tone = COLORS.blue) {
  addBox(slide, ShapeType, x, y, w, h, COLORS.paper, true, COLORS.line);
  slide.addShape(slide.__shapeType(ShapeType, 'rect'), { x, y, w: 0.07, h, fill: { color: tone }, line: { color: tone, transparency: 100 } });
  addText(slide, label, { x: x + 0.2, y: y + 0.18, w: w - 0.4, h: 0.22 }, { fontSize: 10, color: COLORS.muted, bold: true });
  addText(slide, value, { x: x + 0.2, y: y + 0.55, w: w - 0.4, h: h - 0.72 }, { fontSize: 23, bold: true, color: COLORS.navy });
}

function renderBreaking(slide, ShapeType, model, vertical) {
  addTitle(slide, model.headline, vertical, vertical ? 1.02 : 1.02);
  const labelY = vertical ? 1.92 : 1.88;
  addText(slide, 'BREAKING NEWS', { x: vertical ? 0.45 : 0.65, y: labelY, w: 1.55, h: 0.28 }, { fontSize: 9, bold: true, color: COLORS.paper, fill: { color: COLORS.red }, margin: 0.08, align: 'center' });
  const bodyY = vertical ? 2.45 : 2.28;
  const bodyW = vertical ? 6.6 : 8.25;
  addText(slide, model.narration || 'No summary yet', { x: vertical ? 0.45 : 0.65, y: bodyY, w: bodyW, h: vertical ? 1.38 : 1.25 }, { fontSize: vertical ? 15 : 16, color: COLORS.ink, breakLine: true, valign: 'top' });
  const statY = vertical ? 4.35 : 3.95;
  const statW = vertical ? 2.03 : 2.55;
  const gap = 0.15;
  addStatCard(slide, ShapeType, vertical ? 0.45 : 0.65, statY, statW, 1.12, 'Confirmed facts', String(model.data.facts.length), COLORS.aqua);
  addStatCard(slide, ShapeType, vertical ? 0.45 + statW + gap : 0.65 + statW + gap, statY, statW, 1.12, 'Sources', String(model.data.sources.length), COLORS.blue);
  addStatCard(slide, ShapeType, vertical ? 0.45 + (statW + gap) * 2 : 0.65 + (statW + gap) * 2, statY, statW, 1.12, 'Unverified claims', String(Array.isArray(model.data.visual.claims) ? model.data.visual.claims.length : 0), COLORS.orange);
  addBox(slide, ShapeType, vertical ? 0.45 : 9.45, vertical ? 5.95 : 1.02, vertical ? 6.6 : 3.2, vertical ? 3.4 : 5.05, COLORS.softBlue, true, 'C9DDF7');
  addText(slide, 'Editorial note', { x: vertical ? 0.7 : 9.7, y: vertical ? 6.22 : 1.32, w: vertical ? 1.5 : 1.4, h: 0.25 }, { fontSize: 11, bold: true, color: COLORS.blue });
  addBullets(slide, model.bullets.slice(0, 4), { x: vertical ? 0.7 : 9.7, y: vertical ? 6.62 : 1.78, w: vertical ? 5.95 : 2.65, h: vertical ? 2.35 : 3.75 }, { fontSize: vertical ? 13 : 12 });
}

function renderOverview(slide, ShapeType, model, vertical) {
  addTitle(slide, model.headline, vertical);
  const y = vertical ? 2.05 : 2.05;
  const w = vertical ? 6.6 : 3.78;
  const gap = vertical ? 0.18 : 0.28;
  const h = vertical ? 2.02 : 2.95;
  const xs = vertical ? [0.45, 0.45, 0.45] : [0.65, 0.65 + w + gap, 0.65 + (w + gap) * 2];
  const ys = vertical ? [y, y + h + gap, y + (h + gap) * 2] : [y, y, y];
  const cards = [
    ['What happened', model.narration || 'No summary yet', COLORS.softBlue, COLORS.blue],
    ['Confirmed scope', model.data.facts.length ? `${model.data.facts.length} facts with source citations` : 'No confirmed facts yet', COLORS.softAqua, COLORS.aqua],
    ['Distribution scope', model.bullets[0] || 'No audience or distribution scope provided', COLORS.softOrange, COLORS.orange],
  ];
  cards.forEach(([label, text, fill, tone], i) => {
    addBox(slide, ShapeType, xs[i], ys[i], w, h, fill, true, tone);
    addText(slide, label, { x: xs[i] + 0.22, y: ys[i] + 0.22, w: w - 0.44, h: 0.28 }, { fontSize: 12, bold: true, color: tone });
    addText(slide, truncateForSlide(text, vertical ? 180 : 104).text, { x: xs[i] + 0.22, y: ys[i] + 0.7, w: w - 0.44, h: h - 0.92 }, { fontSize: vertical ? 15 : 14, breakLine: true, valign: 'top' });
  });
}

async function renderBenchmarkChart(benchmarks, width, height) {
  if (!benchmarks.length) return null;
  const valid = benchmarks.filter((item) => Number.isFinite(Number(item?.value)) && item?.model && item?.metric);
  if (valid.length < 2) return null;
  const echartsModule = await import('echarts');
  const echarts = echartsModule.default ?? echartsModule;
  const instance = echarts.init(null, null, { renderer: 'svg', ssr: true, width, height });
  const categories = valid.map((item) => `${item.model} · ${item.metric}`);
  const values = valid.map((item) => Number(item.value));
  instance.setOption({
    animation: false,
    backgroundColor: '#FFFFFF',
    title: { text: String(benchmarks[0]?.metric ?? 'Evaluation metric'), left: 20, top: 8, textStyle: { fontSize: 24, color: '#191919' } },
    grid: { left: 240, right: 80, top: 70, bottom: 55 },
    xAxis: { type: 'value', axisLine: { lineStyle: { color: '#C2C2C2' } }, splitLine: { lineStyle: { color: '#E7E7E7' } }, axisLabel: { color: '#666666', fontSize: 22 } },
    yAxis: { type: 'category', data: categories, axisLine: { lineStyle: { color: '#C2C2C2' } }, axisLabel: { color: '#191919', fontSize: 24, width: 215, overflow: 'break' } },
    series: [{ type: 'bar', data: values, barMaxWidth: 28, itemStyle: { color: '#257DE0', borderRadius: [0, 4, 4, 0] }, label: { show: true, position: 'right', color: '#191919', fontSize: 26, formatter: '{c}' } }],
  });
  const svg = instance.renderToSVGString();
  instance.dispose();
  const sharpModule = await import('sharp');
  const sharp = sharpModule.default ?? sharpModule;
  return sharp(Buffer.from(svg)).png().toBuffer();
}

function addImageBuffer(slide, buffer, box) {
  slide.addImage({ data: `data:image/png;base64,${buffer.toString('base64')}`, ...box });
}

function renderComparison(slide, ShapeType, model, vertical, chartBuffer) {
  addTitle(slide, model.headline, vertical);
  const box = vertical ? { x: 0.45, y: 2.08, w: 6.6, h: 4.2 } : { x: 0.65, y: 2.0, w: 8.45, h: 4.25 };
  if (chartBuffer) {
    addBox(slide, ShapeType, box.x, box.y, box.w, box.h, COLORS.paper, true, COLORS.line);
    addImageBuffer(slide, chartBuffer, { x: box.x + 0.12, y: box.y + 0.12, w: box.w - 0.24, h: box.h - 0.24 });
  } else {
    addUnknown(slide, ShapeType, box);
  }
  const noteX = vertical ? 0.45 : 9.45;
  const noteY = vertical ? 6.55 : 2.0;
  const noteW = vertical ? 6.6 : 3.2;
  const noteH = vertical ? 2.4 : 4.25;
  addBox(slide, ShapeType, noteX, noteY, noteW, noteH, COLORS.softViolet, true, 'DDD4FF');
  addText(slide, chartBuffer ? 'Chart notes' : 'Data boundaries', { x: noteX + 0.22, y: noteY + 0.24, w: noteW - 0.44, h: 0.28 }, { fontSize: 12, bold: true, color: COLORS.violet });
  addText(slide, chartBuffer ? 'Charts use only cited, comparable benchmarks from the report. Consult original sources for model versions and test conditions.' : 'The report has no comparable observed benchmarks. This page retains unknown values rather than inventing numbers.', { x: noteX + 0.22, y: noteY + 0.75, w: noteW - 0.44, h: noteH - 0.96 }, { fontSize: 13, breakLine: true, valign: 'top' });
}

function renderCoreNumber(slide, ShapeType, model, vertical) {
  addTitle(slide, model.headline, vertical);
  const value = model.data.visual.value ?? model.data.visual.number ?? 'N/A';
  const unit = model.data.visual.unit ? String(model.data.visual.unit) : '';
  const box = vertical ? { x: 0.45, y: 2.1, w: 6.6, h: 3.0 } : { x: 0.65, y: 1.98, w: 5.1, h: 3.6 };
  addBox(slide, ShapeType, box.x, box.y, box.w, box.h, COLORS.navy, true, COLORS.navy);
  addText(slide, String(value), { x: box.x + 0.35, y: box.y + 0.42, w: box.w - 0.7, h: box.h - 1.2 }, { fontSize: vertical ? 54 : 60, bold: true, color: COLORS.paper });
  if (unit) addText(slide, unit, { x: box.x + 0.38, y: box.y + box.h - 0.72, w: box.w - 0.76, h: 0.3 }, { fontSize: 15, color: 'BBD5F6' });
  const right = vertical ? { x: 0.45, y: 5.48, w: 6.6, h: 3.5 } : { x: 6.1, y: 1.98, w: 6.55, h: 3.6 };
  addBox(slide, ShapeType, right.x, right.y, right.w, right.h, COLORS.softBlue, true, 'C9DDF7');
  addText(slide, 'Interpretation', { x: right.x + 0.28, y: right.y + 0.25, w: 1, h: 0.25 }, { fontSize: 12, bold: true, color: COLORS.blue });
  addBullets(slide, model.bullets, { x: right.x + 0.28, y: right.y + 0.72, w: right.w - 0.56, h: right.h - 0.92 }, { fontSize: vertical ? 14 : 14 });
}

function renderTechnical(slide, ShapeType, model, vertical) {
  addTitle(slide, model.headline, vertical);
  const items = Array.isArray(model.data.visual.steps) ? model.data.visual.steps : model.bullets;
  const steps = items.length ? items : ['Technical details not provided'];
  const gap = 0.22;
  const cardW = vertical ? 6.6 : (12.0 - gap * 2) / 3;
  const cardH = vertical ? 1.35 : 3.75;
  steps.slice(0, 6).forEach((item, index) => {
    const col = vertical ? 0 : index % 3;
    const row = vertical ? index : Math.floor(index / 3);
    const x = vertical ? 0.45 : 0.65 + col * (cardW + gap);
    const y = vertical ? 2.0 + row * (cardH + gap) : 2.0 + row * (cardH + gap);
    addBox(slide, ShapeType, x, y, cardW, cardH, index % 2 ? COLORS.softAqua : COLORS.paper, true, index % 2 ? 'BDEFE3' : COLORS.line);
    addText(slide, String(index + 1).padStart(2, '0'), { x: x + 0.22, y: y + 0.22, w: 0.45, h: 0.25 }, { fontSize: 13, bold: true, color: COLORS.aqua });
    addText(slide, truncateForSlide(item, vertical ? 118 : 80).text, { x: x + 0.22, y: y + 0.7, w: cardW - 0.44, h: cardH - 0.88 }, { fontSize: vertical ? 14 : 13, breakLine: true, valign: 'top' });
  });
}

function renderTimeline(slide, ShapeType, model, vertical) {
  addTitle(slide, model.headline, vertical);
  const entries = model.data.timeline;
  if (!entries.length) {
    addUnknown(slide, ShapeType, vertical ? { x: 0.45, y: 2.05, w: 6.6, h: 5.5 } : { x: 0.65, y: 2.0, w: 12.0, h: 4.2 }, 'Unknown · No timeline in the report');
    return;
  }
  const shown = entries.slice(0, vertical ? 7 : 6);
  shown.forEach((entry, index) => {
    const label = entry.date || entry.time || entry.timestamp || `Step ${index + 1}`;
    const text = entry.text || entry.title || entry.description || 'No step description provided';
    if (vertical) {
      const y = 2.0 + index * 1.18;
      addLine(slide, ShapeType, 0.85, y + 0.28, 0, 0.78, COLORS.blue, 1.4);
      slide.addShape(slide.__shapeType(ShapeType, 'ellipse'), { x: 0.7, y: y + 0.18, w: 0.3, h: 0.3, fill: { color: COLORS.blue }, line: { color: COLORS.paper, width: 1 } });
      addText(slide, String(label), { x: 1.22, y, w: 1.4, h: 0.28 }, { fontSize: 11, bold: true, color: COLORS.blue });
      addText(slide, truncateForSlide(text, 105).text, { x: 2.55, y, w: 4.4, h: 0.55 }, { fontSize: 13, breakLine: true, valign: 'top' });
    } else {
      const x = 0.85 + index * 2.0;
      addLine(slide, ShapeType, x + 0.22, 3.0, 1.55, 0, COLORS.blue, 1.4);
      slide.addShape(slide.__shapeType(ShapeType, 'ellipse'), { x, y: 2.84, w: 0.32, h: 0.32, fill: { color: COLORS.blue }, line: { color: COLORS.paper, width: 1 } });
      addText(slide, String(label), { x, y: 2.18, w: 1.7, h: 0.36 }, { fontSize: 11, bold: true, color: COLORS.blue, align: 'center' });
      addText(slide, truncateForSlide(text, 72).text, { x: x - 0.2, y: 3.35, w: 1.9, h: 1.32 }, { fontSize: 11, breakLine: true, valign: 'top', align: 'center' });
    }
  });
}

function renderPricing(slide, ShapeType, model, vertical) {
  addTitle(slide, model.headline, vertical);
  const plans = Array.isArray(model.data.visual.plans) ? model.data.visual.plans : (Array.isArray(model.data.visual.pricing) ? model.data.visual.pricing : []);
  if (!plans.length) {
    addUnknown(slide, ShapeType, vertical ? { x: 0.45, y: 2.05, w: 6.6, h: 5.4 } : { x: 0.65, y: 2.0, w: 12.0, h: 4.2 }, 'Unknown · No pricing data in the report');
    return;
  }
  const cols = Math.min(plans.length, vertical ? 2 : 4);
  const cardW = vertical ? 3.2 : (12.0 - (cols - 1) * 0.24) / cols;
  plans.slice(0, cols).forEach((plan, index) => {
    const x = vertical ? 0.45 + (index % 2) * 3.4 : 0.65 + index * (cardW + 0.24);
    const y = vertical ? 2.1 + Math.floor(index / 2) * 2.95 : 2.0;
    const name = plan.name || plan.title || `Plan ${index + 1}`;
    const price = plan.price ?? plan.amount ?? 'Not provided';
    addBox(slide, ShapeType, x, y, cardW, 2.35, index === 0 ? COLORS.softBlue : COLORS.paper, true, index === 0 ? 'C9DDF7' : COLORS.line);
    addText(slide, truncateForSlide(name, 32).text, { x: x + 0.2, y: y + 0.2, w: cardW - 0.4, h: 0.35 }, { fontSize: 15, bold: true, color: COLORS.navy });
    addText(slide, String(price), { x: x + 0.2, y: y + 0.72, w: cardW - 0.4, h: 0.52 }, { fontSize: 25, bold: true, color: index === 0 ? COLORS.blue : COLORS.ink });
    const detail = Array.isArray(plan.features) ? plan.features.join(' · ') : (plan.description || 'Conditions not provided');
    addText(slide, truncateForSlide(detail, 80).text, { x: x + 0.2, y: y + 1.45, w: cardW - 0.4, h: 0.68 }, { fontSize: 11, breakLine: true, valign: 'top', color: COLORS.muted });
  });
}

function renderDemo(slide, ShapeType, model, vertical) {
  addTitle(slide, model.headline, vertical);
  const steps = Array.isArray(model.data.visual.steps) ? model.data.visual.steps : model.bullets;
  if (!steps.length) {
    addUnknown(slide, ShapeType, vertical ? { x: 0.45, y: 2.05, w: 6.6, h: 4.8 } : { x: 0.65, y: 2.0, w: 12.0, h: 4.2 }, 'Unknown · No demonstration steps provided');
    return;
  }
  steps.slice(0, 6).forEach((step, index) => {
    const x = vertical ? 0.45 : 0.82 + (index % 3) * 4.0;
    const y = vertical ? 2.0 + index * 1.05 : 2.2 + Math.floor(index / 3) * 2.0;
    const w = vertical ? 6.6 : 3.4;
    addBox(slide, ShapeType, x, y, w, 1.18, index % 2 ? COLORS.softAqua : COLORS.softBlue, true, index % 2 ? 'BDEFE3' : 'C9DDF7');
    addText(slide, `${index + 1}`, { x: x + 0.22, y: y + 0.22, w: 0.32, h: 0.32 }, { fontSize: 15, bold: true, color: index % 2 ? COLORS.aqua : COLORS.blue });
    addText(slide, truncateForSlide(step, vertical ? 104 : 55).text, { x: x + 0.72, y: y + 0.2, w: w - 0.92, h: 0.72 }, { fontSize: 13, breakLine: true, valign: 'top' });
  });
}

function renderImpact(slide, ShapeType, model, vertical) {
  addTitle(slide, model.headline, vertical);
  const columns = [
    ['Market impact', model.data.market, COLORS.softOrange, COLORS.orange],
    ['Audience impact', model.data.audience, COLORS.softBlue, COLORS.blue],
  ];
  columns.forEach(([label, items, fill, tone], index) => {
    const x = vertical ? 0.45 : 0.65 + index * 6.25;
    const y = vertical ? 2.05 + index * 3.55 : 2.0;
    const w = vertical ? 6.6 : 5.75;
    const h = vertical ? 3.0 : 4.2;
    addBox(slide, ShapeType, x, y, w, h, fill, true, tone);
    addText(slide, label, { x: x + 0.24, y: y + 0.26, w: w - 0.48, h: 0.3 }, { fontSize: 14, bold: true, color: tone });
    addBullets(slide, items, { x: x + 0.24, y: y + 0.82, w: w - 0.48, h: h - 1.05 }, { fontSize: 14 });
  });
}

function renderSummary(slide, ShapeType, model, vertical) {
  addTitle(slide, model.headline, vertical);
  const box = vertical ? { x: 0.45, y: 2.08, w: 6.6, h: 3.0 } : { x: 0.65, y: 2.0, w: 7.2, h: 3.4 };
  addBox(slide, ShapeType, box.x, box.y, box.w, box.h, COLORS.navy, true, COLORS.navy);
  addText(slide, truncateForSlide(model.narration || 'Summary pending', vertical ? 230 : 180).text, { x: box.x + 0.32, y: box.y + 0.36, w: box.w - 0.64, h: box.h - 0.7 }, { fontSize: vertical ? 20 : 21, bold: true, color: COLORS.paper, breakLine: true, valign: 'top' });
  const side = vertical ? { x: 0.45, y: 5.45, w: 6.6, h: 3.2 } : { x: 8.18, y: 2.0, w: 4.47, h: 3.4 };
  addBox(slide, ShapeType, side.x, side.y, side.w, side.h, COLORS.softAqua, true, 'BDEFE3');
  addText(slide, 'Next steps', { x: side.x + 0.25, y: side.y + 0.25, w: side.w - 0.5, h: 0.3 }, { fontSize: 13, bold: true, color: COLORS.aqua });
  addBullets(slide, model.bullets.length ? model.bullets : ['Continue verification using sources and explicit unknowns'], { x: side.x + 0.25, y: side.y + 0.8, w: side.w - 0.5, h: side.h - 1.05 }, { fontSize: 13 });
}

function renderScene(slide, ShapeType, model, vertical, chartBuffer) {
  slide.background = { color: COLORS.canvas };
  slide.__shapeType = (types, name) => shapeType(types, name);
  addHeader(slide, ShapeType, model, vertical);
  switch (model.layout) {
    case 'breaking_news': return renderBreaking(slide, ShapeType, model, vertical);
    case 'overview': return renderOverview(slide, ShapeType, model, vertical);
    case 'comparison': return renderComparison(slide, ShapeType, model, vertical, chartBuffer);
    case 'core_number': return renderCoreNumber(slide, ShapeType, model, vertical);
    case 'technical': return renderTechnical(slide, ShapeType, model, vertical);
    case 'timeline': return renderTimeline(slide, ShapeType, model, vertical);
    case 'pricing': return renderPricing(slide, ShapeType, model, vertical);
    case 'demo': return renderDemo(slide, ShapeType, model, vertical);
    case 'impact': return renderImpact(slide, ShapeType, model, vertical);
    case 'summary': return renderSummary(slide, ShapeType, model, vertical);
    default: return renderOverview(slide, ShapeType, model, vertical);
  }
}

function coverSvg(title, summary, width, height) {
  const esc = (value) => String(value ?? '').replace(/&/gu, '&amp;').replace(/</gu, '&lt;').replace(/>/gu, '&gt;').replace(/"/gu, '&quot;');
  const wrap = (text, chars, count) => {
    const points = Array.from(String(text ?? '').replace(/\s+/gu, ' '));
    const lines = [];
    for (let i = 0; i < Math.min(points.length, chars * count); i += chars) lines.push(points.slice(i, i + chars).join(''));
    if (points.length > chars * count) lines[lines.length - 1] = lines.at(-1).slice(0, -1) + '…';
    return lines;
  };
  const titleLines = wrap(title, Math.floor(width * 0.70 / (height * 0.08)), 3);
  const summaryLines = wrap(summary, Math.floor(width * 0.70 / (height * 0.032)), 3);
  const titleSpans = titleLines.map((line, i) => `<tspan x="${Math.round(width * 0.18)}" y="${Math.round(height * (0.35 + i * 0.10))}">${esc(line)}</tspan>`).join('');
  const summarySpans = summaryLines.map((line, i) => `<tspan x="${Math.round(width * 0.18)}" y="${Math.round(height * (0.68 + i * 0.05))}">${esc(line)}</tspan>`).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
  <rect width="${width}" height="${height}" fill="#11243A"/>
  <rect x="0" y="0" width="${Math.round(width * 0.14)}" height="${height}" fill="#257DE0"/>
  <circle cx="${Math.round(width * 0.84)}" cy="${Math.round(height * 0.18)}" r="${Math.round(height * 0.11)}" fill="#00B894" opacity="0.9"/>
  <circle cx="${Math.round(width * 0.91)}" cy="${Math.round(height * 0.31)}" r="${Math.round(height * 0.055)}" fill="#F47230" opacity="0.95"/>
  <text x="${Math.round(width * 0.18)}" y="${Math.round(height * 0.22)}" fill="#9BC8F5" font-family="Noto Sans SC, Inter, sans-serif" font-size="${Math.round(height * 0.035)}" font-weight="700" letter-spacing="3">SIGNALDESK / RESEARCH BRIEF</text>
  <text x="${Math.round(width * 0.18)}" y="${Math.round(height * 0.51)}" fill="#FFFFFF" font-family="Noto Sans SC, Inter, sans-serif" font-size="${Math.round(height * 0.08)}" font-weight="800">${titleSpans}</text>
  <text x="${Math.round(width * 0.18)}" y="${Math.round(height * 0.68)}" fill="#D6E5F6" font-family="Noto Sans SC, Inter, sans-serif" font-size="${Math.round(height * 0.032)}">${summarySpans}</text>
  <text x="${Math.round(width * 0.18)}" y="${Math.round(height * 0.88)}" fill="#9BC8F5" font-family="Noto Sans SC, Inter, sans-serif" font-size="${Math.round(height * 0.026)}">Evidence first · Unknowns stay unknown · Sources are provided in the report</text>
</svg>`;
}

async function writeCover(input, outDir) {
  const sharpModule = await import('sharp');
  const sharp = sharpModule.default ?? sharpModule;
  const coverPath = resolveOutputFile(outDir, 'assets/cover.png');
  const svg = coverSvg(input.plan.title, input.report.summary, 1600, 900);
  await sharp(Buffer.from(svg)).png().toFile(coverPath);
  return coverPath;
}

async function createDeck({ input, variant, outDir, vertical, chartBuffer, coverPath }) {
  const pptxModule = await import('pptxgenjs');
  const PptxGenJS = pptxModule.default ?? pptxModule;
  const pptx = new PptxGenJS();
  const width = vertical ? 7.5 : 13.333;
  const height = vertical ? 13.333 : 7.5;
  if (vertical) {
    pptx.defineLayout({ name: 'SIGNAL_PORTRAIT', width, height });
    pptx.layout = 'SIGNAL_PORTRAIT';
  } else {
    pptx.defineLayout({ name: 'SIGNAL_LANDSCAPE', width, height });
    pptx.layout = 'SIGNAL_LANDSCAPE';
  }
  pptx.author = 'SignalDesk';
  pptx.subject = 'Research brief';
  pptx.title = input.plan.title;
  pptx.company = 'SignalDesk';
  pptx.lang = 'zh-CN';
  pptx.theme = { headFontFace: FONT_CN, bodyFontFace: FONT_CN, lang: 'zh-CN' };
  const ShapeType = PptxGenJS.ShapeType ?? pptx.ShapeType;
  if (coverPath) {
    // Reflow slide covers proportionally as editable elements rather than stretching a landscape cover bitmap.
    const cover = pptx.addSlide();
    const coverModel = buildSlideModel({ layout: 'breaking_news', headline: input.plan.title,
      narration: input.report.summary, source_ids: (input.report.sources ?? []).map(s => s.id),
      bullets: [], duration_seconds: 0 }, input.report, 'Research brief');
    renderScene(cover, ShapeType, coverModel, vertical, null);
  }
  for (const scene of variant.scenes) {
    const model = buildSlideModel(scene, input.report, variant.duration_seconds === 90 ? '90s' : `${variant.duration_seconds}s`);
    const slide = pptx.addSlide();
    renderScene(slide, ShapeType, model, vertical, chartBuffer);
  }
  const relative = vertical ? 'presentation/portrait.pptx' : 'presentation/landscape.pptx';
  const output = resolveOutputFile(outDir, relative);
  await pptx.writeFile({ fileName: output });
  return output;
}

function parseArgs(argv) {
  const args = { variant: '90s' };
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === '--input') args.input = argv[++i];
    else if (token === '--out') args.out = argv[++i];
    else if (token === '--variant') args.variant = argv[++i];
    else if (token === '--help' || token === '-h') args.help = true;
    else throw new Error(`Unknown argument: ${token}`);
  }
  return args;
}

async function statFile(filePath, kind, mediaType) {
  const stat = await fs.stat(filePath);
  return { kind, path: path.resolve(filePath), media_type: mediaType, size: stat.size };
}

export async function renderBundle(inputPath, outPath, requestedVariant = '90s') {
  if (!path.isAbsolute(inputPath) || !path.isAbsolute(outPath)) throw new Error('input and out must use absolute paths');
  const input = validateInput(JSON.parse(await fs.readFile(inputPath, 'utf8')));
  const variant = selectVariant(input.plan, requestedVariant);
  const outDir = path.resolve(outPath);
  if (outDir === path.parse(outDir).root) throw new Error('The filesystem root must not be used as the output directory');
  await fs.mkdir(resolveOutputFile(outDir, 'presentation'), { recursive: true });
  await fs.mkdir(resolveOutputFile(outDir, 'assets'), { recursive: true });
  const coverPath = await writeCover(input, outDir);
  const validBenchmarks = comparableBenchmarks(input.report);
  const chartBuffer = validBenchmarks.length ? await renderBenchmarkChart(validBenchmarks, 1200, 620) : null;
  const landscape = await createDeck({ input, variant, outDir, vertical: false, chartBuffer, coverPath });
  const portrait = await createDeck({ input, variant, outDir, vertical: true, chartBuffer, coverPath });
  const files = [
    await statFile(landscape, 'presentation_landscape', MEDIA.pptx),
    await statFile(portrait, 'presentation_portrait', MEDIA.pptx),
    await statFile(coverPath, 'cover', MEDIA.png),
  ];
  if (chartBuffer) {
    const chartPath = resolveOutputFile(outDir, 'assets/benchmark-comparison.png');
    await fs.writeFile(chartPath, chartBuffer);
    files.push(await statFile(chartPath, 'benchmark_chart', MEDIA.png));
  }
  return { files };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (args.help) {
    process.stderr.write('Usage: node renderer/render.mjs --input /absolute/input.json --out /absolute/outputdir [--variant 90s]\n');
    return;
  }
  if (!args.input || !args.out) throw new Error('--input and --out are required');
  const result = await renderBundle(args.input, args.out, args.variant);
  process.stdout.write(`${JSON.stringify(result)}\n`);
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isMain) {
  main().catch((error) => {
    process.stderr.write(`Render failed: ${error instanceof Error ? error.message : String(error)}\n`);
    process.exitCode = 1;
  });
}
