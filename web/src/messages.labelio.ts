/** 이름표 가져오기: 이미 있는 사진, 내보낸 이름표의 짝, 모르는 이름, 읽을 수 없는 줄. 낱말은 messages.ts의 용어 주석을 따른다. */

const n = (value: number) => value.toLocaleString('ko-KR');

export const labelIo = {
  // 이 프로그램이 내보낸 이름표
  paired: (by: Record<string, number>) => {
    const parts = [
      by['exportedName'] ? `내보낸 파일의 사진 이름으로 ${n(by['exportedName'])}장` : '',
      by['originalName'] ? `원래 사진 이름으로 ${n(by['originalName'])}장` : '',
      by['content'] ? `이름은 다르지만 같은 파일로 ${n(by['content'])}장` : '',
      by['project'] ? `이 프로젝트에 있는 사진에서 ${n(by['project'])}장` : '',
    ].filter(Boolean);
    return `이 프로그램에서 내보낸 이름표입니다. ${parts.join(', ')}의 짝을 찾았습니다.`;
  },
  changedPhotos: (count: number) =>
    `이름은 같지만 내보낸 때와 내용이 다른 사진 ${n(count)}장에는 이름표를 넣지 않습니다.`,
  ambiguousPhotos: (count: number) =>
    `어느 사진의 이름표인지 하나로 정할 수 없는 ${n(count)}장에는 이름표를 넣지 않습니다.`,
  origin:
    '가져온 이름표에는 누가 언제 가져왔는지 남습니다. 가져온 사람이 표시하거나 확인한 작업으로는 세지 않습니다.',
  authorsKept: (count: number) =>
    `파일에 적힌 작성자가 이 서버의 계정인 박스 ${n(count)}개는 작성자를 그대로 남깁니다.`,

  // 표시가 없는 사진
  withoutMarks: (count: number) => `파일에 표시가 없는 사진은 모두 ${n(count)}장입니다.`,
  confirmedEmptyKept: (count: number) =>
    `그중 내보내기 전에 불량 없음으로 확인한 ${n(count)}장은 불량 없음 확인을 그대로 가져옵니다.`,
  confirmedEmptyDropped: (count: number) =>
    `확인된 불량 없음 ${n(count)}장은 미확인으로 가져옵니다.`,
  otherEmpty: (count: number) =>
    `그중 ${n(count)}장은 이미 있는 사진이거나 빼기로 한 사진이어서 바뀌는 것이 없습니다.`,
  unconfirmedEmpty: (count: number) =>
    `그중 ${n(count)}장은 내보낼 때 확인하지 않았던 사진이어서 미확인으로 둡니다.`,
  sourceUnconfirmed: (count: number) =>
    `내보낼 때 확인하지 않았던 이름표 ${n(count)}장은 미확인으로 가져옵니다.`,

  // 이미 있는 사진
  existingTitle: '이미 있는 사진',
  existing: (count: number) => `이 프로젝트에 이미 있는 사진 ${n(count)}장`,
  sameRule:
    '파일 내용이나 픽셀이 같으면 같은 사진으로 봅니다. 이름만 같은 사진은 다른 사진으로 봅니다.',
  repeated: (count: number) =>
    `가져올 자료 안에서 같은 사진이 겹쳐 ${n(count)}장을 뺍니다. 이름표가 서로 다르면 겹친 사진을 모두 뺍니다.`,
  attach: '이미 있는 사진에 이름표 넣기 (권장)',
  skip: '이미 있는 사진은 건너뛰기',
  add: '같은 사진을 하나 더 추가하기',
  plan: (attached: number, added: number) =>
    `이름표를 넣을 기존 사진 ${n(attached)}장 · 새로 추가할 사진 ${n(added)}장`,
  nothing: '파일의 사진이 모두 이 프로젝트에 이미 있습니다. 새로 추가하거나 바꿀 것이 없습니다.',
  kept: (confirmed: number, unconfirmed: number) =>
    `이미 이름표가 있어 그대로 두는 사진: 확인 ${n(confirmed)}장 · 미확인 ${n(unconfirmed)}장`,
  keptConfirmed: (count: number) => `그대로 두는 확인 사진 ${n(count)}장`,
  keptUnconfirmed: (count: number) => `그대로 두는 미확인 사진 ${n(count)}장`,
  replace: '이미 있는 이름표를 파일의 이름표로 바꾸기',
  replaceHelp:
    '바꾸면 지금 있는 표시는 지워집니다. 파일의 표시와 지금 있는 표시를 한 사진에 함께 남기지 않습니다. 다른 도구의 파일에 표시가 없다는 것만으로는 지금 있는 표시를 지우지 않습니다.',
  replaceConfirmed: '사람이 확인한 이름표도 바꾸기',
  replaced: (count: number, confirmed: number) =>
    `이름표를 바꿀 사진 ${n(count)}장 (그중 확인한 사진 ${n(confirmed)}장)`,
  cleared: (count: number) =>
    `그중 ${n(count)}장은 지금 있는 표시를 지우고 불량 없음으로 저장합니다.`,
  protectedPhotos: (count: number) => `이름표를 넣을 수 없는 기존 사진 ${n(count)}장`,
  protectedReason: {
    holdout: '현장 성능 확인용으로 따로 둔 사진입니다.',
    expert: '전문가 확인을 기다리는 사진입니다.',
    proposal: '제안된 표시를 먼저 확인해야 합니다.',
    not_yours: '사진을 추가한 사람이나 프로젝트 관리자만 넣을 수 있습니다.',
    claimed: '다른 사람이 작업하고 있습니다.',
    unreadable: '저장된 원본을 읽을 수 없습니다.',
    label_request:
      '이름표 확인 요청이 확인 대기입니다. 확정되거나 요청을 취소한 뒤에 가져오십시오.',
    missed_defect:
      '모델이 찾지 못한 불량이어서 가져오기로 바꾸지 않습니다. ‘결과 확인’의 이 사진에서 ‘이름표 확인 요청’에 사유를 적으십시오. 다른 사람이 확정하면 바뀝니다.',
  } as Record<string, string>,
  replacedDone: (count: number, confirmed: number) =>
    `이름표를 바꾼 사진 ${n(count)}장 (그중 확인한 사진 ${n(confirmed)}장)`,
  clearedDone: (count: number) =>
    `그중 ${n(count)}장은 있던 표시를 지우고 불량 없음으로 저장했습니다.`,
  keptDone: (confirmed: number, unconfirmed: number) =>
    `이미 이름표가 있어 그대로 둔 사진: 확인 ${n(confirmed)}장 · 미확인 ${n(unconfirmed)}장`,
  applied: (attached: number, added: number) =>
    added
      ? `기존 사진 ${n(attached)}장에 이름표를 저장하고 사진 ${n(added)}장을 새로 추가했습니다.`
      : `기존 사진 ${n(attached)}장에 이름표를 저장했습니다. 새로 추가한 사진은 없습니다.`,
  halfDone: (added: number, remaining: number) =>
    `새 사진 ${n(added)}장은 추가했지만 이미 있는 사진 ${n(remaining)}장의 이름표는 저장하지 못했으니, 같은 자료로 미리보기부터 다시 실행해 나머지를 저장하십시오.`,
  appliedAgain:
    '같은 자료를 다시 가져오려면 폴더를 다시 고르고 미리보기부터 하십시오. 이미 이름표가 있는 사진은 그대로 둡니다. 이 화면의 가져오기 단추는 다시 누를 수 없습니다.',

  // 프로젝트에 없는 이름
  unknownNames: (count: number) =>
    `이 프로젝트에 없는 이름이 ${n(count)}개 있습니다. 새 종류인지, 이미 있는 종류와 같은지 이름마다 정하십시오. 정하기 전에는 아무것도 저장하지 않습니다.`,
  projectKinds: (names: string[]) => `이 프로젝트의 종류: ${names.join(', ')}`,
  kindOf: (name: string) => `${name}의 종류`,
  choose: '정하십시오',
  newKind: '새 종류로 추가',
  sameAs: (name: string) => `‘${name}’와(과) 같은 종류`,
  mapHelp: '정한 뒤에는 미리보기를 다시 실행하십시오.',

  // 읽을 수 없는 줄
  faultyTitle: (lines: number, files: number) =>
    `읽을 수 없는 줄이 ${n(lines)}개 있습니다 (이름표 파일 ${n(files)}개). 아직 아무것도 가져오지 않았습니다.`,
  faultyLeft: (files: number) => `읽을 수 없는 이름표 파일 ${n(files)}개와 그 사진은 뺍니다.`,
  faultyLine: (file: string, line: number, reason: string) =>
    line ? `${file} · ${n(line)}번째 줄 · ${reason}` : `${file} · 파일 전체 · ${reason}`,
  faultyFirst: (shown: number, total: number) =>
    `전체 ${n(total)}개 가운데 처음 ${n(shown)}개를 보여 줍니다.`,
  faultyReason: {
    encoding: '글자를 읽을 수 없습니다(UTF-8이 아님).',
    class_number: '첫 값이 이름표 번호가 아닙니다.',
    unknown_class: '이름 목록에 없는 이름표 번호입니다.',
    value_count: '좌표의 개수가 맞지 않습니다.',
    number: '숫자가 아닌 좌표가 있습니다.',
    corner_count: '꼭짓점 4개의 좌표가 아닙니다.',
  } as Record<string, string>,
  leaveOut: (files: number) => `이 파일 ${n(files)}개를 빼고 다시 미리보기`,
  stop: '가져오기 그만두기',

  // 도우미의 승인 카드
  cardAdd: (count: number) => `이미 있는 사진과 같은 사진 ${n(count)}장도 하나 더 추가합니다.`,
  cardSkip: (count: number) => `이미 있는 사진과 같은 사진 ${n(count)}장은 건너뜁니다.`,
  cardConfirmedEmpty: (count: number) => `표시 없이 불량 없음으로 확인할 사진 ${n(count)}장`,
  cardProtected: (count: number) => `이름표를 넣을 수 없어 그대로 두는 기존 사진 ${n(count)}장`,
  cardNames: (count: number) =>
    `어떤 종류인지 정해야 하는 이름이 ${n(count)}개 있어 여기에서는 가져올 수 없습니다. 사진과 이름표 화면의 ‘이름표 가져오기’에서 이름마다 종류를 정하고 가져오십시오.`,
  cardFaulty: (count: number) =>
    `읽을 수 없는 줄이 ${n(count)}개 있어 여기에서는 가져올 수 없습니다. 사진과 이름표 화면의 ‘이름표 가져오기’에서 그 줄을 확인하고 뺄지 정하십시오.`,

  // 서버에 등록된 폴더 (분류)
  folderWith: (name: string, count: number, more: boolean) =>
    `${name} (하위 폴더 ${n(count)}개${more ? ' 이상' : ''})`,
  folderWithout: (name: string) => `${name} (하위 폴더 없음)`,
  folderUnread: (name: string) => `${name} (지금 읽을 수 없음)`,
  folderHint:
    '분류는 하위 폴더의 이름을 종류로 씁니다. 하위 폴더가 없는 폴더를 고르면 사진이 이름표 없이 들어옵니다.',

  exportPeople:
    '내보낸 파일에는 사진을 확인한 사람과 박스를 그린 사람의 계정 이름, 사진 파일의 고유값이 함께 들어갑니다. 다시 가져올 때 짝과 작성자를 찾는 데 씁니다.',
} as const;
