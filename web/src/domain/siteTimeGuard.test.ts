import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { Linter } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, expect, it } from 'vitest';
import { exceptions, rule, shared, type SiteTimeException } from '../../eslint.site-time.js';
import { siteText } from './siteTime';

const WEB = resolve(import.meta.dirname, '../..');
const linter = new Linter();

/** 규칙이 알린 곳: [함수, 무엇]. 기본은 예외 목록 없이 본다. */
function places(source: string, file = 'src/sample.tsx', list: SiteTimeException[] = []) {
  const messages = linter.verify(
    source,
    {
      files: ['**/*.{ts,tsx}'],
      languageOptions: { parser: tseslint.parser as Linter.Parser },
      plugins: { t: { rules: { clock: rule } } },
      rules: { 't/clock': ['error', list] },
      linterOptions: { reportUnusedDisableDirectives: false },
    },
    { filename: file },
  );
  const fatal = messages.find((m) => m.fatal);
  if (fatal) throw new Error(`${file}: ${fatal.message}`);
  return messages
    .filter((m) => m.ruleId === 't/clock')
    .map((m) => /^(.*?): .*\((.*)\)$/s.exec(m.message)!.slice(1, 3).reverse() as [string, string]);
}

function sources(dir: string): string[] {
  return readdirSync(join(WEB, dir), { withFileTypes: true }).flatMap((entry) => {
    const path = `${dir}/${entry.name}`;
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(path) && !/\.(test|test-d)\.tsx?$/.test(path) ? [path] : [];
  });
}

describe('화면의 시각을 지키는 규칙', () => {
  it('단위 시험의 브라우저 시계는 현장의 시계와 다르다 (vite.config.ts)', () => {
    const at = new Date('2026-12-23T21:08:00Z');
    expect([at.getDate(), at.getHours()]).toEqual([23, 16]);
    expect(siteText(at)).toBe('2026-12-24 06:08');
  });

  it('목록에 있는 곳만 남아 있고, 없어진 곳은 목록에 없다', () => {
    const found = new Set<string>();
    for (const file of sources('src')) {
      if (shared.includes(file)) continue;
      const text = readFileSync(join(WEB, file), 'utf8');
      for (const [where] of places(text, file)) found.add(`web/${file} ${where}`);
    }
    const listed = exceptions.filter((e) => !e.code).map((e) => `${e.file} ${e.function}`);
    expect([...found].sort()).toEqual([...listed].sort());
  }, 60_000);

  it('문법으로 드러나지 않는 곳도 아직 그 자리에 있다', () => {
    for (const entry of exceptions.filter((e) => e.code))
      expect(readFileSync(join(WEB, '..', entry.file), 'utf8'), entry.file).toContain(entry.code);
  });

  it.each([
    'at.getHours()',
    'at.getDate()',
    'at.getMonth() + 1',
    'at.setHours(0, 0, 0, 0)',
    'at.setDate(1)',
    'at?.getDay()',
    'at.toDateString()',
    'at.toLocaleDateString("ko-KR")',
    'at.toLocaleTimeString("ko-KR", { hour: "2-digit" })',
    'new Date(at).toLocaleString("ko-KR")',
    'at.toLocaleString("ko-KR", { dateStyle: "short" })',
    'at.toLocaleString("ko-KR", { timeZone: "UTC" })',
    'Intl.DateTimeFormat().resolvedOptions().timeZone',
    'new Intl.DateTimeFormat("ko-KR")',
    'new Date(2026, 11, 24)',
    'new Date(day + "T00:00:00")',
    'new Date(`${day}T08:00`)',
  ])('알린다: %s', (code) => {
    expect(places(`const show = (at, day) => ${code};`)).toHaveLength(1);
  });

  it.each([
    'at.getTime() - Date.now()',
    'at.getUTCDate()',
    'at.setUTCDate(1)',
    'at.toISOString()',
    'count.toLocaleString("ko-KR")',
    'count.toLocaleString("ko-KR", { maximumFractionDigits: 1 })',
    'new Date()',
    'new Date(at)',
    'new Date(day + "T00:00:00Z")',
    'new Date(Date.UTC(2026, 11, 24))',
    'setHours(24)',
    'Intl.NumberFormat("ko-KR")',
    'formatDateTime(at)',
  ])('알리지 않는다: %s', (code) => {
    expect(places(`const show = (at, day, count) => ${code};`)).toEqual([]);
  });

  it('감싸는 함수의 이름으로 예외를 찾고, 다른 함수에는 쓰지 않는다', () => {
    const source =
      'class Http { zone = Intl.DateTimeFormat(); at() { return x.getHours(); } }\n' +
      'function Panel() { const day = () => x.getDate(); return x.getDay(); }\n' +
      'const M = { when: (x) => x.getMonth() }; x.getHours();';
    expect(places(source).map(([where]) => where)).toEqual([
      'Http.zone',
      'Http.at',
      'Panel.day',
      'Panel',
      'M.when',
      '<module>',
    ]);
    const only: SiteTimeException = {
      file: 'web/src/sample.tsx',
      function: 'Panel.day',
      batch: 2,
      reason: '',
    };
    expect(places(source, 'src/sample.tsx', [only])).toHaveLength(5);
    expect(places(source, 'src/other.tsx', [only])).toHaveLength(6);
  });
});
