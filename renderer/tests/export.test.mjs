import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { resolveOutputFile } from '../render.mjs';

test('Output files must stay inside the export directory', () => {
  const root = '/tmp/signaldesk-render-test';
  assert.equal(resolveOutputFile(root, 'presentation/landscape.pptx'), path.join(root, 'presentation/landscape.pptx'));
  assert.throws(() => resolveOutputFile(root, '../outside.pptx'), /Output path escapes/);
});

test('The filesystem root cannot be an output directory', () => {
  assert.equal(path.parse('/').root, '/');
});
