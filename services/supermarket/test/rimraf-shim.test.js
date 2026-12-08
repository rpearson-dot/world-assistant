'use strict';
// The stand-in for rimraf 3: removes a folder and everything in it, through the callback and sync calls the plugin uses,
// and nothing pulls in glob.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const rimraf = require('rimraf');

test('removes a folder with the callback call, options and all', async () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'wa-rr-'));
  fs.mkdirSync(path.join(d, 'a', 'b'), { recursive: true });
  fs.writeFileSync(path.join(d, 'a', 'b', 'x'), '1');
  await new Promise((resolve, reject) => rimraf(d, { maxBusyTries: 4 }, err => (err ? reject(err) : resolve())));
  assert.strictEqual(fs.existsSync(d), false);
});

test('removes a folder with the sync call, and a missing one is no error', () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'wa-rr-'));
  rimraf.sync(d);
  assert.strictEqual(fs.existsSync(d), false);
  rimraf.sync(d);
});

test('glob is not installed', () => {
  assert.throws(() => require.resolve('glob'));
});
