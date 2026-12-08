'use strict';
// rimraf 3's calls, with Node's own fs.rm (no glob: paths are removed as given, never expanded as patterns).
//   rimraf(path, [options], callback)   options.maxBusyTries: retries while the folder is busy
//   rimraf.sync(path)
const fs = require('fs');

function rimraf(p, options, cb) {
  if (typeof options === 'function') { cb = options; options = {}; }
  const retries = Math.max(0, Number((options && options.maxBusyTries) || 3));
  fs.rm(p, { recursive: true, force: true, maxRetries: retries, retryDelay: 100 }, err => { if (cb) cb(err || null); });
}

rimraf.sync = function sync(p) { fs.rmSync(p, { recursive: true, force: true }); };

module.exports = rimraf;
