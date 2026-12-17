import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { UploadPurpose } from './types';

/** 첨부 사건의 수는 사진 장수가 아니라 전송한 묶음 수다. */
export function fileReceipt(purpose: UploadPurpose | null, count: number | null) {
  if (count === null) return M.files.closed;
  if (!purpose) return L.requestFiles.unverified;
  if (purpose === 'import_labels') return L.requestFiles.labelsCount(count);
  if (count === 1 && (purpose === 'predict' || purpose === 'crop'))
    return L.requestFiles.photoAttached;
  return M.files.attachedCount(count);
}

export function filePrompt(purpose: UploadPurpose | null) {
  const R = L.requestFiles;
  if (!purpose) return { heading: R.unknownHeading, lead: R.invalid, history: M.files.history };
  switch (purpose) {
    case 'import_photos':
      return { heading: M.files.heading, lead: M.files.lead(purpose), history: M.files.history };
    case 'predict':
      return { heading: M.files.heading, lead: M.files.lead(purpose), history: R.predictHistory };
    case 'crop':
      return { heading: M.files.heading, lead: R.crop, history: R.cropHistory };
    case 'import_labels':
      return { heading: R.labelsHeading, lead: R.labels, history: R.labelsHistory };
    case 'inspect_uploaded':
      return { heading: M.files.heading, lead: R.batch, history: R.batchHistory };
  }
}
