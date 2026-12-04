// Build the standalone page into dist-app/.
//
// The page uses undo-toast for its undo toasts. Until undo-toast is on npm, link a local
// checkout first, without saving it in package.json:
//   npm install --no-save <path to an undo-toast checkout, built>
import { spawnSync } from 'node:child_process';
import { copyFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
try {
  require.resolve('undo-toast/package.json');
} catch {
  console.error(
    'build:app needs undo-toast: `npm install --no-save undo-toast` once it is on npm, ' +
      'or `npm install --no-save <path to an undo-toast checkout>` until then.',
  );
  process.exit(1);
}
const r = spawnSync('npx', ['vite', 'build'], { stdio: 'inherit' });
if (r.status) process.exit(r.status);
// config.js is the host's: ship the default so the page works as built.
copyFileSync('app/config.js', 'dist-app/config.js');
