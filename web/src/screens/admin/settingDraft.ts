import type { SeenSetting } from '../../api/setup';

export type SettingDraft = { text: string; seen: SeenSetting } | null;

// 자동 조회가 새 값을 가져와도 입력을 시작한 때의 값으로 저장을 요청한다.
export function editSetting(draft: SettingDraft, text: string, current: SeenSetting) {
  return { text, seen: draft?.seen ?? current };
}

export function afterConflict(draft: SettingDraft, current: SeenSetting): SettingDraft {
  return draft && { ...draft, seen: current };
}
