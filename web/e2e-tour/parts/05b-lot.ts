import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { DATA, must, runDone, send, type Tour } from '../tour';
import { part, type Kind } from '../photos';

/**
 * 진짜 모델로 부품 320개(양품 240, 긁힘 40, 찍힘 40)를 폴더 검사하고, 검사자가 정답대로 모두 확정한다.
 * 정답을 알고 있으므로 현황·운영 추이·평가표·기준 맞춤의 장수를 직접 센 것과 비교할 수 있다 (장수는 log.txt).
 */
export const KIND = (i: number): Kind => (i % 8 === 3 ? '긁힘' : i % 8 === 6 ? '찍힘' : '양품');
export const COUNT = 320;

export default async function lot(t: Tour) {
  const id = t.id('main');
  const base = `/projects/${id}`;
  const p = await t.as('manager');
  const admin = await t.as('admin');
  const folder = join(DATA, 'share/in/생산 로트');
  if (!t.state.ids.lot) {
    for (let i = 0; i < COUNT; i += 1) {
      // 부품마다 하위 폴더 하나. 폴더 이름은 부품 번호로 읽히지 않는다 (번호는 라인 요청만 보낸다)
      const one = join(folder, `P-${String(i + 1).padStart(4, '0')}`);
      mkdirSync(one, { recursive: true });
      writeFileSync(
        join(one, `P-${String(i + 1).padStart(4, '0')}.png`),
        part(20_000 + i, KIND(i)).data,
      );
    }
    const { items } = await must(admin, '/server/inspection-folders');
    if (!items.some((f: { name: string }) => f.name === '생산 로트'))
      await must(admin, '/server/inspection-folders', 'POST', { name: '생산 로트', input: folder });
    await must(p, `${base}/review/settings`, 'PUT', { secondCheckPercent: 0 });
    await p.goto(`/p/${id}/operate/inspect`);
    await p.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await p.getByLabel('서버에 등록된 입력 폴더').selectOption('생산 로트');
    await p.locator('#main').getByRole('button', { name: '검사 시작', exact: true }).click();
    await p.waitForURL(/\/operate\/inspect\/[^/]+$/);
    t.remember('lot', new URL(p.url()).pathname.split('/').pop()!);
  }
  const run = t.id('lot');
  await runDone(p, id, run, 40);
  const q = await t.as('inspector');
  const facts = { good: 0, defect: 0, first: {} as Record<string, number> };
  let cursor: number | null = 0;
  const rows: {
    id: string;
    name: string;
    verdict: string;
    decision?: unknown;
    decisionRevision: number;
  }[] = [];
  while (cursor !== null) {
    const page: { items: typeof rows; nextCursor?: number | null } = await must(
      q,
      `${base}/inspections/${run}/photos?limit=100&after=${cursor}`,
    );
    rows.push(...page.items);
    cursor = page.nextCursor ?? null;
  }
  t.log('lot', 'first row', JSON.stringify(rows[0]));
  const summary = await must(q, `${base}/inspections/${run}`);
  t.log('lot', 'before', JSON.stringify(summary).slice(0, 1500));
  for (const row of rows) {
    const number = Number(/P-(\d+)\.png/.exec(row.name)?.[1]);
    const good = KIND(number - 1) === '양품';
    facts[good ? 'good' : 'defect'] += 1;
    facts.first[row.verdict + (good ? ' 양품' : ' 불량')] =
      (facts.first[row.verdict + (good ? ' 양품' : ' 불량')] ?? 0) + 1;
    if (row.decision) continue;
    await q.evaluate(
      (url) => fetch(url).then((r) => r.arrayBuffer()),
      `/api/v2${base}/inspections/${run}/photos/${row.id}/image`,
    );
    await q.waitForTimeout(420);
    const r = await send(q, `${base}/inspections/${run}/photos/${row.id}/decision`, 'POST', {
      decision: good ? 'OK' : 'NG',
      revision: row.decisionRevision,
      policyRevision: summary.policyRevision,
    });
    if (r.status >= 400) t.log('lot', 'refused', JSON.stringify([row.name, r.status, r.value]));
  }
  t.log('lot', 'truth', JSON.stringify(facts));
  t.log('lot', 'after', JSON.stringify(await must(q, `${base}/inspections/${run}`)).slice(0, 1500));
  for (const [name, path] of [
    ['run', `operate/inspect/${run}`],
    ['operate', 'operate'],
    ['trends', 'operate/trends?days=30'],
    ['records', 'operate/records'],
    ['drift', 'operate/drift'],
    ['sheet', 'operate/model/evaluation'],
    ['calibration', 'operate/model/calibration'],
    ['field', 'operate/model/field'],
    ['home', ''],
  ])
    await t.stop('admin', 'lot-' + name, (a) => a.goto(name === 'home' ? '/' : `/p/${id}/${path}`));
}
