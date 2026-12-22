import { existsSync, mkdirSync, readdirSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { expect, test } from '@playwright/test';
import { Tour } from './tour';

/**
 * 한 번 띄운 서버와 브라우저로 화면을 하나씩 걸어 보는 도구. 순회의 부분을 새로 쓰거나 고칠 때만 쓴다.
 * MV_TOUR_DRIVE 폴더에 부분과 같은 모양의 파일(export default async (t) => …)을 넣으면 이름 순서로 실행한다.
 * `stop` 파일을 넣거나 시간이 다 되면 끝난다.
 */
const HERE = process.env.MV_TOUR_DRIVE;
test.skip(!HERE, 'MV_TOUR_DRIVE를 정했을 때만 돈다');

test('한 단계씩 걷기', async ({ browser }) => {
  const end = Date.now() + Number(process.env.MV_TOUR_MINUTES ?? 100) * 60_000;
  mkdirSync(join(HERE!, 'done'), { recursive: true });
  const t = new Tour(browser);
  let count = 0;
  while (Date.now() < end && !existsSync(join(HERE!, 'stop'))) {
    const next = readdirSync(HERE!)
      .filter((f) => f.endsWith('.ts'))
      .sort()[0];
    if (!next) {
      await new Promise((r) => setTimeout(r, 700));
      continue;
    }
    const file = join(HERE!, 'done', `${Date.now()}-${++count}-${next}`);
    renameSync(join(HERE!, next), file);
    const started = Date.now();
    let result = 'ok';
    try {
      const step = (await import(pathToFileURL(file).href)) as {
        default: (t: Tour, e: typeof expect) => Promise<unknown>;
      };
      const value = await Promise.race([
        step.default(t, expect),
        new Promise((_, no) =>
          setTimeout(() => no(new Error('시간이 다 되었습니다')), Math.max(1000, end - Date.now())),
        ),
      ]);
      if (value !== undefined) result = JSON.stringify(value, null, 1) ?? 'ok';
    } catch (error) {
      result = 'FAILED ' + String((error as Error).stack ?? error);
    }
    const seconds = Math.round((Date.now() - started) / 1000);
    writeFileSync(join(HERE!, 'done', next + '.out'), `${seconds}s\n${result}\n`);
  }
  await t.close();
});
