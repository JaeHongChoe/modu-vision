/** 사진과 이름표(분류)에서 이름표를 붙이고 되돌리는 문구. 용어는 messages.ts 머리의 용어 목록을 따른다. */
import { particle } from './domain/josa';

const num = (n: number) => n.toLocaleString('ko-KR');
const to = (name: string) => `'${name}'${particle(name, '으로/로')}`;

export const classBoard = {
  /* 숫자 키 */
  newKind: (name: string, key: string | null) =>
    `새 종류 '${name}'${particle(name, '이/가')} 추가되었습니다. ` +
    (key ? `단축키는 ${key}입니다.` : '단축키는 9개까지이므로 이 종류에는 없습니다.'),

  /* 가져온 이름표 */
  imported: (name: string) => `가져온 이름표: ${name} · 미확인`,
  importedCount: (rows: readonly (readonly [string, number])[]) =>
    `가져온 이름표가 있는 사진 ${num(rows.reduce((n, [, count]) => n + count, 0))}장 · 미확인 (${rows
      .map(([name, count]) => `${name} ${num(count)}장`)
      .join(', ')})`,
  importedHow: '같은 이름의 이름표로 옮기면 확인됩니다.',
  importedMissing: (names: readonly string[]) =>
    `이 화면에 아직 없는 이름표: ${names.join(', ')}. 이름표를 추가한 뒤 옮기십시오.`,
  replaceImported: (from: string, name: string) =>
    `가져온 이름표는 '${from}'입니다. ${to(name)} 바꾸시겠습니까?`,
  replaceBody: (file: string) =>
    `${file} · 아직 확인하지 않은 이름표입니다. 바꾸면 가져온 이름표는 이 사진에서 지워집니다.`,
  replace: '바꾸기',

  /* 여러 장 옮기기 */
  moveTitle: (n: number, name: string | undefined) =>
    name === undefined
      ? `사진 ${num(n)}장의 이름표를 해제합니다.`
      : `사진 ${num(n)}장을 ${to(name)} 옮깁니다.`,
  unseen: (n: number) =>
    n
      ? `이 가운데 ${num(n)}장은 화면에 표시된 적이 없습니다.`
      : '모두 이 화면에 표시되었던 사진입니다.',
  differing: (n: number) => `${num(n)}장은 가져온 이름표가 다릅니다. 옮기면 지워집니다.`,
  confirms: '옮긴 사진은 확인한 사진으로 저장됩니다.',
  move: '옮기기',

  /* 되돌리기 */
  undo: '되돌리기',
  close: '닫기',
  undoing: '이름표를 되돌리는 중입니다.',
  undone: (n: number) => `사진 ${num(n)}장의 이름표를 되돌렸습니다.`,
  undoneOne: (name: string) => `이름표를 되돌렸습니다 · ${name}`,
  undonePart: (all: number, done: number, kept: number) =>
    `사진 ${num(all)}장 가운데 ${num(done)}장의 이름표를 되돌렸습니다. ` +
    `${num(kept)}장은 옮긴 뒤에 바뀌어 지금 이름표를 유지했습니다.`,
  undoChanged: '이 사진은 그 뒤에 바뀌어 되돌리지 않았습니다.',
  undoRefused: (n: number, reason: string) =>
    `사진 ${num(n)}장의 이름표를 되돌리지 못했습니다. 한 장도 바뀌지 않았습니다. ${reason}`,
  undoUnknown: '되돌리기의 결과를 받지 못했습니다. 사진의 이름표를 확인하십시오.',
  given: (name: string) => `이 보기에서 붙인 이름표: ${name}`,
  undoHint: (file: string) => `Z 키를 누르면 마지막에 붙인 이름표(${file})를 되돌립니다.`,
  lastPhoto: '이 목록의 마지막 사진입니다.',

  /* 저장하는 동안 누른 키 */
  saving: '저장 중입니다. 누른 키는 적용하지 않았습니다.',
  working: '사진 목록을 읽는 중입니다. 누른 키는 적용하지 않았습니다.',
  loading: '사진이 아직 화면에 나오지 않았습니다. 누른 키는 적용하지 않았습니다.',
  waiting: (name: string) => `앞 사진을 저장한 뒤 ${to(name)} 저장합니다.`,
  notStored: (name: string) =>
    `'${name}'${particle(name, '을/를')} 저장하지 않았습니다. 이름표를 다시 선택하십시오.`,
} as const;
