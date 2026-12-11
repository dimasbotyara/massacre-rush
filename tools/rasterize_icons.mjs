/**
 * Rasterize the committed Lucide SVG icons into white PNG sprites.
 *
 * Pygame cannot load SVG directly, so the game ships a small PNG cache next
 * to the SVG sources. At runtime `render.assets` tints these white sprites to
 * whatever colour the UI needs (and can fall back to CairoSVG for new icons).
 *
 * Usage: cd tools && npm install && npm run rasterize
 */
import { readdirSync, readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Resvg } from '@resvg/resvg-js';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const svgDir = join(root, 'assets', 'ui', 'lucide');
const pngDir = join(root, 'assets', 'ui', 'icons');
const SIZE = 96; // high enough for crisp downscaling in the HUD

mkdirSync(pngDir, { recursive: true });
let count = 0;
for (const file of readdirSync(svgDir).filter((f) => f.endsWith('.svg'))) {
  let svg = readFileSync(join(svgDir, file), 'utf8');
  // Lucide uses `currentColor`; resvg needs a concrete colour. White lets the
  // Python side tint the sprite with BLEND_RGBA_MULT.
  svg = svg.replaceAll('currentColor', '#ffffff');
  svg = svg.replace(/width="(\d+)"/, `width="${SIZE}"`).replace(/height="(\d+)"/, `height="${SIZE}"`);
  const resvg = new Resvg(svg, {
    fitTo: { mode: 'width', value: SIZE },
    background: 'rgba(0,0,0,0)',
  });
  writeFileSync(join(pngDir, file.replace(/\.svg$/, '.png')), resvg.render().asPng());
  count += 1;
}
console.log(`Rasterized ${count} icons at ${SIZE}px -> assets/ui/icons/`);
if (!existsSync(join(pngDir, 'swords.png'))) process.exit(1);
