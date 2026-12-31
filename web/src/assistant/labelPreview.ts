import { exchange as E } from '../messages.site';
import { labelIo as O } from '../messages.labelio';
import { num } from '../domain/num';
import type { ApprovalItem } from './timeline';

const keys = [
  'photos',
  'matchedPhotos',
  'emptyPhotos',
  'duplicatePhotos',
  'unmatchedFiles',
  'mergedClasses',
  'clipped',
  'dropped',
] as const;
/** 이미 있는 사진과 먼저 물어야 할 것. 이 값을 보내기 전의 기록에는 하나도 없다 */
const existingKeys = [
  'eligiblePhotos',
  'eligibleMatches',
  'attached',
  'new',
  'keptConfirmed',
  'keptUnconfirmed',
  'replaced',
  'replacedConfirmed',
  'cleared',
  'protected',
  'repeated',
  'skippedCopies',
  'addedCopies',
  'confirmedEmpty',
  'unknownNames',
  'faultyLines',
] as const;
type Counts = Record<(typeof keys)[number], number>;
type Existing = Record<(typeof existingKeys)[number], number>;
const count = (n: unknown): n is number =>
  typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;

const isObject = (value: unknown): value is Record<string, unknown> =>
  Boolean(value) && typeof value === 'object' && !Array.isArray(value);

/** 기존 사진에 관한 수. 옛 기록이면 null, 일부만 있거나 서로 맞지 않으면 undefined */
function existing(value: unknown): Existing | null | undefined {
  if (!isObject(value) || !existingKeys.some((key) => value[key] !== undefined)) return null;
  if (!existingKeys.every((key) => count(value[key]))) return undefined;
  const e = value as Existing;
  return e.replacedConfirmed > e.replaced ||
    e.cleared > e.replaced ||
    e.replaced > e.attached ||
    e.attached + e.new !== e.eligiblePhotos ||
    e.eligibleMatches > e.eligiblePhotos
    ? undefined
    : e;
}

/** 가져오기 화면이 저장하기 전에 사람에게 묻는 것이 남아 있으면 카드에서는 승인하지 않는다. */
function refusal(e: Existing | null | undefined) {
  if (!e) return null;
  if (e.faultyLines) return O.cardFaulty(e.faultyLines);
  if (e.unknownNames) return O.cardNames(e.unknownNames);
  return e.eligiblePhotos ? null : O.nothing;
}

function existingLines(e: Existing, done: boolean) {
  const lines: string[] = [];
  if (!done && e.attached + e.keptConfirmed + e.keptUnconfirmed + e.protected)
    lines.push(O.plan(e.attached, e.new));
  if (e.keptConfirmed + e.keptUnconfirmed)
    lines.push((done ? O.keptDone : O.kept)(e.keptConfirmed, e.keptUnconfirmed));
  if (e.replaced) lines.push((done ? O.replacedDone : O.replaced)(e.replaced, e.replacedConfirmed));
  if (e.cleared) lines.push((done ? O.clearedDone : O.cleared)(e.cleared));
  if (e.protected) lines.push(O.cardProtected(e.protected));
  if (done) return lines;
  if (e.repeated) lines.push(O.repeated(e.repeated));
  if (e.skippedCopies) lines.push(O.cardSkip(e.skippedCopies));
  if (e.addedCopies) lines.push(O.cardAdd(e.addedCopies));
  if (e.confirmedEmpty) lines.push(O.cardConfirmedEmpty(e.confirmedEmpty));
  return lines;
}

function summary(value: unknown) {
  if (!isObject(value)) return null;
  const p = value as Counts;
  const e = existing(value);
  // 이미 있어 그대로 두는 사진은 가져올 사진이 아니다. 빈 이름표는 가져올 사진에서만 센다.
  const total = e ? e.eligiblePhotos : p.photos;
  const matched = e ? e.eligibleMatches : p.matchedPhotos;
  if (
    e === undefined ||
    !keys.every((key) => count(p[key])) ||
    p.photos === 0 ||
    p.emptyPhotos < total - matched ||
    Math.max(p.matchedPhotos, p.emptyPhotos, p.duplicatePhotos, total) > p.photos
  )
    return null;
  const lines = [`사진 ${num(p.photos)}장 중 이름표 자료와 연결된 사진 ${num(p.matchedPhotos)}장`];
  if (e) lines.push(...existingLines(e, false));
  if (total && !matched) lines.push('이름표 없이 사진만 가져옵니다.');
  else if (matched < total)
    lines.push(`연결되지 않은 사진 ${num(total - matched)}장은 확인 대기로 남습니다.`);
  if (p.unmatchedFiles) lines.push(`짝을 찾지 못한 파일 ${num(p.unmatchedFiles)}개`);
  if (p.emptyPhotos) {
    lines.push(`이름표가 없는 사진 ${num(p.emptyPhotos)}장`);
    // 자료와 짝이 없는 사진도 빈 이름표에 포함된다. 도형을 건너뛰거나 모두 제외한 때도 있다.
    const linkedEmpty = p.emptyPhotos - (total - matched);
    if (linkedEmpty > 0)
      lines.push(
        `그중 ${num(linkedEmpty)}장은 파일이 연결됐지만 적용할 이름표가 없습니다. 빠진 표시가 없는지 확인하십시오.`,
      );
  }
  if (p.clipped) lines.push(`가장자리에서 잘라 가져올 도형 ${num(p.clipped)}개`);
  if (p.dropped) lines.push(`제외할 도형 ${num(p.dropped)}개 · 해당 사진은 확인 대기로 남습니다.`);
  if (!e && p.duplicatePhotos) lines.push(`중복 사진 ${num(p.duplicatePhotos)}장`);
  if (p.mergedClasses) lines.push(`기존 이름표와 이름이 겹치는 종류 ${num(p.mergedClasses)}개`);
  return lines;
}

/** 이 카드로는 가져올 수 없는 까닭. 승인 단추 대신 이 문장을 보인다. */
export function missingPreview({ target: t }: ApprovalItem) {
  return (
    (t.applying === true && refusal(existing(t.labelPreview))) ||
    '이름표 미리보기와 확인 상태를 확인할 수 없습니다. 거절한 뒤 다시 미리 보십시오.'
  );
}

export function labelChanges({ tool, target: t }: ApprovalItem) {
  if (
    typeof t.reviewed !== 'boolean' ||
    typeof t.applying !== 'boolean' ||
    !t.format ||
    !Object.hasOwn(E.formats, t.format)
  )
    return null;
  const folder = tool === 'import_labels_folder';
  const lines = [`파일 형식 · ${E.formats[t.format]}`];
  if (folder) {
    if (typeof t.folder !== 'string' || !t.folder.trim()) return null;
    lines.push(`입력 폴더 · ${t.folder}`);
  }
  if (t.applying) {
    const totals = summary(t.labelPreview);
    // 가져오기 화면이 먼저 묻는 것이 남아 있으면 카드에서는 승인할 수 없다.
    if (!totals || refusal(existing(t.labelPreview))) return null;
    lines.push(...totals);
  } else if (folder) lines.push('미리보기만 합니다. 가져오기는 따로 승인합니다.');
  else return null;
  if (t.firstCornerAtHead) lines.push('방향 있음이 켜진 경우 첫 꼭짓점을 머리 쪽으로 봅니다.');
  for (const [source, destination] of Object.entries(t.mapping ?? {}))
    lines.push(`'${source}' → ${destination === null ? '건너뛰기' : `'${destination}'`}`);
  if (t.applying)
    lines.push(
      t.reviewed ? E.reviewed : E.unreviewed,
      t.reviewed
        ? '검토를 마친 자료만 승인하십시오. 확인한 상태로 저장된 사진은 바로 학습에 쓰입니다.'
        : E.unreviewedHelp,
    );
  return lines;
}

export function labelReceipt(result: Record<string, unknown>) {
  if (result.applied === false) {
    const lines = summary(result.labelPreview) ?? ['사진 수를 확인하지 못했습니다.'];
    const why = refusal(existing(result.labelPreview));
    return [...lines, ...(why ? [why] : []), '아직 프로젝트에 가져오지 않았습니다.'];
  }
  if (result.applied !== true) return ['사진과 이름표에서 가져온 자료를 확인하십시오.'];
  const e = existing(result.labelPreview);
  const added = count(result.added) ? result.added : null;
  const lines = [
    e?.attached
      ? O.applied(e.attached, added ?? e.new)
      : added !== null
        ? `가져온 사진 ${num(added)}장`
        : '가져오기를 요청했습니다.',
    ...(e ? existingLines(e, true) : []),
  ];
  if (count(result.skippedCount) && result.skippedCount)
    lines.push(`가져오지 않은 파일 ${num(result.skippedCount)}개`);
  if (result.reviewed === false) lines.push('학습 전에 사진마다 이름표를 검토하십시오.');
  else lines.push('사진과 이름표에서 확인 대기로 남은 사진을 검토하십시오.');
  return lines;
}
