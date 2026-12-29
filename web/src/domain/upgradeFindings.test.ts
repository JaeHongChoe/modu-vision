import { expect, it } from 'vitest';
import { upgradeFindings } from './upgradeFindings';

it('같은 지적은 한 번만 보이고 폴더와 설정 경로는 따로 둔다', () => {
  const folder = '업그레이드 후 열 수 없는 서버 폴더';
  const setting = '업그레이드 후 서비스를 시작할 수 없는 설정 | MODU_INSPECTION_ROOTS';
  expect(
    upgradeFindings([
      `${folder} | 가 | 확인`,
      '인증서 | 교체',
      `${folder} | 나 | 확인`,
      `${setting} | 경로 | 확인`,
    ]),
  ).toEqual([
    { title: folder + ' · 확인', paths: ['가', '나'] },
    { title: '인증서 · 교체', paths: [] },
    { title: setting.replace(' | ', ' · ') + ' · 확인', paths: ['경로'] },
  ]);
});
