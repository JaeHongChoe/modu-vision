import { useState } from 'react';
import { isOpenRun, type InspectionRun } from '../../api';

/**
 * 끝난 검사의 ‘확인 시작’은 끝난 뒤의 목록을 한 번 읽을 때까지 기다린다. 요약은 끝났다고 말하는데 목록에는 끝나기 전의
 * 사진만 있으면 확인이 첫 사진이 아닌 사진에서 열리기 때문이다. 진행 중에는 기다리지 않는다(목록이 계속 늘어난다).
 * 읽지 못하면 기다림을 끝내고 화면의 오류 안내에 맡긴다. 한 번 읽은 뒤에는 목록을 다시 읽어도 기다리지 않는다.
 */
export function useStartWait(
  run: InspectionRun,
  list: { pendingLoading: boolean; pendingError: Error | null },
): boolean {
  const [read, setRead] = useState(false);
  const next = !isOpenRun(run) && (read || (!list.pendingLoading && !list.pendingError));
  if (next !== read) setRead(next);
  return !isOpenRun(run) && !next && !list.pendingError;
}

/**
 * 첫 화면의 ‘확인 시작’으로 들어왔을 때 확인을 스스로 열어도 되는가. 앞서 읽어 둔 검사는 그사이 끝났을 수 있으므로
 * 이 화면에서 검사를 읽은 뒤에 정한다. 목록을 읽지 못한 동안에는 단추와 같이 열지 않고, 다시 읽으면 연다.
 */
export const entryReady = (
  read: boolean,
  startWait: boolean,
  list: { pendingError: Error | null },
) => read && !startWait && !list.pendingError;
