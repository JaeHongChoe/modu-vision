import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

/**
 * 공개되는 CI 기록에 로그인을 식별하는 값이 남지 않는다 (scripts/ci/redact.mjs).
 * 값은 모두 시험이 지어낸 것이다.
 */
const REDACT = resolve(import.meta.dirname, '../../scripts/ci/redact.mjs');
const COOKIE =
  '__Host-mv-session=made-up-session; __Host-mv-csrf=made-up-form; other=made-up-other';
const PASSWORD = 'made-up lantern 12';

function run(script: string, filtered: boolean) {
  const command = ['-e', script];
  const args = filtered ? [REDACT, process.execPath, ...command] : command;
  const done = spawnSync(process.execPath, args, {
    cwd: resolve(import.meta.dirname, '..'),
    encoding: 'utf8',
    env: { ...process.env, MV_TEAM_TEST_PASSWORD: PASSWORD, FORCE_COLOR: '0' },
  });
  return { text: done.stdout + done.stderr, status: done.status };
}

describe.skipIf(process.platform === 'win32')('CI 기록 거르기', () => {
  // 닫힌 포트로 보내 실패하게 한다. Playwright는 보낸 머리글을 오류 문장에 적는다.
  const failing = `
    const { request } = require('@playwright/test');
    (async () => {
      const api = await request.newContext({ extraHTTPHeaders: {
        Cookie: ${JSON.stringify(COOKIE)}, 'X-CSRF-Token': 'made-up-token', Authorization: 'Bearer made-up-key' } });
      await api.get('http://127.0.0.1:9/thumbnail');
    })().catch((error) => { console.error(error.message); process.exit(7); });`;

  it('실패한 page.request의 쿠키와 토큰을 지우고 나머지와 종료 코드는 그대로 둔다', () => {
    const plain = run(failing, false);
    // 거르지 않으면 실제로 남는다. 도구가 달라져 이 줄이 실패하면 아래 시험은 아무것도 증명하지 못한다.
    for (const value of ['made-up-session', 'made-up-form', 'made-up-token', 'made-up-key'])
      expect(plain.text).toContain(value);
    const kept = run(failing, true);
    expect(kept.text).not.toContain('made-up');
    expect(kept.text).toContain('http://127.0.0.1:9/thumbnail');
    expect(kept.text).toMatch(/cookie: \[removed\]/i);
    expect([plain.status, kept.status]).toEqual([7, 7]);
  }, 60_000);

  it('입력한 글과 첫 계정의 비밀번호를 지우고 한글과 다른 글은 그대로 둔다', () => {
    const print = (lines: string[]) =>
      `for (const line of ${JSON.stringify(lines)}) process.stdout.write(line + '\\n')`;
    const kept = run(
      print([
        `  - locator.fill("typed (made-up) text") waiting for getByLabel`,
        `비밀번호는 ${PASSWORD} 입니다`,
        `set-cookie: a=made-up; Path=/`,
        `  "authorization": "Basic made-up",`,
        `await page.goto('/p/1/data') 사진 목록 통과`,
        `await box.fill(text);`,
      ]),
      true,
    );
    expect(kept.text).not.toContain('made-up');
    expect(kept.text).toContain(`await page.goto('/p/1/data') 사진 목록 통과\n`);
    expect(kept.text).toContain('await box.fill(text);\n');
    expect(kept.text).toContain('비밀번호는 [removed] 입니다\n');
    expect(kept.status).toBe(0);
  });

  it('올리는 보고서 파일도 같은 규칙으로 고치고 XML의 끝은 남긴다', () => {
    const folder = mkdtempSync(join(tmpdir(), 'ci-log-'));
    const report = join(folder, 'junit.xml');
    const text = [
      '<failure><![CDATA[',
      `  - cookie: ${COOKIE}`,
      '  - x-csrf-token: made-up-token]]></failure>',
      '<system-out>사진 목록</system-out>',
    ].join('\n');
    try {
      const done = spawnSync(
        process.execPath,
        [
          REDACT,
          '--file',
          report,
          '--file',
          join(folder, 'absent.xml'),
          process.execPath,
          '-e',
          `require('node:fs').writeFileSync(${JSON.stringify(report)}, ${JSON.stringify(text)}); process.exit(3);`,
        ],
        { encoding: 'utf8' },
      );
      expect(done.status).toBe(3);
      expect(readFileSync(report, 'utf8')).toBe(
        [
          '<failure><![CDATA[',
          '  - cookie: [removed]',
          '  - x-csrf-token: [removed]]]></failure>',
          '<system-out>사진 목록</system-out>',
        ].join('\n'),
      );
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  });

  // 실패한 단언은 받은 배열을 통째로 적는다: 짧으면 한 줄, 길면 여러 줄이다.
  const jar = [
    { name: '__Host-mv-session', value: 'made-up-session', domain: 'vision.test', path: '/' },
    { name: '__Host-mv-csrf', value: 'made-up "form" \\\\ end', domain: 'vision.test', path: '/' },
  ];
  it.each([
    ['toHaveLength', `expect(${JSON.stringify(jar)}).toHaveLength(3)`],
    [
      'toContainEqual',
      `expect(${JSON.stringify(jar)}).not.toContainEqual(expect.objectContaining({ name: '__Host-mv-session' }))`,
    ],
    ['toEqual', `expect(${JSON.stringify(jar)}).toEqual([])`],
  ])('단언이 적은 쿠키 객체의 값을 지운다: %s', (_, assertion) => {
    const script = `const { expect } = require('@playwright/test');
      try { ${assertion} } catch (error) { console.error(error.message); process.exit(1); }`;
    expect(run(script, false).text).toContain('made-up-session');
    const kept = run(script, true);
    expect(kept.text).not.toMatch(/made-up|form| end/);
    expect(kept.text).toContain('"name": "__Host-mv-session"');
    expect(kept.text).toContain('"value": "[removed]"');
    expect(kept.status).toBe(1);
  });

  it('여러 줄과 한 줄로 적은 쿠키 객체에서 값만 지우고 나머지는 남긴다', () => {
    const inspected = (depth: string) =>
      `const { inspect } = require('node:util'); console.log(${depth})`;
    const lines = run(inspected(`JSON.stringify(${JSON.stringify(jar)}, null, 2)`), true);
    expect(lines.text.split('\n').slice(0, 7)).toEqual([
      '[',
      '  {',
      '    "name": "__Host-mv-session",',
      '    "value": "[removed]",',
      '    "domain": "vision.test",',
      '    "path": "/"',
      '  },',
    ]);
    const line = run(inspected(`JSON.stringify(${JSON.stringify(jar)})`), true);
    expect(line.text).toBe(
      '[{"name":"__Host-mv-session","value":"[removed]","domain":"vision.test","path":"/"},' +
        '{"name":"__Host-mv-csrf","value":"[removed]","domain":"vision.test","path":"/"}]\n',
    );
    const escaped = run(inspected(`JSON.stringify(JSON.stringify(${JSON.stringify(jar)}))`), true);
    expect(escaped.text).not.toMatch(/made-up|form| end/);
    expect(escaped.text.match(/vision\.test/g)).toHaveLength(2);
    const node = run(inspected(`inspect(${JSON.stringify(jar)}, { breakLength: 40 })`), true);
    expect(node.text).not.toMatch(/made-up|form| end/);
    expect(node.text).toContain("name: '__Host-mv-session'");
  });

  it('요소와 함께 적힌 입력란의 글을 지운다', () => {
    const lines = [
      '    - locator resolved to <input id="pw" value="made-up" type="password"/>',
      '    - locator resolved to <input value="made-up "made-up" made-up',
      '      1) <input type="password" value="made-up"> aka getByLabel(\'비밀번호\')]]></failure>',
      '<property name="issue" value="made-up &quot;made-up&quot;"/>',
      '    - unexpected value "hidden" · 값 35 · "value": 35',
    ];
    const kept = run(
      `for (const line of ${JSON.stringify(lines)}) process.stdout.write(line + '\\n')`,
      true,
    );
    expect(kept.text.split('\n')).toEqual([
      '    - locator resolved to <input id="pw" value=[removed]',
      '    - locator resolved to <input value=[removed]',
      '      1) <input type="password" value=[removed]]]></failure>',
      '<property name="issue" value="[removed]"/>',
      '    - unexpected value "hidden" · 값 35 · "value": 35',
      '',
    ]);
  });

  it.each([
    [`{"user":"admin","csrf_token":"made-up"}`, `{"user":"admin","csrf_token":[removed]`],
    [`  csrfToken: 'made-up',`, `  csrfToken: [removed]`],
    [`{\\"csrf-token\\": \\"made-up\\"}`, `{\\"csrf-token\\": [removed]`],
    [`"{\\"cookie\\": \\"a=made-up\\"}"`, `"{\\"cookie\\": [removed]`],
    [`"{\\"X-CSRF-Token\\":\\"made-up\\"}"`, `"{\\"X-CSRF-Token\\":[removed]`],
  ])('JSON으로 적힌 토큰과 머리글을 지운다: %s', (line, left) => {
    expect(run(`process.stdout.write(${JSON.stringify(line)})`, true).text).toBe(left + '\n');
  });

  it('두 조각으로 나뉘어 도착한 값도 지운다', () => {
    const kept = run(
      `process.stdout.write('cookie: a=ma'); setTimeout(() => process.stdout.write('de-up\\n끝'), 200);`,
      true,
    );
    expect(kept.text).toBe('cookie: [removed]\n끝\n');
  });
});
