import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

/**
 * 전역 스타일 위생: 문자열로 쓴 className이 정의되지 않은 클래스를 가리키지 않고,
 * CSS가 토큰 밖의 색(#rrggbb)과 글자 크기(px)를 쓰지 않는다.
 * 새 화면이 "조립된 느낌"(정의 없는 .h3, 제각각의 색)을 다시 만드는 것을 막는다.
 */

const SRC = resolve(import.meta.dirname, '..');

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) walk(p, out);
    else out.push(p);
  }
  return out;
}
const files = walk(SRC);
const cssFiles = files.filter((f) => f.endsWith('.css'));
const sourceFiles = files.filter((f) => /\.tsx?$/.test(f) && !/\.(test|test-d)\.tsx?$/.test(f));
const stripComments = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '');

/** CSS 규칙의 선택자에 나오는 클래스 이름 */
function definedClasses(): Set<string> {
  const defined = new Set<string>();
  for (const f of cssFiles) {
    const css = stripComments(readFileSync(f, 'utf8'));
    for (const m of css.matchAll(/([^{}]+)\{/g)) {
      const prelude = m[1] ?? '';
      if (prelude.trimStart().startsWith('@')) continue;
      for (const c of prelude.matchAll(/(?<!\d)\.(-?[A-Za-z_][\w-]*)/g))
        defined.add(c[1] as string);
    }
  }
  return defined;
}

/** className={...} 또는 className="..." 안의 문자열 리터럴에서 클래스 이름을 모은다 */
function usedClasses(): Map<string, string> {
  const used = new Map<string, string>();
  for (const f of sourceFiles.filter((x) => x.endsWith('.tsx'))) {
    const src = readFileSync(f, 'utf8');
    for (const m of src.matchAll(/className=/g)) {
      const i = (m.index ?? 0) + m[0].length;
      let expr = '';
      if (src[i] === '"') {
        expr = src.slice(i, src.indexOf('"', i + 1) + 1);
      } else if (src[i] === '{') {
        let depth = 0;
        let j = i;
        for (; j < src.length; j++) {
          if (src[j] === '{') depth++;
          else if (src[j] === '}' && --depth === 0) break;
        }
        expr = src.slice(i, j + 1);
      }
      for (const lit of expr.matchAll(/(["'`])((?:(?!\1)[^\\]|\\.)*)\1/g)) {
        const text = lit[2] ?? '';
        if (text.includes('${')) continue; // 조립하는 이름은 알 수 없다
        for (const token of text.split(/\s+/)) {
          if (/^[A-Za-z_][\w-]*$/.test(token) && !used.has(token))
            used.set(token, relative(SRC, f));
        }
      }
    }
  }
  return used;
}

/**
 * 스타일 없이 표지로만 쓰는 이름 (시험의 선택자, 구역 표시). 이 시험을 만들 때 이미 있던 것만 적었다.
 * 새로 쓰는 이름은 CSS를 정의하거나, 정말 표지뿐이면 여기에 이유와 함께 더한다.
 * 정의 없이 쓰던 .h3·.h4 같은 실수는 이 목록에 넣지 않고 base.css에 정의했다.
 */
const ALLOWED_WITHOUT_CSS = new Set<string>([
  'OK',
  'admin',
  'admin-nav',
  'aligned-crop',
  'anomaly-review',
  'as-usage-tables',
  'carry-panel',
  'cmp-drop',
  'cmp-starters',
  'disk-card',
  'exchange-formats',
  'gpu-card',
  'inspection',
  'insufficient_validation',
  'mask-overlay',
  'model-delete',
  'next',
  'normalbox',
  'notfound',
  'oriented-judgment',
  'outputs',
  'package',
  'package-ready',
  'patch-evidence',
  'prev',
  'reading-data',
  'reading-result',
  'report-box',
  'result-figures', // 결과 확인의 `평가 수치` 접기: 브라우저 시험의 구역 표시
  'rotated-controls',
  'run-lifecycle',
  's2',
  's3',
  's4',
  'same',
  'search-form',
  'search-progress',
  'segmentation-review',
  'split-row',
  'synthesis-form',
  'synthesis-record',
  'synthesis-training',
  'synthetic-panel',
  'synthetic-preview',
  'todo',
  'unconfigured',
  'wait-note',
  'watch-entry',
]);

describe('전역 스타일 위생', () => {
  it('className 문자열이 정의되지 않은 클래스를 쓰지 않는다', () => {
    const defined = definedClasses();
    const missing = [...usedClasses()]
      .filter(([name]) => !defined.has(name) && !ALLOWED_WITHOUT_CSS.has(name))
      .map(([name, file]) => `${name} (${file})`);
    expect(missing).toEqual([]);
  });

  it('고정폭 글꼴 목록에도 Windows의 한글 글꼴이 있다 (없으면 옛 비트맵 글꼴인 굴림체로 그린다)', () => {
    const tokens = readFileSync(join(SRC, 'styles', 'tokens.css'), 'utf8');
    const mono = /--mono:([^;]+);/.exec(tokens)?.[1] ?? '';
    expect(mono).toMatch(/Consolas, 'Malgun Gothic', monospace/);
  });

  it('tokens.css 밖의 CSS에 색 리터럴(#rgb, #rrggbb)을 쓰지 않는다', () => {
    const offenders: string[] = [];
    for (const f of cssFiles) {
      if (f.endsWith('tokens.css')) continue;
      const css = stripComments(readFileSync(f, 'utf8'));
      for (const m of css.matchAll(/#[0-9a-fA-F]{3,8}\b/g))
        offenders.push(`${relative(SRC, f)}: ${m[0]}`);
    }
    expect(offenders).toEqual([]);
  });

  it('CSS의 글자 크기는 토큰이나 상대 단위만 쓴다', () => {
    const offenders: string[] = [];
    for (const f of cssFiles) {
      if (f.endsWith('tokens.css')) continue;
      const css = stripComments(readFileSync(f, 'utf8'));
      for (const m of css.matchAll(/font-size:\s*([^;]+);/g)) {
        const v = (m[1] ?? '').trim();
        if (/^\d+(\.\d+)?px$/.test(v)) offenders.push(`${relative(SRC, f)}: ${v}`);
      }
    }
    expect(offenders).toEqual([]);
  });
});
