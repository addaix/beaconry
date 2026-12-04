// Copy the components' stylesheet into dist (the `beaconry/styles.css` export).
import { copyFileSync, mkdirSync } from 'node:fs';
mkdirSync('dist', { recursive: true });
copyFileSync('src/styles.css', 'dist/styles.css');
