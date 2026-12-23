import { expect, test } from 'vitest';
import { settings } from './messages.access';

const { raise, lower } = settings.second;
const on = { waiting: 12, fallen: 5, ended: 17, passFolder: 3, notices: 8 };
const off = { standing: 6, passFolder: 2, notices: 4 };

test('두 사람 확인을 켜는 확인 창은 재검이 되는 합격과 옮기는 파일, 정정 통보의 건수를 말한다', () => {
  const text = raise(on);
  for (const said of [
    '합격 17건이 재검이 됩니다',
    '한 사람이 확정한 합격 12건',
    '모델의 합격 5건',
    '파일 3건은 재검 폴더로',
    '정정 통보 8건을 보냅니다',
    '다음 공정으로 넘어간 부품은 통보로 되돌아오지 않습니다',
  ])
    expect(text).toContain(said);
  expect(text).not.toContain('보내지 않습니다');
  // 기다리는 판정이 없어도 근거를 잃은 모델의 합격은 재검이 된다.
  const model = raise({ waiting: 0, fallen: 4, ended: 4, passFolder: 0, notices: 0 });
  expect(model).toContain('모델의 합격 4건');
  expect(model).toContain('새로 보내는 정정 통보는 없습니다');
  expect(model).not.toContain('한 사람이 확정한');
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
