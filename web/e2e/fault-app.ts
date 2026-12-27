import { extname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { type Page } from '@playwright/test';
import { build } from 'vite';
import type { InspectionRun } from '../src/api';
import type { RunFaults } from './fault-api';

/** 실제 화면 전체를 요청을 거절할 수 있는 가짜 서버(fault-api.ts)와 함께 묶는다. 파일은 남기지 않는다. */
async function bundle() {
  const faultApi = fileURLToPath(new URL('./fault-api.ts', import.meta.url));
  const built = await build({
    logLevel: 'error',
    plugins: [
      {
        name: 'fault-api',
        enforce: 'pre',
        resolveId: (source, importer) =>
          source === './api/fake' && importer?.endsWith('/src/main.tsx') ? faultApi : null,
      },
    ],
    build: { write: false },
  });
  const result = Array.isArray(built) ? built[0] : built;
  if (!result || !('output' in result)) throw Error('시험 화면을 준비하지 못했습니다.');
  return new Map(
    result.output.map((file) => [
      '/' + file.fileName,
      Buffer.from(file.type === 'chunk' ? file.code : file.source),
    ]),
  );
}

const TYPES: Record<string, string> = {
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.html': 'text/html; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.woff2': 'font/woff2',
};

let ready: Promise<Map<string, Buffer>> | undefined;

/** 요청을 거절할 수 있는 화면을 연다. 거절할 요청은 `setFaults`로 정한다. */
export async function openFaultApp(page: Page, path: string) {
  const files = await (ready ??= bundle());
  await page.route('**/*', (route) => {
    const request = route.request();
    const name =
      request.resourceType() === 'document' ? '/index.html' : new URL(request.url()).pathname;
    const body = files.get(name);
    return body
      ? route.fulfill({ body, contentType: TYPES[extname(name)] ?? 'application/octet-stream' })
      : route.fallback();
  });
  await page.goto(path);
}

export const UNREACHABLE = {
  code: 'unreachable',
  message: '서버에 연결하지 못했습니다. 잠시 후 다시 시도하십시오.',
};

export const setRefused = (page: Page, refuse: RunFaults['refuse']) =>
  page.evaluate((next) => {
    window.runFaults.refuse = next;
  }, refuse);

/** 서버 폴더 검사를 시작한다. `?fake=fast`에서는 몇 초 안에 끝난다. `change`는 읽은 검사를 고친다. */
export async function startFolderRun(
  page: Page,
  query = '?fake=fast',
  change?: (run: InspectionRun) => object,
) {
  await openFaultApp(page, '/p/recent-screw/operate/inspect' + query);
  if (change)
    await page.evaluate((code) => {
      window.runFaults.change.getInspection = new Function('run', `return (${code})(run)`) as never;
    }, change.toString());
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.waitForURL(/operate\/inspect\/[^/?]+/);
}

/** 검사를 시작하지 못하는 역할로 검사 목록을 연다. 검사 한 건은 이미 끝나 있다. 검사 번호를 돌려준다. */
export async function openRunList(page: Page, role: 'inspector' | 'viewer') {
  await openFaultApp(page, `/p/recent-screw/operate?fake=fast&role=${role}`);
  await page.getByRole('link', { name: '검사', exact: true }).waitFor();
  const id = await page.evaluate(async () => {
    const { api } = window.runFaults;
    const run = await api.startInspection('recent-screw', { kind: 'folder', folder: '2라인 입고' });
    while ((await api.getInspection('recent-screw', run.id)).state !== 'completed')
      await new Promise((resolve) => setTimeout(resolve, 100));
    return run.id;
  });
  await page.getByRole('link', { name: '검사', exact: true }).click();
  await page.getByRole('table').waitFor();
  return id;
}

/** 모든 읽기를 끊거나 잇는다. 확정 요청도 함께 끊는다. */
export const setConnection = (page: Page, up: boolean) =>
  setRefused(
    page,
    up
      ? {}
      : {
          getInspection: UNREACHABLE,
          getProject: UNREACHABLE,
          listInspectionRows: UNREACHABLE,
          decideInspection: UNREACHABLE,
          closeInspectionRecord: UNREACHABLE,
        },
  );

/** 다음 차례를 기다리지 않고 지금 모두 다시 읽는다. 브라우저의 연결이 돌아온 때와 같은 신호다. */
export const readNow = (page: Page) =>
  page.evaluate(() => {
    dispatchEvent(new Event('offline'));
    dispatchEvent(new Event('online'));
  });

/** 주소를 바꾸지 않고 사진 한 장의 링크로 연 것처럼 같은 검사를 다시 연다. 부를 때마다 화면을 새로 만든다. */
export async function openLinkedPhoto(page: Page, photoId: string) {
  await page.evaluate((id) => {
    history.pushState(
      { usr: { photoId: id, review: true }, key: 'linked' + performance.now(), idx: 9 },
      '',
      location.pathname,
    );
    dispatchEvent(new PopStateEvent('popstate', { state: history.state }));
  }, photoId);
}
