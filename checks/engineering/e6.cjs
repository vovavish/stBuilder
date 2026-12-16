// File pipeline microbenchmark. "Cold" here means no derived GLB in this attempt,
// not a cold OS disk cache. The warm path verifies the SHA-256 of a stored GLB.
const { readFileSync, mkdirSync, writeFileSync } = require('node:fs');
const { join, resolve } = require('node:path');
const { performance } = require('node:perf_hooks');
const assert = require('node:assert/strict');
const { EngineeringStore } = require('../../st_builder_backend/dist/engineering/storage');
const { hash } = require('../../st_builder_backend/dist/engineering/contracts');
const base = resolve(__dirname, '../..');
const out = join(base, 'evidence-local', 'e6');
mkdirSync(out, { recursive: true });
process.chdir(join(base, 'st_builder_backend'));
process.env.ENGINEERING_STORE = join(base, '.local', 'bench-e6');
const store = new EngineeringStore();
const fixture = join(base, 'checks/step/fixtures');
const samples = JSON.parse(readFileSync(join(fixture, 'dimensions.json')));
async function test() {
  const results = [];
  const profile = await store.profile();
  for (let run = 1; run <= 5; run++)
    for (let i = 0; i < samples.length; i++) {
      const sample = samples[(i + run - 1) % samples.length];
      const { code, sha256, xyz_mm } = sample;
      const input = readFileSync(join(fixture, code + '.step'));
      assert.equal(hash(input), sha256);
      await store.save(input);
      const start = performance.now();
      const result = await store.convert(input, code + '.step');
      const total = performance.now() - start;
      const m = result.metrics;
      assert.equal(m.validation.numErrors, 0);
      assert(m.dimensions.every((x, i) => Math.abs(x - xyz_mm[i]) <= 0.5));
      const key = result.sha256;
      const ref = hash(readFileSync(join(base, 'checks/step/generated', code + '.glb')));
      assert.equal(key, ref);
      const warm = performance.now();
      await store.read(key);
      const warmMs = performance.now() - warm;
      const row = {
        at: new Date().toISOString(),
        code,
        run,
        profile,
        sha256,
        glb: key,
        triangles: m.triangles,
        bytes: result.bytes,
        totalMs: +total.toFixed(3),
        conversionMs: m.convertMs,
        readAndHashMs: +warmMs.toFixed(3),
        maxRSSKiB: m.maxRSSKiB,
        dimensions: m.dimensions,
        errors: m.validation.numErrors,
        warnings: m.validation.numWarnings,
      };
      results.push(row);
      writeFileSync(join(out, 'runs.json'), JSON.stringify(results, null, 2) + '\n');
      console.log(run, code, row.totalMs, row.readAndHashMs);
    }
}
test().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
