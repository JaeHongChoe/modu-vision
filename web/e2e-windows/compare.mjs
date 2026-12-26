// screens.spec.ts가 Windows와 Linux에서 잰 숫자를 나란히 놓는다. node e2e-windows/compare.mjs <결과 폴더>
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const folder = join(process.argv[2], 'screens');
const all = Object.fromEntries(
  readdirSync(folder).map((file) => {
    const { project, screens } = JSON.parse(readFileSync(join(folder, file), 'utf8'));
    return [project, screens];
  }),
);
const settings = [
  ...new Set(Object.keys(all).map((name) => name.split('-').slice(-2).join('-'))),
].sort();
const short = (text, n = 70) => (text.length > n ? text.slice(0, n) + '…' : text);
const fonts = (seen) =>
  Object.entries(seen.fonts)
    .sort((a, b) => b[1] - a[1])
    .map(([name, glyphs]) => `${name} ${glyphs}`)
    .join(', ');

for (const setting of settings) {
  const linux = all[`linux-${setting}`];
  for (const browser of ['edge', 'chrome']) {
    const screens = all[`screens-${browser}-${setting}`];
    if (!screens) continue;
    const first = screens['로그인'];
    console.log(`\n=== ${browser} ${setting}: window ${JSON.stringify(first.window)}`);
    console.log(`  widths of one sentence (15/400, 14/600, 26/700): ${first.widths.join(', ')}`);
    if (linux) console.log(`    on Linux: ${linux['로그인'].widths.join(', ')}`);
    for (const [name, seen] of Object.entries(screens)) {
      const other = linux?.[name];
      const base = new Map(other?.texts.map((text) => [text.key, text]) ?? []);
      const shared = seen.texts.filter((text) => base.has(text.key));
      const wraps = shared.filter((text) => text.lines !== base.get(text.key).lines);
      const same = new Set(other?.cut.map((text) => text.text) ?? []);
      console.log(
        `  ${name}: overflow ${seen.overflow}, outside ${seen.outside.length}, cut ${seen.cut.length}` +
          ` (Linux ${other?.cut.length ?? '-'}), sideways ${seen.sideways.length},` +
          ` wraps differently ${wraps.length} of ${shared.length}`,
      );
      if (seen.confirm) console.log(`    review as opened: ${JSON.stringify(seen.confirm)}`);
      if (other?.confirm) console.log(`    review on Linux: ${JSON.stringify(other.confirm)}`);
      if (browser !== 'edge') continue; // 두 브라우저는 같은 엔진이다. 목록은 한 번만 적는다
      if (setting.endsWith('-100')) {
        console.log(`    fonts: ${fonts(seen)}`);
        if (other) console.log(`    fonts on Linux: ${fonts(other)}`);
      }
      for (const control of seen.outside) console.log(`    OUTSIDE ${short(control)}`);
      for (const text of seen.cut)
        console.log(
          `    CUT ${short(text.text)} | by ${text.by} | other way to read it ${text.reachable} | on Linux too ${same.has(text.text)}`,
        );
      for (const text of wraps.slice(0, 25))
        console.log(
          `    WRAP ${base.get(text.key).lines} -> ${text.lines} ${short(text.key.replace(/^\d+#/, ''))}`,
        );
    }
    const edge = browser === 'chrome' && all[`screens-edge-${setting}`];
    if (edge) {
      const differs = Object.keys(screens).filter(
        (name) =>
          JSON.stringify(screens[name].widths) !== JSON.stringify(edge[name].widths) ||
          screens[name].cut.length !== edge[name].cut.length,
      );
      console.log(`  screens where Chrome differs from Edge: ${differs.join(', ') || 'none'}`);
    }
  }
}
