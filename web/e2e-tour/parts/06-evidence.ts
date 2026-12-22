import { must, type Tour } from '../tour';

/**
 * 근거가 쌓인 뒤의 화면. 며칠 동안 모이는 판정은 시험 자료(web/e2e-http/*_fixture.py)가 서버의 기록 함수로 적는다:
 * 품목 평가표, 첫 생산분의 기준 맞춤, 자동 불합격이 멈춘 모델, 놓친 불량이 있는 결과.
 */
export default async function evidence(t: Tour) {
  const admin = await t.as('admin');
  const seed = async (key: string, name: string, module: string, ...args: string[]) => {
    if (t.state.ids[key]) return t.id(key);
    const out = JSON.parse(await t.fixture(module, ...args)) as { project: string };
    await must(admin, `/projects/${out.project}`, 'PATCH', { name });
    for (const role of ['manager', 'inspector', 'viewer'] as const)
      await must(admin, `/projects/${out.project}/access/assignment`, 'PUT', {
        userId: t.state.people[role]!.id,
        role,
      });
    return t.remember(key, out.project);
  };
  const views = async (prefix: string, id: string, paths: [string, string][], brief = false) => {
    for (const [name, path] of paths)
      await t.stop('admin', prefix + '-' + name, (q) => q.goto(`/p/${id}/${path}`), { brief });
  };

  await t.step('sheet seed', () => seed('sheet', '베어링 하우징 평가', 'evaluation_sheet_fixture'));
  if (t.state.ids.sheet) {
    const id = t.id('sheet');
    await views('sheet', id, [
      ['preview', 'operate/model/evaluation'],
      ['result', 'result'],
      ['operate', 'operate'],
      ['trends', 'operate/trends?days=30'],
      ['records', 'operate/records'],
    ]);
  }
  await t.step('missed sheet seed', () =>
    seed('sheetMissed', '밸브 커버 평가', 'evaluation_sheet_fixture', '--missed', '--waiting'),
  );
  if (t.state.ids.sheetMissed)
    await views('missed', t.id('sheetMissed'), [
      ['sheet', 'operate/model/evaluation'],
      ['operate', 'operate'],
      ['trends', 'operate/trends?days=30'],
    ]);
  await t.step('calibration seed', () =>
    seed('calibration', '브래킷 첫 생산분', 'calibration_fixture'),
  );
  if (t.state.ids.calibration)
    await views('calibration', t.id('calibration'), [
      ['screen', 'operate/model/calibration'],
      ['operate', 'operate'],
      ['result', 'result'],
    ]);
  await t.step('reject stop seed', () => seed('rejectStop', '커넥터 외관', 'reject_stop_fixture'));
  if (t.state.ids.rejectStop)
    await views('stopped', t.id('rejectStop'), [
      ['operate', 'operate'],
      ['calibration', 'operate/model/calibration'],
    ]);

  const id = t.id('main');
  for (const role of ['manager', 'inspector', 'viewer', 'labeller'] as const)
    for (const [name, path] of [
      ['operate', 'operate'],
      ['trends', 'operate/trends?days=30'],
      ['records', 'operate/records'],
      ['drift', 'operate/drift'],
    ] as const)
      await t.stop(role, name + '-late', (q) => q.goto(`/p/${id}/${path}`), { brief: true });
  await t.stop('admin', 'home-late', (q) => q.goto('/'));
}
