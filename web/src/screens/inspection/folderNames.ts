import type { InspectionFolders } from '../../api';
import { serverFolders as F } from '../../messages.inspect';

/**
 * 판정별 복사 폴더의 화면 이름. 관리자가 정한 표시 이름이 있으면 그것을, 없으면 등록 이름 뒤에 "판정별 복사 폴더"를 붙인다.
 * 등록 이름은 입력 폴더의 이름이기도 해서 그대로 쓰면 입력 폴더를 고르는 것처럼 보인다. 값(서버에 보내는 이름)은 바꾸지 않는다.
 */
export function outputFolderLabel(folders: InspectionFolders | undefined, name: string): string {
  const names = folders?.outputNames ?? {};
  return Object.hasOwn(names, name) ? (names[name] ?? name) : F.outputFallback(name);
}
