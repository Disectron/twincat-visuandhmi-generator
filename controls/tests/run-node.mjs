// run-node.mjs - run the unit tests of the 3D control with Node.js (version 18 or newer):
//     node controls/tests/run-node.mjs
// Add --list to only count the tests without running them.
// The exit code is 1 when a test fails. Without Node, use run.html (see ../run-3d-tests.cmd).
import { run } from './harness.js';
import './all.js';

if (process.argv.includes('--list')) {
    const { suites } = await import('./harness.js').then((h) => ({ suites: h.registered() }));
    let total = 0;
    for (const s of suites) { console.log(String(s.tests).padStart(5) + '  ' + s.name); total += s.tests; }
    console.log(String(total).padStart(5) + '  tests in ' + suites.length + ' groups (not run)');
} else {
    const result = await run((line) => console.log(line));
    console.log('\n' + result.passed + ' passed, ' + result.failed + ' failed, ' + result.total + ' total');
    process.exit(result.failed === 0 ? 0 : 1);
}
