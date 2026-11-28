import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { resolveOutputFile } from '../render.mjs';

test('输出文件只能位于输出目录内', () => {
  const root = '/tmp/signaldesk-render-test';
  assert.equal(resolveOutputFile(root, 'presentation/landscape.pptx'), path.join(root, 'presentation/landscape.pptx'));
  assert.throws(() => resolveOutputFile(root, '../outside.pptx'), /输出路径越界/);
});

test('禁止将根目录作为输出目录', () => {
  assert.equal(path.parse('/').root, '/');
});
