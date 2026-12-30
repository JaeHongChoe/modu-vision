import { readFileSync, readdirSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';
import { release } from './messages.release';

const SRC = import.meta.dirname;
const REPO = join(SRC, '../..');
const text = (path: string) => readFileSync(join(REPO, path), 'utf8');

/** 설계 7.3절: 굵은 줄이 둘 곳을, 그 아래 인용이 문장을 적는다. */
const design = text('docs/rebuild/design-release-locks-2026-12-23.md')
  .split('\n## 7.3 ')[1]!
  .split('\n# 8.')[0]!;
const agreed = design
  .split('\n**')
  .slice(1)
  .map((part) => ({
    title: part.split('**')[0]!,
    sentences: part
      .split('\n')
      .filter((row) => row.startsWith('> '))
      .map((row) => row.slice(2)),
  }));
const block = (word: string) => {
  const found = agreed.filter((b) => b.title.includes(word));
  expect(found, word).toHaveLength(1);
  return found[0]!.sentences;
};
/** 제목 바로 다음 문단. */
const first = (path: string, heading?: string) => {
  const body = text(path);
  const from = heading ? body.split(`\n${heading}\n`)[1]! : body.slice(body.indexOf('\n') + 1);
  return from.trim().split('\n\n')[0]!;
};

describe('이번 버전이 제공하지 않는 것의 문장', () => {
  it('화면의 문장이 서버의 문장과 글자까지 같다', () => {
    const server = text('backend/release_gate.py');
    const value = (name: string) => server.match(new RegExp(`^${name} = "(.*)"$`, 'm'))?.[1];
    expect(value('LINE_MESSAGE')).toBe(release.line);
    expect(value('AUTOMATIC_PASS_MESSAGE')).toBe(release.automaticPass);
  });

  it('T7: 라인 연결 설명서의 첫 문단이 설계 7.3절의 문장이다', () => {
    const [line] = block('line-connection.md');
    expect(line).toContain(release.line);
    for (const slug of ['line-connection', 'commissioning', 'line-response'])
      expect(first(`docs/manual/${slug}.md`), slug).toBe(line);
    expect(first('docs/manual/administrator.md', '## 4. 라인 키와 장비 연결')).toBe(line);
    expect(text('README.md')).toContain(line!);
  });

  it('T12: 자동 합격 설명서의 자리마다 설계 7.3절의 문장이 있다', () => {
    const [pass] = block('auto-pass.md');
    expect(pass).toContain(release.automaticPass);
    expect(first('docs/manual/auto-pass.md')).toBe(pass);
    expect(first('docs/manual/pilot.md', '## 3. 사람이 모든 사진을 확인합니다')).toBe(pass);
    expect(first('docs/manual/limits.md', '## 1. 자동 판정과 출하')).toBe(pass);
    expect(first('docs/manual/drift-watch.md', '## 자동 합격 보류와 해제')).toContain(pass!);
  });

  it('업데이트 안내 다섯 문단이 세 곳에 차례로 있다', () => {
    const paragraphs = block('업데이트 안내');
    expect(paragraphs).toHaveLength(5);
    for (const path of [
      'docs/rebuild/update-notes-draft-2026-12-23.md',
      'docs/deploy.md',
      'docs/manual/administrator.md',
    ])
      expect(text(path), path).toContain(`\n\n${paragraphs.join('\n\n')}\n\n`);
    const [team] = block('shared-project-server.md');
    for (const path of ['docs/shared-project-server.md', 'docs/local-browser.md'])
      expect(first(path), path).toBe(team);
  });

  it('설명서는 자동 합격이 언제 열리는지 말하지 않는다', () => {
    // 평가표의 표본 수(97개)는 평가표가 스스로 내리는 결론의 기준이고, 대조 기록은 날짜가 박힌 기록이다.
    const own = new Set(['evaluation-sheet.md', 'verification-findings.md']);
    const wrong =
      /97개|127개|25일이 걸|자동 합격이 열리(는|기|려)|자동 합격을 시작합니다|남은 조건/;
    for (const name of readdirSync(join(REPO, 'docs/manual')).filter((n) => n.endsWith('.md')))
      if (!own.has(name)) expect(text(`docs/manual/${name}`), name).not.toMatch(wrong);
  });
});

/** 자동 합격을 여는 버전에서만 쓰는 문장. 닫힌 버전의 화면 시험이 이 문장이 보이지 않음을 따로 확인한다. */
const OFFERED_ONLY = [
  '을 충족한 상태에서 현장 불량 부품',
  ': 현장에서 확인한 불량으로 근거가 목표를 충족해 자동 합격을 열었습니다.',
  '재지정 후 확인이 끝날 때까지 합격 후보도 사람이 확인하십시오.',
  '자동 합격에는 시험 불량 사진',
];

describe('T12: 화면의 문장은 자동 합격이 열린다고 약속하지 않는다', () => {
  const files = (dir: string): string[] =>
    readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) return entry.name === 'fake' ? [] : files(path);
      return /\.tsx?$/.test(entry.name) && !/\.test\.|generated/.test(entry.name) ? [path] : [];
    });
  const promise =
    /때까지 (자동 합격|합격 후보)|전까지 자동 합격|자동 합격을 위해|자동 합격에는|자동 합격 조건을 확인|자동 합격이 열립니다|자동 합격을 허용하면|이후 버전|다음 버전/;

  it('여는 버전에서만 쓰는 문장 말고는 없다', () => {
    const found = files(SRC).flatMap((path) =>
      readFileSync(path, 'utf8')
        .replace(/\/\*[\s\S]*?\*\//g, '')
        .split('\n')
        .filter((row) => !row.trim().startsWith('//') && promise.test(row))
        .filter((row) => !OFFERED_ONLY.some((known) => row.includes(known)))
        .map((row) => `${relative(SRC, path)}: ${row.trim()}`),
    );
    expect(found).toEqual([]);
  });
});
