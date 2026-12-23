import { expect, test } from 'vitest';
import { settings } from './messages.access';

const counts = { waiting: 12, passFolder: 3, notices: 8 };

test('두 사람 확인을 켜고 끄는 확인 창은 보내는 통보의 건수를 말한다', () => {
  const on = settings.second.raise(counts);
  expect(on).toContain('판정 12건');
  expect(on).toContain('파일 3건');
  expect(on).toContain('정정 통보 8건을 보냅니다');
  expect(on).toContain('다음 공정으로 넘어간 부품은 통보로 되돌아오지 않습니다');
  expect(on).not.toContain('보내지 않습니다');
  expect(settings.second.raise({ ...counts, notices: 0 })).toContain(
    '새로 보내는 정정 통보는 없습니다',
  );
  // 기다리는 판정이 없어도 근거를 잃은 모델의 합격은 정정한다.
  expect(settings.second.raise({ waiting: 0, passFolder: 0, notices: 4 })).toContain(
    '정정 통보 4건을 보냅니다',
  );
  expect(settings.second.lower({ notices: 5 })).toContain('합격 통보 5건을 보냅니다');
  expect(settings.second.lower({ notices: 0 })).toContain('합격 통보는 없습니다');
});
