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

  it('두 조각으로 나뉘어 도착한 값도 지운다', () => {
    const kept = run(
      `process.stdout.write('cookie: a=ma'); setTimeout(() => process.stdout.write('de-up\\n끝'), 200);`,
      true,
    );
    expect(kept.text).toBe('cookie: [removed]\n끝\n');
  });
});
