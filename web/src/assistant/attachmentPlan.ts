import { ApiError, type TaskKind } from '../api/types';
import { formatBytes } from '../domain/format';
import { planUpload, relativePathOf, type UploadPlan } from '../domain/uploadPlan';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { planLabels, labelIssue } from './labelAttachment';
import type { UploadPurpose as Purpose } from './types';
export type { UploadPurpose as Purpose } from './types';

/** 서버의 요청 크기 한도(256 MiB)보다 작게 묶는다. 한 요청에는 묶음 30개까지 허용한다. */
const BATCH_BYTES = 200 * 1024 * 1024;
const BATCH_FILES = 500;
const MAX_HANDLES = 30;

export const singlePhoto = (purpose: Purpose) => purpose === 'predict' || purpose === 'crop';

export function planAttachment(
  files: File[],
  purpose: Purpose,
  task: TaskKind | undefined,
): UploadPlan {
  const skipped: UploadPlan['skipped'] = [];
  const visible = files.filter((file) => {
    const name = relativePathOf(file);
    if (!name.split(/[\\/]/).some((part) => part.startsWith('.'))) return true;
    skipped.push({ name, reason: 'hidden' });
    return false;
  });
  const plan =
    purpose === 'import_labels'
      ? planLabels(visible)
      : planUpload(visible, {
          flat: task === 'location' || task === 'segmentation' || purpose !== 'import_photos',
          sidecars: task === 'segmentation' && purpose === 'import_photos',
          batchFiles: BATCH_FILES,
          batchBytes: BATCH_BYTES,
        });
  return { ...plan, skipped: [...skipped, ...plan.skipped] };
}

/** 선택 내용과 실제 전송 대상은 같다. 사용자가 한 장을 다시 선택할 때까지 임의로 줄이지 않는다. */
export function attachmentIssue(plan: UploadPlan, purpose: Purpose) {
  const R = L.requestFiles;
  if (purpose === 'import_labels') {
    const issue = labelIssue(plan);
    if (issue) return issue;
  }
  if (!plan.files) return M.attachNone;
  if (singlePhoto(purpose) && (plan.files !== 1 || plan.skipped.length))
    return purpose === 'crop' ? R.cropOne : M.attachPredictOne;
  if (purpose === 'inspect_uploaded' && plan.skipped.length) return R.batchOnly;
  if (
    (purpose === 'inspect_uploaded' || purpose === 'import_labels') &&
    (plan.batches.length !== 1 || plan.files > BATCH_FILES || plan.bytes > BATCH_BYTES)
  )
    return R.singleBatch;
  if (plan.batches.length > MAX_HANDLES) return M.attachTooMany(MAX_HANDLES);
  return null;
}

export function attachmentSize(bytes: number) {
  return bytes < 1024 ? M.attachBytes(Math.round(bytes)) : formatBytes(bytes);
}

export function uploadProblem(error: unknown, pending = false): string {
  if (error instanceof ApiError) {
    if (error.code === 'http-412') return pending ? L.filesNotSent : L.providerChanged;
    if (error.code === 'aborted') return M.uploadCancelled;
    if (
      error.code === 'upload_quota' ||
      error.code === 'job_quota' ||
      error.code === 'disk_nearly_full'
    )
      return error.message;
  }
  return pending ? M.files.sendFailed : M.uploadFailed;
}
