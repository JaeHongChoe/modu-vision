import { modelNumber } from '../domain/modelNames';
import { unnamedModel } from './cardNames';
import { num } from '../domain/num';
import type { ApprovalItem } from './timeline';

export function inspectionChanges({ tool, target }: ApprovalItem) {
  const { model_id: model, trial, inspectionPhotoCount: count, folder } = target;
  if (
    typeof model !== 'string' ||
    !/^[a-zA-Z0-9_-]{1,100}$/.test(model) ||
    !modelNumber(model) ||
    typeof trial !== 'boolean'
  )
    return null;
  const lines = [];
  if (tool === 'inspect_uploaded') {
    if (typeof count !== 'number' || !Number.isSafeInteger(count) || count < 1) return null;
    lines.push(`검사할 사진 ${num(count)}장`);
  } else if (tool === 'inspect_folder') {
    if (typeof folder !== 'string' || !folder.trim()) return null;
    lines.push(`입력 폴더 · ${folder}`);
  } else return null;
  lines.push(...unnamedModel(target));
  lines.push(
    trial
      ? '비운영 검사입니다. 결과는 자동 합격 근거가 되지 않습니다.'
      : '현재 운영 모델로 검사합니다.',
  );
  return lines;
}

export const missingInspection =
  '검사할 자료와 모델을 확인할 수 없습니다. 거절한 뒤 대상과 모델을 다시 선택하십시오.';
