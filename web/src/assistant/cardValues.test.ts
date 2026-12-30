import { expect, it } from 'vitest';
import type { WriteValue } from './approvalPreview';
import { cardValues } from './cardValues';

const none = { lines: [], ids: new Set<string>(), drawn: false, texts: false };
const paths = (rows: WriteValue[]) => rows.map((row) => row.path);
const row = (path: string, value: string, more: Partial<WriteValue> = {}): WriteValue => ({
  path,
  label: path,
  value,
  ...more,
});

it('기본값이나 저장된 값과 다른 값, 비교할 값이 없는 값은 펼쳐 둔다', () => {
  const { open, rest } = cardValues(
    'start_training',
    [
      row('body.speed', '정밀하게', { defaultValue: '빠르게' }),
      row('body.inputSize', '256', { defaultValue: '256' }),
      row('body.note', '메모'),
      row('body.q', '새 값', { storedValue: '이전 값', defaultValue: '새 값' }),
      row('body.lot', '같은 값', { storedValue: '같은 값', defaultValue: '기본' }),
    ],
    none,
  );
  expect(paths(open)).toEqual(['body.speed', 'body.note', 'body.q']);
  expect(paths(rest)).toEqual(['body.inputSize', 'body.lot']);
});

it('판정을 바꾸거나 지우거나 보내는 값은 기본값과 같아도 접지 않는다', () => {
  for (const field of ['override', 'replaceConfirmed', 'enabled', 'url', 'verdict', 'copyTo']) {
    const same = row('body.' + field, '사용 안 함', { defaultValue: '사용 안 함' });
    expect(cardValues('import_labels_folder', [same], none).open).toEqual([same]);
  }
});

it('이름은 카드에 이미 있을 때만 접고, 번호는 기술 정보에만 둔다', () => {
  const photo = row('body.photoId', 'a.png', { id: 'p_1' });
  const revision = row('body.revision', '3', { technical: true });
  const bare = cardValues('flag_expert', [photo, revision], none);
  expect(bare.open).toEqual([photo]);
  expect(bare.rest).toEqual([]);
  expect(bare.technical.map((r) => r.value)).toEqual(['p_1', '3']);
  for (const shown of [
    { ...none, ids: new Set(['p_1']) },
    { ...none, lines: ['사진 ‘a.png’을 보냅니다.'] },
  ])
    expect(cardValues('flag_expert', [photo], shown).rest).toEqual([photo]);
});

it('그림에 그린 박스의 자리만 접고 다른 값은 펼친다', () => {
  const rows = [row('body.boxes[0].x', '1'), row('body.boxes[0].direction', '0')];
  const { open, rest } = cardValues('put_annotation', rows, { ...none, drawn: true });
  expect(paths(open)).toEqual(['body.boxes[0].direction']);
  expect(paths(rest)).toEqual(['body.boxes[0].x']);
  expect(cardValues('put_annotation', rows, none).open).toHaveLength(2);
});
