import { own } from '../../domain/own';
import { createContext, useContext, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import type { InspectionRun } from '../../api';
import { keys } from '../../api/hooks';

/** 지금 연 화면의 프로젝트와 검사. 시작 화면에는 검사가 없다. InspectionScreen이 정한다. */
export const InspectionPlace = createContext<{ projectId: string; runId?: string }>({
  projectId: '',
});

/**
 * 폴더는 사람이 고른다. 사람이 고르기 전에는 이 검사의 입력 폴더에 딸린 복사 폴더(own)만 미리 고르고,
 * 그런 항목이 없으면 하나뿐인 폴더라도 고르지 않는다. 이름 순서로 고르면 다른 라인의 폴더를 읽거나 쓴다.
 * 고른 폴더의 등록이 해제되면 다른 폴더로 바꾸지 않고 멈춘다.
 */
export function folderChoice(
  options: readonly string[],
  picked: string | undefined,
  own: string | null | undefined,
) {
  const wanted = picked ?? own ?? '';
  const chosen = options.includes(wanted) ? wanted : '';
  return { chosen, missing: chosen ? '' : (picked ?? '') };
}

/**
 * offerOwn: 연 검사의 입력 폴더에 딸린 복사 폴더를 미리 고른다. 이름은 다른 폴더에 다시 쓸 수 있으므로 서버가
 * 등록 번호로 찾은 답(ownOutput)만 쓴다. 시작 화면에서는 고를 것이 없다.
 */
export function useFolderChoice(
  options: readonly string[],
  offerOwn = true,
  marks?: Record<string, string>,
) {
  const { projectId, runId } = useContext(InspectionPlace);
  // 검사 화면은 검사를 읽은 뒤에 폴더 목록을 그리고, 검사의 입력 폴더는 바뀌지 않는다. 그래서 다시 요청하지 않는다.
  const run = useQueryClient().getQueryData<InspectionRun>(
    keys.inspection(projectId, runId ?? 'none'),
  );
  // 다른 검사나 프로젝트로 옮기면 앞에서 고른 폴더를 이어 쓰지 않는다.
  const place = JSON.stringify([projectId, runId]);
  const [pick, setPick] = useState<{ place: string; name: string; mark: string | undefined }>();
  const current = pick?.place === place ? pick : undefined;
  const choice = folderChoice(options, current?.name, offerOwn ? run?.ownOutput : null);
  const mark = own(marks, choice.chosen);
  const select = (name: string) => setPick({ place, name, mark: own(marks, name) });
  // 미리 고른 복사 폴더도 목록 갱신 때 같은 이름의 다른 등록으로 바뀌지 않게 한다.
  const changed =
    choice.chosen && (current ? mark !== current.mark : !mark || mark !== run?.ownOutputMark);
  if (!current && choice.chosen && !changed) select(choice.chosen);
  return {
    ...(changed ? { chosen: '', missing: choice.chosen } : choice),
    mark: changed ? undefined : mark,
    select,
  };
}
