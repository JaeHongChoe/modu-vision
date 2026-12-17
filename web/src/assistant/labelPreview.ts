import { exchange as E } from '../messages.site';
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
type Counts = Record<(typeof keys)[number], number>;
const count = (n: unknown): n is number =>
  typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;

function summary(value: unknown) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const p = value as Counts;
  if (
    !keys.every((key) => count(p[key])) ||
    p.photos === 0 ||
    p.emptyPhotos < p.photos - p.matchedPhotos ||
    Math.max(p.matchedPhotos, p.emptyPhotos, p.duplicatePhotos) > p.photos
  )
    return null;
  const lines = [`사진 ${num(p.photos)}장 중 이름표 자료와 연결된 사진 ${num(p.matchedPhotos)}장`];
  if (!p.matchedPhotos) lines.push('이름표 없이 사진만 가져옵니다.');
  else if (p.matchedPhotos < p.photos)
    lines.push(`연결되지 않은 사진 ${num(p.photos - p.matchedPhotos)}장은 확인 대기로 남습니다.`);
  if (p.unmatchedFiles) lines.push(`짝을 찾지 못한 파일 ${num(p.unmatchedFiles)}개`);
  if (p.emptyPhotos) {
    lines.push(`이름표가 없는 사진 ${num(p.emptyPhotos)}장`);
    // 자료와 짝이 없는 사진도 빈 이름표에 포함된다. 도형을 건너뛰거나 모두 제외한 때도 있다.
    const linkedEmpty = p.emptyPhotos - (p.photos - p.matchedPhotos);
    if (linkedEmpty > 0)
      lines.push(
        `그중 ${num(linkedEmpty)}장은 파일이 연결됐지만 적용할 이름표가 없습니다. 빠진 표시가 없는지 확인하십시오.`,
      );
  }
  if (p.clipped) lines.push(`가장자리에서 잘라 가져올 도형 ${num(p.clipped)}개`);
  if (p.dropped) lines.push(`제외할 도형 ${num(p.dropped)}개 · 해당 사진은 확인 대기로 남습니다.`);
  if (p.duplicatePhotos) lines.push(`중복 사진 ${num(p.duplicatePhotos)}장`);
  if (p.mergedClasses) lines.push(`기존 이름표와 이름이 겹치는 종류 ${num(p.mergedClasses)}개`);
  return lines;
}

export const missingPreview =
  '이름표 미리보기와 확인 상태를 확인할 수 없습니다. 거절한 뒤 다시 미리 보십시오.';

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
    if (!totals) return null;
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
    return [...lines, '아직 프로젝트에 가져오지 않았습니다.'];
  }
  if (result.applied !== true) return ['사진과 이름표에서 가져온 자료를 확인하십시오.'];
  const lines = [
    count(result.added) ? `가져온 사진 ${num(result.added)}장` : '가져오기를 요청했습니다.',
  ];
  if (count(result.skippedCount) && result.skippedCount)
    lines.push(`가져오지 않은 파일 ${num(result.skippedCount)}개`);
  if (result.reviewed === false) lines.push('학습 전에 사진마다 이름표를 검토하십시오.');
  else lines.push('사진과 이름표에서 확인 대기로 남은 사진을 검토하십시오.');
  return lines;
}
