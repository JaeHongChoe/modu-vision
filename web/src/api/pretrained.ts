import type { PendingUpload, PretrainedFile, PretrainedFiles } from './setup';

export type FileApproval = { kind: 'approve'; licenceNote: string; upload?: PendingUpload };
export type FileAction =
  FileApproval | { kind: 'send'; file: File } | { kind: 'discard'; upload: PendingUpload };

/** 해시가 일치해도 승인 기록은 별도다. 제출한 근거와 경로, 승인자와 시각까지 있어야 한다. */
export function approvalReceipt(
  files: PretrainedFiles,
  target: PretrainedFile,
  request: FileApproval,
): PretrainedFile | null {
  if (!Array.isArray(files?.items)) return null;
  const matches = files.items.filter((item) => item?.recipe === target.recipe);
  const item = matches[0];
  if (
    matches.length !== 1 ||
    !item ||
    item.state !== 'approved' ||
    item.pendingUpload != null ||
    item.task !== target.task ||
    item.model !== target.model ||
    item.fileName !== target.fileName ||
    item.sha256 !== target.sha256 ||
    !Number.isSafeInteger(item.sizeBytes) ||
    !item.sizeBytes ||
    item.sizeBytes < 0 ||
    (request.upload && item.sizeBytes !== request.upload.sizeBytes) ||
    item.licenceNote !== request.licenceNote ||
    item.approvedVia !== (request.upload ? 'upload' : 'server_path') ||
    typeof item.approvedBy !== 'string' ||
    !item.approvedBy.trim() ||
    typeof item.approvedAt !== 'string' ||
    !Number.isFinite(Date.parse(item.approvedAt))
  )
    return null;
  return item;
}

/** 응답 뒤에 다시 읽은 파일도 같은 기록인지 대조한다. */
export function currentApproval(receipt: PretrainedFile, item: PretrainedFile) {
  return (
    item.state === 'approved' &&
    item.recipe === receipt.recipe &&
    item.sha256 === receipt.sha256 &&
    item.task === receipt.task &&
    item.model === receipt.model &&
    item.fileName === receipt.fileName &&
    item.sizeBytes === receipt.sizeBytes &&
    item.approvedAt === receipt.approvedAt &&
    item.approvedBy === receipt.approvedBy &&
    item.approvedVia === receipt.approvedVia &&
    item.licenceNote === receipt.licenceNote &&
    item.pendingUpload == null
  );
}
