import { expect, it } from 'vitest';
import { afterConflict, editSetting } from './settingDraft';

it('보관 설정은 입력 도중 새로 조회해도 처음 값으로 요청하고 거절 뒤에만 현재 값으로 바꾼다', () => {
  const first = { value: 0, source: 'environment' } as const;
  const changed = { value: 7, source: 'saved' } as const;
  const typed = editSetting(null, '3', first);
  const draft = editSetting(typed, '30', changed);
  expect(draft).toEqual({ text: '30', seen: first });
  expect(afterConflict(draft, changed)).toEqual({ text: '30', seen: changed });
  expect(afterConflict(null, changed)).toBeNull();
});
