import { anomaly as A, assistant as M } from '../messages';
import { labelName, toolTitle, type ApprovalItem, type StepItem, type Timeline } from './timeline';

/** 한 단계를 평이한 문장으로 옮긴다: 어떤 작업인지(title), 무엇에 대해서인지(on), 결과 숫자(lines). */
export interface StepText {
  title: string;
  lines: string[];
}

type Labels = Pick<Timeline, 'aliases' | 'aliasOrder'>;
const str = (v: unknown): string | null => (typeof v === 'string' ? v : null);
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const obj = (v: unknown): Record<string, unknown> | null =>
  v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;

function countLines(counts: Record<string, unknown>, labels: Labels): string[] {
  const lines: string[] = [];
  const total = num(counts.total) ?? 0;
  if ('ready' in counts && !('boxesPerClass' in counts)) {
    lines.push(
      A.assistantReadiness(
        total,
        num(counts.train),
        num(counts.calibrationGood),
        num(counts.defects),
      ),
    );
    return lines;
  }
  if ('boxesPerClass' in counts) {
    lines.push(M.results.boxes(num(counts.reviewed) ?? 0, total));
    const boxes = obj(counts.boxesPerClass) ?? {};
    for (const [label, n] of Object.entries(boxes))
      if (typeof n === 'number') lines.push(M.results.boxCount(labelName(labels, label), n));
    return lines;
  }
  lines.push(M.results.photos(total, num(counts.unlabeled) ?? 0));
  const train = num(counts.train);
  const val = num(counts.val);
  const test = num(counts.test);
  if (train !== null && val !== null && train + val + (test ?? 0) > 0)
    lines.push(M.results.split(train, val, test ?? 0));
  for (const [label, n] of Object.entries(obj(counts.labels) ?? {}))
    if (typeof n === 'number') lines.push(M.results.labelCount(labelName(labels, label), n));
  return lines;
}

export function jobTitle(step: StepItem): string {
  if (step.tool === 'get_job') {
    if (step.job === 'import') return M.jobImport;
    if (step.job === 'training') return M.jobTraining;
  }
  return toolTitle(step.tool);
}

export function describeStep(step: StepItem, labels: Labels): StepText {
  const title = jobTitle(step);
  if (step.status === 'failed') return { title, lines: [M.results.failed(step.httpStatus)] };
  if (step.status === 'running' || !step.result) return { title, lines: [] };
  const r = step.result;
  const lines: string[] = [];
  switch (step.tool) {
    case 'list_projects':
      lines.push(M.results.projects(Array.isArray(r.items) ? r.items.length : 0));
      break;
    case 'create_project':
      lines.push(M.results.created);
      break;
    case 'get_project': {
      const labelList = Array.isArray(r.labels) ? r.labels.length : 0;
      lines.push(M.results.project(num(r.photoCount) ?? 0, num(r.modelCount) ?? 0, labelList));
      if (typeof r.normalLabel === 'string')
        lines.push(M.results.normalLabel(labelName(labels, r.normalLabel)));
      break;
    }
    case 'patch_project':
      if (typeof r.normalLabel === 'string')
        lines.push(M.results.normalLabel(labelName(labels, r.normalLabel)));
      else lines.push(M.results.saved);
      break;
    case 'delete_project':
    case 'delete_photo':
    case 'delete_photos':
    case 'delete_label':
      lines.push(M.results.deleted);
      break;
    case 'import_photos':
    case 'start_training':
      lines.push(M.results.accepted);
      break;
    case 'list_photos': {
      const counts = obj(r.counts);
      if (counts) lines.push(...countLines(counts, labels));
      break;
    }
    case 'model_results': {
      const total = num(r.total) ?? num(r.totalPhotos);
      const correct = num(r.correct);
      if (total !== null && correct !== null && total > 0)
        lines.push(M.results.accuracy(correct, total, Math.round((correct / total) * 100)));
      else if (total !== null) lines.push(M.results.photos(total, 0));
      const per = obj(r.perClass);
      if (per)
        for (const [label, v] of Object.entries(per)) {
          const c = obj(v);
          if (c)
            lines.push(
              M.results.detectFound(
                labelName(labels, label),
                num(c.found) ?? 0,
                num(c.missed) ?? 0,
                num(c.false) ?? 0,
              ),
            );
        }
      if (Array.isArray(r.mistakes)) lines.push(M.results.mistakes(r.mistakes.length));
      if (r.usedForSelection === 1 || (r.usedForSelection as unknown) === true)
        lines.push(M.results.selectionUsed);
      break;
    }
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
    case 'get_job': {
      const p = step.progress;
      if (p) {
        const parts = [
          M.jobState[p.state ?? ''] ?? p.state ?? '',
          p.stage ? (M.stage[p.stage] ?? '') : '',
          p.epochs !== null && p.epoch !== null ? M.epochs(p.epoch, p.epochs) : '',
        ].filter(Boolean);
        if (parts.length) lines.push(parts.join(' · '));
      }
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
    case 'inspection_folders':
      lines.push(
        M.results.inspection.folders(
          Array.isArray(r.input) ? r.input.length : 0,
          Array.isArray(r.output) ? r.output.length : 0,
        ),
      );
      break;
    case 'list_inspections':
      lines.push(M.results.inspection.list(Array.isArray(r.items) ? r.items.length : 0));
      break;
    case 'inspect_folder':
    case 'inspect_uploaded':
      lines.push(M.results.inspection.started);
      break;
    case 'inspection_status':
    case 'cancel_inspection': {
      // 진행: 서버가 알려 준 상태와 처리한 장수, 판정별 수, 확정을 기다리는 재검 수
      const state = typeof r.state === 'string' ? r.state : null;
      const total = num(r.total);
      const processed = num(r.processed);
      if (state && total !== null && processed !== null)
        lines.push(
          M.results.inspection.progress(
            M.results.inspection.state[state] ?? state,
            processed,
            total,
          ),
        );
      const counts = obj(r.counts);
      if (counts)
        for (const [label, n] of Object.entries(counts))
          if (typeof n === 'number')
            lines.push(
              M.results.inspection.counts(M.results.verdict[label] ?? labelName(labels, label), n),
            );
      const review = num(r.reviewCount);
      if (review !== null && review > 0) lines.push(M.results.inspection.review(review));
      if (step.tool === 'cancel_inspection') lines.push(M.results.inspection.stopped);
      break;
    }
    case 'inspection_results':
      lines.push(M.results.inspection.rows(Array.isArray(r.items) ? r.items.length : 0));
      break;
    case 'review_inspection':
      lines.push(M.results.inspection.decided);
      break;
    case 'undo_inspection':
      lines.push(M.results.inspection.undone);
      break;
    case 'describe_model':
      lines.push(M.results.modelDescribed);
      break;
    case 'mask_labelme':
      lines.push(M.results.labelMe);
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
    case 'copy_inspection':
      lines.push(M.results.inspection.copied);
      break;
    case 'inspection_csv':
    case 'download_model_package':
      lines.push(M.results.inspection.download);
      break;
    case 'patch_photo':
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

/** 승인 카드가 말해야 할 것: 무엇이 영향을 받는가. 서버가 알려 준 값만 쓰고 모르는 값은 '?'로 둔다. */
export function describeApproval(
  a: ApprovalItem,
  labels: Labels,
  person: (username: string) => string = (username) => username,
): string[] {
  const lines: string[] = [];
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
      lines.push(M.approval.labelDelete(labelName(labels, a.target.label ?? ''), a.photoCount));
      break;
    case 'cancel_job':
      lines.push(M.approval.jobCancel);
      break;
    case 'cancel_inspection':
      lines.push(M.approval.inspectionCancel);
      break;
    case 'copy_inspection':
      lines.push(M.approval.inspectionCopy);
      break;
    default:
      lines.push(M.approval.generic(toolTitle(a.tool)));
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
      const roles: Record<string, string> = {
        admin: '서버 관리자',
        manager: '프로젝트 관리자',
        labeller: '라벨 담당자',
        inspector: '검사자',
        viewer: '보기 전용',
        team: '팀 구성원',
      };
      const role = (name?: string | null) => (name ? (roles[name] ?? name) : '접근 권한 없음');
      if (target.username)
        lines.push(
          `${person(target.username)} · ${role(target.previousRole)} → ${role(target.nextRole)}`,
        );
      break;
    }
    case 'configure':
      if (target.previousUrl) lines.push(`현재 통보 주소 · ${target.previousUrl}`);
      if (target.url) lines.push(`새 통보 주소 · ${target.url}`);
      else lines.push('결정 통보 중지');
      break;
    case 'send_candidate':
      if (target.decisionId) lines.push(`현장 사진 판정 ID · ${target.decisionId}`);
      break;
    case 'review_action': {
      const actions: Record<string, string> = {
        claim: '맡기',
        release: '맡은 항목 놓기',
        resolve: '전문가 검토 완료',
        agree: '첫 검토에 동의',
        disagree: '첫 검토에 이의 제기',
      };
      if (target.item) lines.push(`검토 항목 · ${target.item}`);
      if (target.action) lines.push(actions[target.action] ?? target.action);
      break;
    }
    case 'revoke_inference_key':
      if (target.kid) lines.push(`생산 라인 키 ID · ${target.kid}`);
      break;
    case 'activate_model':
    case 'delete_model':
      if (target.model_id) lines.push(`모델 ID · ${target.model_id}`);
      break;
    case 'delete_inspection':
      if (target.jid) lines.push(`검사 ID · ${target.jid}`);
      break;
    case 'delete_region_draft':
      if (target.revision !== undefined) lines.push(`초안 버전 · ${target.revision}`);
      break;
  }
  if (a.recoverable === false) lines.push(M.approval.irreversible);
  return lines;
}
