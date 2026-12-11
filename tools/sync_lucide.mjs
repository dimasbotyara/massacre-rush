/**
 * Copy the Lucide SVG icons used by the game from node_modules into the repo.
 * Run `npm install` inside tools/ first. The SVGs are committed so that a
 * Python-only checkout (and the CI build) never needs Node.js.
 */
import { copyFileSync, existsSync, mkdirSync, readdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const source = join(root, 'tools', 'node_modules', 'lucide-static', 'icons');
const target = join(root, 'assets', 'ui', 'lucide');

// If an explicit list exists, only those icons are kept; otherwise sync all
// icons already present in the target folder.
const keep = existsSync(target) ? readdirSync(target).filter((f) => f.endsWith('.svg')) : [];
if (!existsSync(source)) {
  console.error('Missing tools/node_modules/lucide-static — run `npm install` in tools/ first.');
  process.exit(1);
}
mkdirSync(target, { recursive: true });
const names = keep.length ? keep : ['swords.svg', 'heart.svg', 'settings.svg', 'play.svg'];
for (const name of names) {
  const from = join(source, name);
  if (!existsSync(from)) {
    console.warn(`Icon not in lucide-static: ${name}`);
    continue;
  }
  copyFileSync(from, join(target, name));
}
console.log(`Synced ${names.length} Lucide SVG icons -> assets/ui/lucide/`);
