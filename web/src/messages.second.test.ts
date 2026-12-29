import { expect, test } from 'vitest';
import { settings } from './messages.access';
import { deletedInspection } from './messages.deleted';

const { raise, lower } = settings.second;
const on = { waiting: 12, fallen: 5, ended: 17, passFolder: 3, notices: 8 };
const off = { standing: 6, passFolder: 2, notices: 4 };

test('두 사람 확인을 켜는 확인 창은 재검이 되는 합격과 옮기는 파일, 정정 통보의 건수를 말한다', () => {
  const text = raise(on);
  for (const said of [
    '지금 합격인 판정 17건이 재검이 됩니다',
    '확정한 판정 12건은 두 번째 확인을 기다립니다.',
    '모델의 합격 5건',
    '파일 3건은 재검 폴더로',
    '정정 통보 8건을 보냅니다',
    '다음 공정으로 넘어간 부품은 통보로 되돌아오지 않습니다',
  ])
    expect(text).toContain(said);
  expect(text).not.toContain('보내지 않습니다');
  // 기다리는 판정이 모두 지금 합격이면 이미 재검인 판정이 있다고 하지 않는다.
  expect(text).not.toContain('이미 재검인 판정');
  expect(raise({ ...on, waiting: 13 })).toContain(
    '13건은 두 번째 확인을 기다립니다. 이 수에는 이미 재검인 판정도 들어 있습니다.',
  );
  // 삭제한 검사의 합격은 켠 뒤에 확인할 방법이 없으므로 켜기 전에 말한다.
  expect(text).not.toContain('삭제한 검사');
  expect(raise({ ...on, deleted: 5 })).toContain(
    '이 중 5건은 삭제한 검사의 기록이므로 해당 검사에서 확인할 수 없고, 재검으로 남습니다.',
  );
  expect(raise({ ...on, deleted: 17 })).toContain('이 중 17건 모두 삭제한 검사의 기록이므로');
  // 기다리는 판정이 없어도 근거를 잃은 모델의 합격은 재검이 된다.
  const model = raise({ waiting: 0, fallen: 4, ended: 4, passFolder: 0, notices: 0 });
  expect(model).toContain('모델의 합격 4건');
  expect(model).toContain('새로 보내는 정정 통보는 없습니다');
  expect(model).not.toContain('한 사람이');
  expect(model).not.toContain('폴더');
  expect(raise({ waiting: 0, fallen: 0, ended: 0, passFolder: 0, notices: 0 })).toContain(
    '재검이 되는 합격은 없습니다',
  );
});

test('끄는 확인 창은 다시 합격이 되는 판정과 합격 폴더로 옮기는 파일, 합격 통보의 건수를 말한다', () => {
  const text = lower(off);
  for (const said of [
    '재검 6건이 합격이 됩니다',
    '파일 2건은 합격 폴더로',
    '합격 통보 4건을 보냅니다',
  ])
    expect(text).toContain(said);
  expect(lower({ ...off, passFolder: 0 })).not.toContain('폴더');
  // 출력 폴더가 답하지 않으면 0건이라고 하지 않는다.
  for (const text of [lower({ ...off, passFolder: null }), raise({ ...on, passFolder: null })])
    expect(text).toContain('옮길 파일 수를 알 수 없습니다');
  expect(lower({ ...off, notices: 0 })).toContain('합격 통보는 없습니다');
  expect(lower({ standing: 0, passFolder: 0, notices: 0 })).toContain(
    '새로 합격이 되는 판정은 없습니다',
  );
});

test('운영 현황은 삭제한 검사의 합격이 두 번째 확인을 기다린다는 원인을 말하고, 확인을 끄라고 하지 않는다', () => {
  const text = deletedInspection.secondChecks(5);
  expect(text).toContain('두 사람 확인을 켠 상태에서는');
  expect(text).toContain('두 번째 확인을 받을 수 없는 합격이 5장');
  expect(text).not.toMatch(/끄십시오|끄면|꺼/);
});
