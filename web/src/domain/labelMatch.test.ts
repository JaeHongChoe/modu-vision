import { describe, expect, it } from 'vitest';
import { matchLevel } from './labelMatch';
import { photoWork } from '../messages.photowork';

describe('이름표 짝 맞춤 정도', () => {
  it('짝이 하나도 없으면 none, 절반 미만이면 few, 그 밖에는 ok', () => {
    expect(matchLevel({ photos: 240, matchedPhotos: 0 })).toBe('none');
    expect(matchLevel({ photos: 240, matchedPhotos: 119 })).toBe('few');
    expect(matchLevel({ photos: 240, matchedPhotos: 120 })).toBe('ok');
    expect(matchLevel({ photos: 240, matchedPhotos: 240 })).toBe('ok');
  });
  it('사진이 없거나 서버가 수를 주지 않으면 판단하지 않는다', () => {
    expect(matchLevel({ photos: 0, matchedPhotos: 0 })).toBe('ok');
    expect(matchLevel({ photos: 12 })).toBe('ok');
  });
});

describe('가져오기를 마친 문장은 실제로 일어난 일을 말한다', () => {
  const done = photoWork.labelMatch.done;
  it('짝이 없으면 확인한 이름표로 가져왔다고 하지 않는다', () => {
    expect(done(240, 0, true)).toBe(
      '사진 240장을 이름표 없이 가져왔습니다. 이름표와 짝을 찾은 사진이 없었습니다.',
    );
  });
  it('일부만 짝이 맞으면 두 수를 나누어 말한다', () => {
    expect(done(1200, 300, false)).toBe(
      '사진 1,200장을 가져왔습니다. 이름표가 들어간 사진 300장(확인하지 않은 이름표), 이름표 없이 들어온 사진 900장입니다.',
    );
  });
  it('모두 맞으면 기존 문장 그대로', () => {
    expect(done(5000, 5000, true)).toBe('사진 5,000장을 확인한 이름표로 가져왔습니다.');
  });
});

it('중복을 제외한 뒤 실제로 가져올 사진끼리 짝을 비교한다', () => {
  const before = { photos: 100, matchedPhotos: 90 };
  expect(matchLevel({ ...before, eligiblePhotos: 10, eligibleMatches: 0 })).toBe('none');
  expect(matchLevel({ ...before, eligiblePhotos: 10, eligibleMatches: 4 })).toBe('few');
  expect(matchLevel({ ...before, eligiblePhotos: 10, eligibleMatches: 5 })).toBe('ok');
  expect(matchLevel({ ...before, eligiblePhotos: 0, eligibleMatches: 0 })).toBe('ok');
});
