import { test } from '@playwright/test';
import { ALL, PAIR, calm, open, size, snap, state, type Look, type Who } from './kit';

const main = `/p/${state.main}`;
const last = (key: string) => state.runs[key]?.at(-1);

/** 주소만으로 열리는 화면. 앞의 둘은 이름과 사람이고, 넷째가 없으면 네 모습을 모두 찍는다. */
const pages: [string, Who, string, Look[]?][] = [
  ['today-quality', 'quality', '/'],
  ['today-admin', 'admin', '/', PAIR],
  ['today-inspector', 'inspector', '/'],
  ['today-labeller', 'labeller', '/', PAIR],
  ['today-viewer', 'viewer', '/', PAIR],
  ['data-sort', 'quality', `${main}/data`],
  ['data-boxes', 'quality', `/p/${state.boxes}/data`],
  ['data-turned', 'quality', `/p/${state.turned}/data`],
  ['data-areas', 'quality', `/p/${state.areas}/data`],
  ['data-good', 'quality', `/p/${state.good}/data`],
  ['data-codes', 'quality', `/p/${state.codes}/data`],
  ['data-empty-long', 'quality', `/p/${state.long}/data`],
  ['data-inspector', 'inspector', `${main}/data`, PAIR],
  ['data-viewer', 'viewer', `${main}/data`, PAIR],
  ['train-sort', 'quality', `${main}/train`],
  ['train-boxes', 'quality', `/p/${state.boxes}/train`, PAIR],
  ['train-turned', 'quality', `/p/${state.turned}/train`, PAIR],
  ['train-good', 'quality', `/p/${state.good}/train`, PAIR],
  ['train-codes', 'quality', `/p/${state.codes}/train`, PAIR],
  ['train-failed', 'quality', `/p/${state.broken}/train`],
  ['train-empty', 'quality', `/p/${state.long}/train`, PAIR],
  ['train-inspector', 'inspector', `${main}/train`, PAIR],
  ['train-settings', 'quality', `${main}/train/advanced/settings`, PAIR],
  ['train-search', 'quality', `${main}/train/advanced/search`, PAIR],
  ['result-sort', 'quality', `${main}/result`],
  ['result-boxes', 'quality', `/p/${state.boxes}/result`],
  ['result-areas', 'quality', `/p/${state.areas}/result`],
  ['result-good', 'quality', `/p/${state.good}/result`],
  ['result-broken', 'quality', `/p/${state.broken}/result`, PAIR],
  ['result-inspector', 'inspector', `${main}/result`, PAIR],
  ['operate', 'quality', `${main}/operate`],
  ['operate-inspector', 'inspector', `${main}/operate`],
  ['operate-viewer', 'viewer', `${main}/operate`, PAIR],
  ['operate-empty', 'quality', `/p/${state.long}/operate`, PAIR],
  ['operate-boxes', 'quality', `/p/${state.boxes}/operate`, PAIR],
  ['operate-good', 'quality', `/p/${state.good}/operate`, PAIR],
  ['inspect', 'quality', `${main}/operate/inspect`],
  ['inspect-inspector', 'inspector', `${main}/operate/inspect`, PAIR],
  ['inspect-watch', 'quality', `${main}/operate/inspect/watch`, PAIR],
  ['inspect-empty', 'quality', `/p/${state.broken}/operate/inspect`, PAIR],
  ['run-waiting', 'quality', `${main}/operate/inspect/${last('main')}`],
  ['run-inspector', 'inspector', `${main}/operate/inspect/${last('main')}`, PAIR],
  ['run-done', 'quality', `${main}/operate/inspect/${state.runs.main?.[0]}`],
  ['run-boxes', 'quality', `/p/${state.boxes}/operate/inspect/${last('boxes')}`, PAIR],
  ['run-good', 'quality', `/p/${state.good}/operate/inspect/${last('good')}`, PAIR],
  ['model', 'quality', `${main}/operate/model`],
  ['model-viewer', 'viewer', `${main}/operate/model`, PAIR],
  ['model-boxes', 'quality', `/p/${state.boxes}/operate/model`, PAIR],
  ['field', 'quality', `${main}/operate/model/field`, PAIR],
  ['package', 'quality', `${main}/operate/model/package`, PAIR],
  ['acceleration', 'quality', `${main}/operate/model/acceleration`, PAIR],
  ['calibration', 'quality', `/p/${state.boxes}/operate/model/calibration`, PAIR],
  ['sheets', 'quality', `${main}/operate/model/evaluation`],
  ['records', 'quality', `${main}/operate/records`],
  ['trends', 'quality', `${main}/operate/trends`],
  ['trends-boxes', 'quality', `/p/${state.boxes}/operate/trends`, PAIR],
  ['drift', 'quality', `${main}/operate/drift`],
  ['line-response', 'quality', `${main}/operate/line-response`, PAIR],
  ['settings', 'quality', `${main}/settings`],
  ['settings-long', 'quality', `/p/${state.long}/settings`, PAIR],
  ['settings-inspector', 'inspector', `${main}/settings`, PAIR],
  ['region', 'quality', `${main}/settings/region`],
  ['label-quality', 'quality', `${main}/label-quality`, PAIR],
  ['admin-summary', 'admin', '/admin'],
  ['admin-users', 'admin', '/admin/users'],
  ['admin-folders', 'admin', '/admin/folders'],
  ['admin-line-keys', 'admin', '/admin/line-keys', PAIR],
  ['admin-decisions', 'admin', '/admin/decisions', PAIR],
  ['admin-gpus', 'admin', '/admin/gpus', PAIR],
  ['admin-pretrained', 'admin', '/admin/pretrained', PAIR],
  ['admin-storage', 'admin', '/admin/storage'],
  ['admin-upgrade', 'admin', '/admin/upgrade'],
  ['admin-assistant', 'admin', '/admin/assistant', PAIR],
  ['admin-refused', 'quality', '/admin', PAIR],
  ['help', 'quality', '/help', PAIR],
  ['help-inspector', 'quality', '/help/inspector', PAIR],
  ['password', 'quality', '/account/password', PAIR],
  ['notfound', 'quality', '/p/none/data', PAIR],
  // 휴대전화 너비: 시작 화면과 검사 하나
  ['phone-today', 'quality', '/', ['420-light']],
  ['phone-today-inspector', 'inspector', '/', ['420-light']],
  ['phone-inspect', 'quality', `${main}/operate/inspect`, ['420-light']],
  ['phone-run', 'inspector', `${main}/operate/inspect/${last('main')}`, ['420-light']],
];

for (const [name, who, path, looks = ALL] of pages)
  test(name, async ({ browser }) => {
    const page = await open(browser, who);
    for (const look of looks) {
      await page.emulateMedia({ colorScheme: look.endsWith('dark') ? 'dark' : 'light' });
      await page.setViewportSize(size(look));
      if (look === looks[0]) await page.goto(path);
      await calm(page);
      await snap(page, name, look, look === '1366-light' || look === '420-light');
    }
    await page.context().close();
  });
