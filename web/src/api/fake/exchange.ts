import { ApiError } from '../types';
import type { ExchangeApi, LabelImportOptions, LabelPreview } from '../exchange';
import { friendlyMessage } from '../errors';

const FAULTY: NonNullable<LabelPreview['faultyLines']> = [
  { file: 'labels/사진 1.txt', line: 2, reason: 'value_count' },
  { file: 'labels/사진 4.txt', line: 1, reason: 'unknown_class' },
  { file: 'labels/사진 4.txt', line: 7, reason: 'number' },
  { file: 'labels/사진 6.txt', line: 0, reason: 'encoding' },
];

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** 서버처럼 같게 보이는 철자를 찾을 때만 접는다 (앞뒤 공백, 대소문자, 전각·반각, 정규화). */
const fold = (name: string) => name.normalize('NFKC').trim().toLocaleLowerCase();

/**
 * 가짜 어댑터의 이름표 교환: 고른 파일 수에서 합성 이름표를 만든다 (서버 검증은 실제 백엔드 시험이 한다).
 * 장면 label-spellings는 공백만 다른 두 철자를, foreign-labels는 지원하지 않는 형식의 거절을 보여 준다.
 * unknown-labels는 프로젝트에 없는 이름을, faulty-labels는 읽을 수 없는 YOLO 줄을, own-labels는 이 프로젝트에서
 * 내보낸 이름표를 다시 읽는 경우를 보여 준다 (실제 서버는 프로젝트에 종류가 있으면 없는 이름을 늘 묻는다).
 */
export function createFakeExchange(
  speedUp: number,
  existing: (projectId: string) => string[],
  scene: ReadonlySet<string> = new Set(),
): ExchangeApi {
  const preview = (projectId: string, count: number, options: LabelImportOptions): LabelPreview => {
    const existingPhotos = scene.has('own-labels') ? count : count > 5 ? 1 : 0;
    const attach = (options.duplicatePolicy ?? 'attach') === 'attach';
    // 내보낸 프로젝트로 되읽기: 한 장은 이름표가 없고, 나머지는 이미 이름표가 있다 (한 장만 미확인)
    const own = scene.has('own-labels') && attach;
    const keptUnconfirmed = own && !options.replaceExisting ? ['images/IMG_0002.png'] : [];
    const keptConfirmed =
      own && !options.replaceConfirmed
        ? Array.from(
            { length: count - 2 },
            (_, i) => `images/IMG_${String(i + 3).padStart(4, '0')}.png`,
          )
        : [];
    const left = scene.has('faulty-labels') && options.leaveOutFaulty ? 3 : 0;
    const kept = keptUnconfirmed.length + keptConfirmed.length;
    const skipped = options.duplicatePolicy === 'skip' ? existingPhotos : 0;
    const eligible = count - skipped - kept - left;
    const attachedPhotos = attach ? existingPhotos - kept : 0;
    const base: Record<string, number> = scene.has('label-spellings')
      ? { 긁힘: Math.max(1, count - 1), '긁힘 ': 1 }
      : { scratch: Math.max(1, count), dent: Math.max(1, count - 2), crack: 3 };
    const per: Record<string, number> = Object.create(null);
    const collisions: Record<string, string> = Object.create(null);
    const newLabels: string[] = [];
    const known = existing(projectId);
    const names = new Map(known.map((n) => [fold(n), n]));
    // 매핑하지 않은 철자는 그대로, 매핑한 철자는 새 이름으로 센다. 같게 보이는 다른 철자가 있으면 합치지 않는다.
    const spellings = new Map<string, Set<string>>();
    const note = (name: string) => {
      const key = fold(name);
      spellings.set(key, (spellings.get(key) ?? new Set()).add(name));
    };
    known.forEach(note);
    for (const name of Object.keys(base)) {
      if (!Object.hasOwn(options.mapping, name)) note(name);
      else if (options.mapping[name]) note(options.mapping[name]!.trim());
    }
    for (const [name, n] of Object.entries(base)) {
      const others = [...(spellings.get(fold(name)) ?? [])].filter((s) => s !== name).sort();
      if (!Object.hasOwn(options.mapping, name) && !known.includes(name) && others.length) {
        collisions[name] = names.get(fold(name)) ?? others[0]!;
        continue;
      }
      const target = Object.hasOwn(options.mapping, name)
        ? options.mapping[name]?.trim()
        : name.trim();
      if (target === null || target === undefined) continue;
      per[target] = (per[target] ?? 0) + n;
      const same = names.get(fold(target));
      if (same) collisions[name] = same;
      else if (scene.has('unknown-labels') && !Object.hasOwn(options.mapping, name))
        newLabels.push(name);
    }
    return {
      previewToken: JSON.stringify([count, options]),
      photos: count,
      matchedPhotos: count,
      eligiblePhotos: eligible,
      eligibleMatches: eligible,
      sourceLabelsPerClass: base,
      reviewedPhotos: options.reviewed ? Math.max(0, eligible - (count > 4 ? 1 : 0)) : 0,
      emptyRecords: [],
      omittedPhotos: [],
      labelsPerClass: per,
      unmatchedFiles: count > 3 ? ['extra/readme.txt'] : [],
      boxesClipped: count > 4 ? 2 : 0,
      clippedFiles: count > 4 ? ['images/IMG_0003.png', 'images/IMG_0006.png'] : [],
      boxesDropped: count > 4 ? 1 : 0,
      boxesOutsideImage: count > 4 ? ['images/IMG_0004.png'] : [],
      emptyLabels: [],
      duplicatePhotos: count > 5 ? ['images/IMG_0005.png'] : [],
      classCollisions: collisions,
      pairedBy: scene.has('own-labels') ? { project: count } : {},
      existingPhotos,
      attachedPhotos,
      newPhotos: eligible - attachedPhotos,
      keptConfirmed,
      keptUnconfirmed,
      replacedPhotos: own && options.replaceExisting ? ['images/IMG_0002.png'] : [],
      projectLabels: known,
      newLabels,
      faultyLines: scene.has('faulty-labels') ? FAULTY : [],
      faultyTotal: scene.has('faulty-labels') ? FAULTY.length : 0,
      faultyFiles: scene.has('faulty-labels') ? 3 : 0,
    };
  };
  const countOf = (s: Parameters<ExchangeApi['previewLabels']>[1]) =>
    s.kind === 'folder' ? 24 : s.files.length;
  let cancelled = false;
  return {
    async previewLabels(projectId, source, options) {
      await sleep(300 / speedUp);
      if (scene.has('foreign-labels'))
        throw new ApiError(
          'invalid_labels',
          friendlyMessage('invalid_labels', '', {
            relativePath: 'export.json',
            reason: 'unsupported_format',
          }),
        );
      if (countOf(source) === 0)
        throw new ApiError(
          'invalid_labels',
          friendlyMessage('invalid_labels', '', { relativePath: 'a.xml' }),
        );
      return preview(projectId, countOf(source), options);
    },
    async labelFolders() {
      return [
        { name: '2라인 입고', subfolders: 0, photos: true },
        { name: '3라인 입고', subfolders: 4 },
      ];
    },
    async importLabels(projectId, source, options, token, onJob, signal) {
      cancelled = false;
      onJob('import_fake');
      const report = preview(projectId, countOf(source), options);
      if (token !== report.previewToken)
        throw new ApiError('preview_changed', friendlyMessage('preview_changed', ''));
      if (
        Object.entries(report.classCollisions).some(
          ([s, e]) => s !== e && !Object.hasOwn(options.mapping, s),
        )
      )
        throw new ApiError('label_spellings', friendlyMessage('label_spellings', ''));
      if (report.newLabels?.length)
        throw new ApiError('label_names', '프로젝트에 없는 이름을 먼저 정하십시오.');
      if (report.faultyTotal && !options.leaveOutFaulty)
        throw new ApiError('invalid_labels', friendlyMessage('invalid_labels', ''));
      for (let i = 0; i < 6; i++) {
        await sleep(250 / speedUp);
        if (signal?.aborted) throw new ApiError('aborted', '취소했습니다.');
        if (cancelled) throw new ApiError('import_cancelled', '가져오기를 중지했습니다.');
      }
      return { state: 'done', added: report.newPhotos ?? report.photos, skipped: [] };
    },
    async cancelLabelImport() {
      cancelled = true;
    },
    async exportLabels(_p, format) {
      return {
        blob: new Blob(['fake'], { type: 'application/zip' }),
        filename: `labels-${format}.zip`,
      };
    },
  };
}
