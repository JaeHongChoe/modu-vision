import { ApiError } from '../types';
import type { ExchangeApi, LabelImportOptions, LabelPreview } from '../exchange';
import { friendlyMessage } from '../errors';

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** 서버처럼 같게 보이는 철자를 찾을 때만 접는다 (앞뒤 공백, 대소문자, 전각·반각, 정규화). */
const fold = (name: string) => name.normalize('NFKC').trim().toLocaleLowerCase();

/**
 * 가짜 어댑터의 이름표 교환: 고른 파일 수에서 합성 이름표를 만든다 (서버 검증은 실제 백엔드 시험이 한다).
 * 장면 label-spellings는 공백만 다른 두 철자를, foreign-labels는 지원하지 않는 형식의 거절을 보여 준다.
 */
export function createFakeExchange(
  speedUp: number,
  existing: (projectId: string) => string[],
  scene: ReadonlySet<string> = new Set(),
): ExchangeApi {
  const preview = (projectId: string, count: number, options: LabelImportOptions): LabelPreview => {
    const skipped = options.duplicatePolicy === 'skip' && count > 5 ? 1 : 0;
    const eligible = count - skipped;
    const base: Record<string, number> = scene.has('label-spellings')
      ? { 긁힘: Math.max(1, count - 1), '긁힘 ': 1 }
      : { scratch: Math.max(1, count), dent: Math.max(1, count - 2), crack: 3 };
    const per: Record<string, number> = Object.create(null);
    const collisions: Record<string, string> = {};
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
      if (!(name in options.mapping)) note(name);
      else if (options.mapping[name]) note(options.mapping[name]!.trim());
    }
    for (const [name, n] of Object.entries(base)) {
      const others = [...(spellings.get(fold(name)) ?? [])].filter((s) => s !== name).sort();
      if (!(name in options.mapping) && !known.includes(name) && others.length) {
        collisions[name] = names.get(fold(name)) ?? others[0]!;
        continue;
      }
      const target = name in options.mapping ? options.mapping[name]?.trim() : name.trim();
      if (target === null || target === undefined) continue;
      per[target] = (per[target] ?? 0) + n;
      const same = names.get(fold(target));
      if (same) collisions[name] = same;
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
    async importLabels(projectId, source, options, token, onJob, signal) {
      cancelled = false;
      onJob('import_fake');
      const report = preview(projectId, countOf(source), options);
      if (token !== report.previewToken)
        throw new ApiError('preview_changed', friendlyMessage('preview_changed', ''));
      if (
        Object.entries(report.classCollisions).some(([s, e]) => s !== e && !(s in options.mapping))
      )
        throw new ApiError('label_spellings', friendlyMessage('label_spellings', ''));
      for (let i = 0; i < 6; i++) {
        await sleep(250 / speedUp);
        if (signal?.aborted) throw new ApiError('aborted', '취소했습니다.');
        if (cancelled) throw new ApiError('import_cancelled', '가져오기를 중지했습니다.');
      }
      return { state: 'done', added: report.eligiblePhotos ?? report.photos, skipped: [] };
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
