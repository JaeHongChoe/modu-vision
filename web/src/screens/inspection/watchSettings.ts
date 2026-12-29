import type { ArrivalMode } from '../../api';
import { arrivalRule } from '../../messages.folders';
import { line as L } from '../../messages.line';

/**
 * 시작 막대의 한 줄: 지금 값으로 시작하면 어떤 파일을 판정하고 판정한 사진을 어디에 복사하는지. 단추가 늘 보이므로
 * 2~4단계를 보지 않고도 시작할 수 있고, 들어오는 방식은 저장이 끝나지 않은 사진을 판정할지를 정한다.
 * 항목의 이름은 각 단계의 제목과 선택 상자의 말을 그대로 쓴다.
 */
export function watchSettings({
  mode,
  seconds,
  pattern,
  copyTo,
}: {
  mode: ArrivalMode;
  seconds: number;
  pattern: string;
  /** 복사 폴더의 화면 이름. 복사하지 않으면 빈 문자열 */
  copyTo: string;
}): string {
  return (
    `${L.watch.stepArrival}: ${L.watch.arrival[mode].label}, ${arrivalRule[mode](seconds, pattern)}` +
    ` · ${L.watch.sortLabel}: ${copyTo || L.watch.sortNone}`
  );
}
