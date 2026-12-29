import { anomaly as A, assistant as M, server } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { friendlyMessage } from '../api/errors';
import { labelName, toolTitle, type ApprovalItem, type StepItem, type Timeline } from './timeline';
import { projectChanges } from './projectChanges';
import { keyChange, revokedKey, webhookChange } from './deliveryApproval';
import { savedThresholds, settingsChange } from './settingsApproval';
import { modelNumber } from '../domain/modelNames';
import { lifecycle } from '../messages.lifecycle';
import { record } from '../messages.record';
import { copyReceipt } from './operationApproval';
import { comparisonSummary, modelSummary } from './modelSummary';
import { trendLines } from './trendSummary';
import { countLines, projectLines } from './photoSummary';
import { labelChanges, labelReceipt, missingPreview } from './labelPreview';
import { inspectionChanges, missingInspection } from './inspectionApproval';
import { jobApproval } from './jobApproval';
import { featureJobText, jobText, startJobKind } from './jobProgress';
import { inspectionReceipt, inspectionText, isInspectionStart } from './inspectionProgress';
import { gpuChange, gpuSummary, incompleteSettings, roleName } from './settingsSummary';

/** 한 단계를 평이한 문장으로 옮긴다: 어떤 작업인지(title), 무엇에 대해서인지(on), 결과 숫자(lines). */
export interface StepText {
  title: string;
  lines: string[];
  warningLines?: number[];
  attention?: string;
  accepted?: boolean;
}

type Labels = Pick<Timeline, 'aliases' | 'aliasOrder'>;
const str = (v: unknown): string | null => (typeof v === 'string' ? v : null);
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const obj = (v: unknown): Record<string, unknown> | null =>
  v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;

/** 방금 기록한 합격이 두 번째 사람을 기다리는가 (서버는 합격일 때만 이 값을 넘긴다). */
const secondWaits = (r: Record<string, unknown>) =>
  r.secondCheck === 'pending' || r.secondCheck === 'unmatched';

export function jobTitle(step: StepItem): string {
  if (step.tool === 'watch_control') return L.inspectionStatus.watchChange;
  if (step.tool === 'search_models') return L.jobStatus.startingSearch;
  if (step.tool === 'start_prelabel') return L.jobStatus.startingPrelabel;
  if (step.tool === 'get_job') {
    if (step.job === 'search') return L.jobStatus.search;
    if (step.job === 'prelabel') return L.jobStatus.prelabel;
    if (step.job === 'import') return M.jobImport;
    if (step.job === 'training') return M.jobTraining;
  }
  return toolTitle(step.tool, step.operationTitle);
}

export function describeStep(step: StepItem, labels: Labels, statusInBadge = false): StepText {
  const title = jobTitle(step);
  if (step.status === 'failed') {
    if (step.tool === 'cancel_job' && step.failureCode === 'assistant_job_unknown')
      return { title, attention: L.checkStatus, lines: [] };
    return { title, lines: [M.results.failed(step.httpStatus)] };
  }
  if (step.result?.readProblem === 'disk_nearly_full')
    return { title, lines: [friendlyMessage('disk_nearly_full', '')], warningLines: [0] };
  if (!step.result || (step.status === 'running' && !(step.tool === 'get_job' && step.progress)))
    return { title, lines: [] };
  const r = step.result;
  const featureJob = featureJobText(title, step);
  if (featureJob) return featureJob;
  if (isInspectionStart(step.tool)) return inspectionReceipt(title, step.tool, r);
  const lines: string[] = [];
  if (
    (step.tool === 'import_photos' || step.tool === 'get_job') &&
    r.kind === 'import' &&
    r.state === 'done'
  ) {
    const added = num(r.added),
      skipped = num(r.skippedCount),
      format = num(r.unsupportedFormatCount);
    if (
      added !== null &&
      skipped !== null &&
      Number.isSafeInteger(added) &&
      Number.isSafeInteger(skipped) &&
      Math.min(added, skipped) >= 0
    ) {
      lines.push(L.importCount(added, skipped));
      if (format !== null && Number.isSafeInteger(format) && format > 0 && format <= skipped)
        lines.push(L.formatSkipped(format, server.skipReason.unsupported_format));
      return { title, lines, warningLines: skipped > 0 ? lines.map((_, i) => i) : [] };
    }
  }
  if (startJobKind(step.tool) || step.tool === 'get_job' || step.tool === 'cancel_job')
    return jobText(title, step, statusInBadge);
  switch (step.tool) {
    case 'drift_thresholds':
      lines.push(...savedThresholds(r));
      break;
    case 'get_gpu_settings':
    case 'set_gpu_settings':
      lines.push(gpuSummary(r) ?? 'GPU 설정값을 확인하지 못했습니다.');
      if (step.tool === 'get_gpu_settings') lines.push('저장된 설정은 GPU로 학습할 때 적용됩니다.');
      break;
    case 'list_projects':
      if (Array.isArray(r.items)) lines.push(M.results.projects(r.items.length));
      break;
    case 'create_project':
      lines.push(M.results.created);
      break;
    case 'get_project':
      return { title, ...projectLines(r, labels) };
    case 'patch_project':
      if (typeof r.normalLabel === 'string')
        lines.push(M.results.normalLabel(labelName(labels, r.normalLabel)));
      else lines.push(M.results.saved);
      break;
    case 'revoke_inference_key': {
      const id = revokedKey(r);
      if (!id) return { title, lines: [L.lineKey.endings.keyUnknown.title], warningLines: [0] };
      lines.push(L.lineKey.revoked(id));
      break;
    }
    case 'delete_project':
      if (r.complete !== true) {
        return {
          title,
          lines: [r.complete === false ? L.removal.leftover : L.removal.unknown],
          warningLines: [0],
        };
      }
      lines.push(L.removal.done);
      break;
    case 'delete_photo':
    case 'delete_photos':
    case 'delete_label':
      lines.push(M.results.deleted);
      break;
    case 'list_photos': {
      const counts = obj(r.counts);
      if (counts) lines.push(...countLines(counts, labels));
      break;
    }
    case 'model_results':
      return modelSummary(r, labels);
    case 'compare_models':
      return comparisonSummary(title, r);
    case 'predict': {
      const verdict = typeof r.verdict === 'string' ? r.verdict : null;
      if (verdict)
        lines.push(
          M.results.judged(
            M.results.verdict[verdict] ?? verdict,
            typeof r.prediction === 'string' ? labelName(labels, r.prediction) : null,
            num(r.confidence),
          ),
        );
      else lines.push(M.results.done);
      break;
    }
    case 'photo_thumbnail':
    case 'anomaly_heatmap':
    case 'detection_original':
    case 'get_mask':
    case 'mask_overlay':
    case 'inspection_image':
      lines.push(M.results.seen);
      break;
    case 'put_mask':
      lines.push(M.results.maskSaved);
      break;
    case 'import_labels':
    case 'import_labels_folder':
    case 'import_staged_labels':
      lines.push(...labelReceipt(r));
      break;
    case 'operation_trends':
      return { title, ...trendLines(r) };
    case 'inspection_folders':
      if (!Array.isArray(r.input) || !Array.isArray(r.output))
        return { title, lines: [M.results.inspection.missingCount], warningLines: [0] };
      lines.push(M.results.inspection.folders(r.input.length, r.output.length));
      break;
    case 'decisions':
    case 'search_decisions':
    case 'list_inspections':
    case 'inspection_results': {
      const messages = M.results.inspection;
      if (step.tool === 'decisions' && typeof r.downloadUrl === 'string') {
        lines.push(L.download.prepare);
        break;
      }
      if (!Array.isArray(r.items) || !r.items.every(obj))
        return { title, lines: [messages.missingCount], warningLines: [0] };
      const n = r.items.length;
      if (step.tool === 'list_inspections') {
        lines.push(messages.list(n));
        if (num(r.nextOffset) !== null) lines.push(messages.mayContinue);
        break;
      }
      if (step.tool === 'inspection_results') {
        const total = num(r.total);
        if (r.total != null && (total === null || !Number.isSafeInteger(total) || total < n))
          return { title, lines: [messages.missingCount], warningLines: [0] };
        lines.push(messages.rows(n, total));
      } else {
        lines.push(messages.records(n, step.tool === 'search_decisions'));
      }
      if (r.nextCursor != null) lines.push(messages.more);
      break;
    }
    case 'watch_control':
    case 'inspection_status':
    case 'cancel_inspection':
      return inspectionText(
        title,
        r,
        (label) => labelName(labels, label),
        step.tool === 'cancel_inspection',
      );
    case 'review_region':
      lines.push(r.passEnded === true ? L.decision.regionPassEnded : L.decision.regionSaved);
      break;
    case 'confirm_line':
      lines.push(
        r.recordedAs === 'disagreement'
          ? L.decision.disagreed
          : secondWaits(r)
            ? r.undone === true
              ? L.decision.undoneWaiting
              : L.decision.savedWaiting
            : r.undone === true
              ? L.decision.lineUndone
              : L.decision.lineSaved,
        ...recorded(r),
      );
      break;
    case 'review_inspection':
      lines.push(
        r.recordedAs === 'disagreement'
          ? L.decision.disagreed
          : secondWaits(r)
            ? L.decision.savedWaiting
            : L.decision.saved,
        ...recorded(r),
      );
      break;
    case 'undo_inspection':
      if (r.tookBack === 'agreement' || r.tookBack === 'opinion') {
        const own = L.decision.ownUndo;
        lines.push(
          r.tookBack === 'agreement' ? own.agreementDone : own.opinionDone,
          ...recorded(r),
        );
        break;
      }
      lines.push(
        r.recordedAs === 'disagreement'
          ? L.decision.disagreed
          : secondWaits(r)
            ? L.decision.undoneWaiting
            : r.needsReview === true
              ? L.decision.needsReview
              : r.verdict === 'REVIEW'
                ? M.results.inspection.undone
                : r.needsReview === false && (r.verdict === 'OK' || r.verdict === 'NG')
                  ? L.decision.automatic(M.results.verdict[r.verdict]!)
                  : L.decision.undone,
      );
      break;
    case 'describe_model':
      lines.push(M.results.modelDescribed);
      break;
    case 'training_preflight': {
      const status = str(r.status);
      lines.push(M.results.preflight(status));
      break;
    }
    case 'candidate_training_estimate': {
      const seconds = num(r.estimatedSeconds);
      lines.push(M.results.candidateEstimate(seconds));
      break;
    }
    case 'reindex_photos':
    case 'verify_photos': {
      const indexed = step.tool === 'reindex_photos';
      const count = num(indexed ? r.indexed : r.verified);
      const O = record.originals;
      if (count === null || !Number.isSafeInteger(count) || count < 0)
        return { title, lines: [O.receiptMissing], warningLines: [0] };
      lines.push(indexed ? O.reindexed(count) : O.verified(count));
      break;
    }
    case 'copy_inspection':
      return copyReceipt(title, r);
    case 'archive_inspection':
      lines.push(lifecycle.archiveDone);
      break;
    case 'delete_inspection':
      lines.push(L.operation.deleted);
      break;
    case 'inspection_csv':
    case 'download_model_package':
    case 'mask_labelme':
    case 'export_labels':
    case 'download_report':
    case 'export_snapshot':
      lines.push(L.download.prepare);
      break;
    case 'patch_photo':
    case 'bulk_move':
    case 'create_label':
    case 'rename_label':
    case 'put_annotation':
      lines.push(M.results.saved);
      break;
    default:
      lines.push(M.results.done);
  }
  return { title, lines };
}

/** 서버의 승인 상세(approval_labels.py)와 같은 이름을 쓴다. 두 표가 같은지는 시험이 대조한다. */
export const REVIEW_ACTIONS: Record<string, string> = {
  claim: '맡기',
  release: '맡기 해제',
  takeover: '인계받기',
  resolve: '해결',
  agree: '동의',
  disagree: '의견 다름',
  decide: '두 번째 판정 기록',
};

/** 저장한 뒤 서버가 답한 지금 판정. 의견과 다를 수 있다. */
function recorded(r: Record<string, unknown>): string[] {
  const verdict = typeof r.standing === 'string' ? M.results.verdict[r.standing] : undefined;
  return verdict ? [L.decision.recorded(verdict)] : [];
}

/** 승인 카드가 말해야 할 것: 무엇이 영향을 받는가. 서버가 알려 준 값만 쓰고 모르는 값은 '?'로 둔다. */
export function describeApproval(
  a: ApprovalItem,
  labels: Labels,
  person: (username: string) => string = (username) => username,
): string[] {
  const lines: string[] = [];
  if (a.tool === 'patch_project' && a.target.previousProject !== undefined)
    return projectChanges(a.target) ?? [L.project.missing];
  switch (a.tool) {
    case 'anomaly_auto_ok': {
      const { project_id, model_id, enabled, reason, threshold } = a.target;
      if (typeof enabled === 'boolean') lines.push(enabled ? A.enable : A.disable);
      if (project_id) lines.push(A.approvalProject(project_id));
      if (model_id) lines.push(A.approvalModel(model_id));
      if (a.photoCount !== null) lines.push(A.approvalPhotos(a.photoCount));
      if (a.modelCount !== null) lines.push(A.approvalModels(a.modelCount));
      if (reason) lines.push(A.reasons[reason] ?? reason);
      if (typeof threshold === 'number') lines.push(A.thresholdLine(threshold));
      break;
    }
    case 'delete_project':
      lines.push(M.approval.projectDelete(a.photoCount, a.modelCount));
      break;
    case 'delete_photos':
      lines.push(M.approval.photosDelete(a.target.ids?.length ?? 0, a.photoCount));
      break;
    case 'delete_photo':
      lines.push(M.approval.photoDelete(a.photoCount));
      break;
    case 'delete_label':
      lines.push(M.approval.labelDelete(labelName(labels, a.target.label ?? '')));
      break;
    case 'cancel_job':
      lines.push(...(jobApproval(a)?.lines ?? [L.jobApproval.missing]));
      break;
    case 'import_staged_labels':
    case 'import_labels_folder':
      lines.push(...(labelChanges(a) ?? [missingPreview(a)]));
      break;
    case 'inspect_uploaded':
    case 'inspect_folder':
      lines.push(...(inspectionChanges(a) ?? [missingInspection]));
      break;
    case 'cancel_inspection':
      lines.push(M.approval.inspectionCancel);
      break;
    case 'copy_inspection':
      lines.push(M.approval.inspectionCopy);
      break;
    case 'set_gpu_settings':
      lines.push(...(gpuChange(a.target) ?? [incompleteSettings]));
      break;
    case 'field_settings':
    case 'review_settings':
    case 'drift_thresholds':
    case 'set_retention':
      lines.push(...(settingsChange(a) ?? [L.settingsChange.missing]));
      break;
    case 'assign_role':
    case 'set_access':
    case 'configure':
      break;
    default: {
      const title = toolTitle(a.tool, a.operationTitle);
      // Older records may only carry an action title. New cards show the values of the call itself.
      if (a.writeValues === undefined && title !== M.unknownTool)
        lines.push(M.approval.generic(title));
    }
  }
  const target = a.target;
  switch (a.tool) {
    case 'patch_project':
      if (typeof target.normalLabel === 'string')
        lines.push(M.results.normalLabel(labelName(labels, target.normalLabel)));
      break;
    case 'set_access':
      lines.push(target.mode === 'assigned' ? '지정한 사용자만 접근' : '팀 전체에 접근 허용');
      if (target.losingUsers?.length)
        lines.push(`접근 권한을 잃는 사용자 · ${target.losingUsers.map(person).join(', ')}`);
      if (target.gainingUsers?.length)
        lines.push(`접근 권한을 얻는 사용자 · ${target.gainingUsers.map(person).join(', ')}`);
      break;
    case 'assign_role': {
      if (target.username)
        lines.push(
          `${person(target.username)} · ${roleName(target.previousRole)} → ${roleName(target.nextRole)}`,
        );
      break;
    }
    case 'configure':
      lines.push(...(webhookChange(target) ?? [L.webhook.missing]));
      break;
    case 'send_candidate':
      lines.push('사진을 학습 후보로 보냅니다. 이름표는 사진과 이름표에서 확인한 뒤 확정합니다.');
      if (target.decisionId) lines.push(`현장 사진 판정 ID · ${target.decisionId}`);
      break;
    case 'review_action': {
      if (target.item) lines.push(`검토 항목 · ${target.item}`);
      if (target.action) lines.push(REVIEW_ACTIONS[target.action] ?? M.unknownTool);
      if (target.action === 'decide' && target.verdict)
        lines.push(`판정 · ${M.results.verdict[target.verdict] ?? target.verdict}`);
      break;
    }
    case 'revoke_inference_key':
      return keyChange(a) ?? [L.lineKey.missing];
    case 'activate_model':
    case 'delete_model':
      if (target.model_id && !target.modelLines?.length)
        lines.push(`모델 번호 · ${modelNumber(target.model_id)}`);
      break;
    case 'delete_inspection':
      if (target.jid) lines.push(`검사 ID · ${target.jid}`);
      break;
    case 'delete_region_draft':
      if (target.revision !== undefined) lines.push(`초안 버전 · ${target.revision}`);
      break;
  }
  if (a.recoverable === false && !a.target.loss) lines.push(M.approval.irreversible);
  return lines;
}
