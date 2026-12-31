import { cardPhotos, type CardPhoto } from './cardPhotos';
import { cardName, numberOf } from './cardNames';
import { knownReindex } from '../domain/reindex';
import { record } from '../messages.record';
import { assistantLocal as L } from '../messages.assistantLocal';
import { decisionChange, type Verification } from './decisionApproval';
import { jobApproval } from './jobApproval';
import { accessChanges } from './accessChanges';
import { inspectionChanges, missingInspection } from './inspectionApproval';
import { operationChanges } from './operationApproval';
import { labelChanges, missingPreview } from './labelPreview';
import { classChangeLines } from './classChange';
import { removalPreview } from './removal';
import { reviewItemChange } from './reviewItemApproval';
import { projectChanges } from './projectChanges';
import { keyChange, webhookChange } from './deliveryApproval';
import { settingsChange, waitingChecks } from './settingsApproval';
import { gpuChange, incompleteSettings } from './settingsSummary';
import type { ApprovalItem } from './timeline';

export type WriteValue = {
  path: string;
  label: string;
  /** 대상이면 이름, 설정이면 저장할 값 */
  value: string;
  defaultValue?: string;
  /** 지금 저장된 값 (설정을 바꾸는 작업) */
  storedValue?: string;
  /** 이름으로 말한 대상의 번호. 관리자의 기술 정보에만 보인다. */
  id?: string;
  /** 같은 기록을 다시 찾는 데만 쓰는 값. 사람이 정하는 것이 아니다. */
  technical?: true;
};

const readable = (value: unknown): value is string =>
  typeof value === 'string' &&
  !!value.trim() &&
  !/[\p{Cc}\u202a-\u202e\u2066-\u2069]/u.test(value.replace(/[\n\r\t]/g, ''));

/** 이전 기록에는 값 목록이 없다. 새 목록이 불완전하면 일부 값만 보고 승인할 수 없다. */
function checkedValues(tool: string, raw: unknown): WriteValue[] | null {
  if (raw === undefined) return [];
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const { tool: operation, count, rows } = raw as Record<string, unknown>;
  if (operation !== tool || !Array.isArray(rows) || !rows.length || count !== rows.length)
    return null;
  const paths = new Set<string>();
  for (const row of rows) {
    if (
      !row ||
      typeof row !== 'object' ||
      Array.isArray(row) ||
      !readable(row.path) ||
      paths.has(row.path) ||
      !readable(row.label) ||
      !readable(row.value) ||
      [row.defaultValue, row.storedValue, row.id].some((v) => v !== undefined && !readable(v)) ||
      (row.technical !== undefined && row.technical !== true)
    )
      return null;
    paths.add(row.path);
  }
  return rows;
}

export type ProposalOutline = { width: number; height: number; points: [number, number][] };

function validOutline(value: unknown): value is ProposalOutline {
  if (!value || typeof value !== 'object') return false;
  const { width, height, points } = value as ProposalOutline;
  return (
    Number.isSafeInteger(width) &&
    width > 0 &&
    Number.isSafeInteger(height) &&
    height > 0 &&
    Array.isArray(points) &&
    points.length === 4 &&
    points.every(
      (point) =>
        Array.isArray(point) &&
        point.length === 2 &&
        point.every((n, i) => Number.isFinite(n) && n >= 0 && n <= (i ? height : width)),
    )
  );
}

export type Drawing = {
  name?: string | null;
  width: number;
  height: number;
  count: number;
  removed: number;
  marks: { cls: string; points: ProposalOutline['points'] }[];
};

function validDrawing(raw: unknown): raw is Drawing {
  if (!raw || typeof raw !== 'object') return false;
  const { name, width, height, marks, removed, count } = raw as Drawing;
  return (
    (name == null || readable(name)) &&
    Number.isSafeInteger(width) &&
    width > 0 &&
    Number.isSafeInteger(height) &&
    height > 0 &&
    Number.isSafeInteger(removed) &&
    removed >= 0 &&
    Array.isArray(marks) &&
    marks.length === count &&
    count <= 100 &&
    marks.every((m) => m && readable(m.cls) && validOutline({ width, height, points: m.points }))
  );
}

type Preview = {
  drawing?: Drawing;
  selection?: CardPhoto[];
  warning?: string;
  values?: WriteValue[];
  attachments?: WriteValue[];
  transcript?: NonNullable<ApprovalItem['pendingTranscript']>;
  verification?: Verification;
  lines?: string[];
  lists?: { title: string; users: string[] }[];
  photos?: { id: string; name: string }[];
  outline?: ProposalOutline;
};

/**
 * 카드가 따로 없던 쓰기(사진 제외·되돌리기, 정보·태그, 맡기기, 이름표·프로젝트 만들기, 자료 시점 저장·지우기, 모델 설명, 전처리,
 * 보고서, 자동 제안, 합성 미리 보기, 문자 영역 초안, 가져오기). 서버가 무엇을 쓰는지 센 줄을 그대로 보인다 (보안 검토 RV-8).
 */
export const WRITE_TOOLS = [
  'exclude_photos',
  'restore_photos',
  'purge_excluded',
  'apply_photo_info',
  'assign_photos',
  'create_label',
  'rename_label',
  'delete_label',
  'create_project',
  'create_snapshot',
  'delete_snapshot',
  'describe_model',
  'set_recipe',
  'create_inspection_report',
  'create_model_report',
  'create_smart_proposal',
  'propagate_smart_prompt',
  'generate_synthetic_preview',
  'reserve_import',
  'import_photos',
] as const;

function writeChange(target: ApprovalItem['target'], minimumLines = 1): Preview {
  const change = target.writeChange;
  const lines =
    change && typeof change === 'object' && !Array.isArray(change)
      ? (change as { lines?: unknown }).lines
      : undefined;
  if (
    !Array.isArray(lines) ||
    lines.length < minimumLines ||
    !lines.every((line) => typeof line === 'string' && line.trim() && !/[\p{Cc}]/u.test(line))
  )
    return { warning: L.writeChange.missing };
  return { lines: lines as string[] };
}

/** 승인할 사진의 번호와 파일 이름. 하나라도 빠지거나 겹치면 null */
function namedPhotos(ids: unknown, names: unknown): { id: string; name: string }[] | null {
  if (!Array.isArray(ids) || !ids.length || new Set(ids).size !== ids.length) return null;
  if (!names || typeof names !== 'object' || Array.isArray(names)) return null;
  const known = names as Record<string, unknown>;
  if (Object.keys(known).length !== ids.length) return null;
  const photos = [];
  for (const id of ids as unknown[]) {
    if (typeof id !== 'string' || !/^[\w-]+$/.test(id) || !Object.hasOwn(known, id)) return null;
    const name = known[id];
    if (typeof name !== 'string' || !name.trim()) return null;
    photos.push({ id, name });
  }
  return photos;
}

/** 승인 카드와 음성 안내가 같은 프로젝트와 변경 내역을 확인한다. */
export function approvalPreview(
  item: ApprovalItem,
  project: string | null,
  person: (name: string) => string = (name) => name,
): Preview {
  const values = checkedValues(item.tool, item.writeValues);
  if (!values) return { warning: L.writeChange.missing };
  const preview = specificPreview(item, project, person);
  if (!preview.warning && item.tool === 'accept' && item.decision === null) {
    const draft = item.pendingTranscript;
    const target = item.target;
    const textsMatch = (texts: unknown): texts is string[] =>
      Array.isArray(texts) &&
      texts.length >= 1 &&
      texts.length <= 64 &&
      texts.length === target.transcriptRegions &&
      texts.every(
        (text) =>
          typeof text === 'string' &&
          text.trim() &&
          [...text].length <= 256 &&
          !/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(text),
      );
    const field = (path: string) => numberOf(values.find((row) => row.path === path));
    if (
      !draft ||
      !item.requestId ||
      draft.requestId !== item.requestId ||
      draft.projectId !== project ||
      !target.model_id ||
      !/^[\w-]+$/.test(target.model_id) ||
      draft.modelId !== target.model_id ||
      !target.photo_id ||
      !/^[\w-]+$/.test(target.photo_id) ||
      draft.photoId !== target.photo_id ||
      !Number.isSafeInteger(draft.revision) ||
      draft.revision <= 0 ||
      draft.revision !== target.revision ||
      field('project_id') !== project ||
      field('model_id') !== draft.modelId ||
      field('photo_id') !== draft.photoId ||
      !textsMatch(draft.texts) ||
      (draft.accepted !== null && !textsMatch(draft.accepted)) ||
      (draft.accepted !== null) !== target.replacesTranscript
    )
      return { ...preview, warning: L.transcript.missing };
    return { ...preview, values, transcript: draft };
  }
  if (
    !preview.warning &&
    item.decision === null &&
    (item.tool === 'put_annotation' ||
      (item.tool === 'review_prelabel' && item.target.action === 'confirm'))
  ) {
    const { drawing, photo_id: id } = item.target;
    if (
      !id ||
      !/^[\w-]+$/.test(id) ||
      !validDrawing(drawing) ||
      !values.some((row) => row.path === 'photo_id' && numberOf(row) === id) ||
      (item.tool === 'put_annotation' &&
        drawing.count !== (item.target.classChange as { boxCount: number }).boxCount)
    )
      return {
        ...preview,
        warning: '저장할 박스를 모두 표시할 수 없습니다. 사진과 이름표에서 확인하십시오.',
      };
    return { lines: preview.lines, drawing, values };
  }
  if (preview.warning || !values.length) return preview;
  if (
    item.target.cardPhotos !== undefined ||
    (item.decision === null &&
      ['send_candidate', 'freeze_holdout', 'exclude_photos', 'restore_photos'].includes(item.tool))
  ) {
    const selection = cardPhotos(item, values);
    if (!selection) return { warning: L.writeChange.missing };
    return { ...preview, selection, values };
  }
  if (item.pendingFiles !== undefined) {
    const files = item.pendingFiles;
    if (!files) return { warning: L.writeChange.otherWindow };
    if (
      !item.requestId ||
      files.requestId !== item.requestId ||
      files.tool !== item.tool ||
      !Array.isArray(files.names) ||
      !files.names.length ||
      files.names.length !== files.count ||
      (item.tool === 'inspect_uploaded' && item.target.inspectionPhotoCount !== files.count) ||
      !files.names.every((name) => readable(name) && !/[\r\n\t]/.test(name))
    )
      return { warning: L.writeChange.filesMissing };
    const attachments = files.names.map((value, i) => ({
      path: String(i),
      label: L.writeChange.file(i + 1),
      value,
    }));
    const bundle = values.find((row) => row.path === 'bundleId')?.value;
    if (bundle) preview.lines = [...(preview.lines ?? []), L.writeChange.bundle(bundle)];
    return { ...preview, values, attachments };
  }
  const photoPath: Record<string, string> = {
    flag_expert: 'body.photoId',
    generate_synthetic_preview: 'body.photoId',
    create_smart_proposal: 'photo_id',
    propagate_smart_prompt: 'body.target',
    patch_photo: 'photo_id',
    put_annotation: 'photo_id',
  };
  if (!preview.photos && Object.hasOwn(photoPath, item.tool)) {
    const row = values.find((row) => row.path === photoPath[item.tool]);
    const photo = numberOf(row);
    if (!photo || !/^[\w-]+$/.test(photo)) return { warning: L.writeChange.missing };
    return { ...preview, values, photos: [{ id: photo, name: row?.id ? row.value : '' }] };
  }
  return { ...preview, values };
}

function specificPreview(
  item: ApprovalItem,
  project: string | null,
  person: (name: string) => string,
): Preview {
  const { tool, target } = item;
  if (tool === 'set_gpu_settings') {
    const lines = gpuChange(target);
    return lines ? { lines } : { warning: incompleteSettings };
  }
  if (tool === 'create_project') return writeChange(target);
  if (!project || target.project_id !== project) {
    return { warning: tool === 'patch_project' ? L.project.missing : L.approvalProjectMissing };
  }
  switch (tool) {
    case 'review_prelabel': {
      const action = target.action;
      const id = target.photo_id;
      if (!id || !/^[\w-]+$/.test(id)) return { warning: L.prelabelMissing };
      const photos = [{ id, name: cardName(item, id) ?? '' }];
      const { lines } = writeChange(target, 2);
      const outline = (target.writeChange as { outline?: unknown } | undefined)?.outline;
      if (target.job_id && lines && action) {
        if (['shown', 'confirm'].includes(action) && outline === undefined)
          return { photos, lines };
        if (
          ['accept', 'edit_accept', 'reject', 'add', 'certainty'].includes(action) &&
          validOutline(outline)
        )
          return { photos, lines, outline };
      }
      return { photos, warning: L.prelabelMissing };
    }
    case 'start_prelabel':
      return writeChange(target);
    case 'review_action':
      // 두 번째 사람의 의견은 사진을 보는 검토 화면에서만 받는다. 서버도 이 카드를 만들지 않는다.
      return ['agree', 'disagree', 'decide'].includes(String(target.action))
        ? { warning: L.decision.secondCheck }
        : (reviewItemChange(item, person) ?? { warning: L.reviewItem.missing });
    case 'compare_models':
      return target.comparisonSplit === 'test' || target.comparisonSplit === 'val'
        ? writeChange(target, 3)
        : { warning: L.writeChange.missing };
    case 'create_reader':
    case 'start_embeddings':
    case 'cancel_embeddings':
    case 'delete_region_draft':
      return writeChange(target, 2);
    // 지금 모델과 새 모델, 평가 결과가 모두 있어야 한다.
    case 'activate_model': {
      const preview = writeChange(target, 3);
      const [before, after] = (preview.lines ?? []).map((line) => line.split(' · ')[1]);
      // 두 모델을 같은 말로 부르면 어느 모델인지 알 수 없다.
      if (preview.lines && before === after) return { warning: L.writeChange.missing };
      return preview;
    }
    case 'put_region_draft':
      return writeChange(target, 3);
    case 'rename_label':
    case 'delete_label':
      return writeChange(target, 2);
    case 'cancel_job': {
      const preview = jobApproval(item);
      return preview ? { lines: preview.lines } : { warning: L.jobApproval.missing };
    }
    case 'revoke_inference_key': {
      const lines = keyChange(item);
      return lines ? { lines } : { warning: L.lineKey.missing };
    }
    case 'delete_project': {
      const lines = removalPreview(item);
      return lines ? { lines } : { warning: L.removal.missing };
    }
    case 'reindex_photos': {
      const { reindex, projectName } = target;
      const O = record.originals;
      if (
        !knownReindex(reindex) ||
        item.photoCount !== reindex.registered ||
        typeof projectName !== 'string' ||
        !projectName.trim()
      )
        return { warning: O.incompletePlan };
      return {
        lines: [
          O.total(reindex),
          O.changes(reindex),
          O.effects(reindex),
          ...(reindex.added && reindex.missing ? [O.movement] : []),
          O.check(reindex),
        ],
      };
    }
    case 'purge_excluded':
    case 'delete_photo':
    case 'delete_photos': {
      const excluded = tool === 'purge_excluded';
      const photos = namedPhotos(
        tool === 'delete_photo' ? [target.photo_id] : target.ids,
        target.photoNames,
      );
      const missing = { warning: L.deletionMissing };
      if (
        item.recoverable !== false ||
        (!excluded && !Number.isSafeInteger(item.photoCount)) ||
        !photos ||
        (!excluded && photos.length > (item.photoCount ?? 0)) ||
        (tool === 'delete_photo' ? target.ids !== undefined : target.photo_id !== undefined)
      )
        return missing;
      if (excluded) {
        const change = writeChange(target);
        return change.warning ? change : { photos, ...change };
      }
      return { photos };
    }
    case 'review_inspection':
    case 'undo_inspection':
    case 'review_region':
    case 'confirm_line':
      return decisionChange(item) ?? { warning: L.decision.missing };
    case 'set_access':
    case 'assign_role':
      return accessChanges(item, person) ?? { warning: L.access.missing };
    case 'field_settings':
    case 'review_settings':
    case 'drift_thresholds':
    case 'set_retention': {
      const lines = settingsChange(item);
      if (lines) return { lines };
      return {
        warning:
          tool === 'review_settings' && !waitingChecks(target.waitingChecks)
            ? L.settingsChange.waitingMissing
            : L.settingsChange.missing,
      };
    }
    case 'configure': {
      const lines = webhookChange(target);
      return lines ? { lines } : { warning: L.webhook.missing };
    }
    case 'patch_project': {
      const lines = projectChanges(target);
      return lines ? { lines } : { warning: L.project.missing };
    }
    case 'inspect_folder':
    case 'start_watch':
    case 'watch_control':
    case 'cancel_inspection':
    case 'copy_inspection':
    case 'archive_inspection':
    case 'delete_inspection': {
      const lines = operationChanges(item);
      return lines ? { lines } : { warning: L.operation.missing };
    }
    case 'inspect_uploaded': {
      const lines = inspectionChanges(item);
      return lines ? { lines } : { warning: missingInspection };
    }
    case 'import_staged_labels':
    case 'import_labels_folder': {
      const lines = labelChanges(item);
      return lines ? { lines } : { warning: missingPreview(item) };
    }
    case 'patch_photo':
    case 'bulk_move':
    case 'put_annotation': {
      const lines = classChangeLines(item);
      const missing = { warning: L.classChange.missing };
      if (!lines) return missing;
      if (tool !== 'bulk_move') return { lines };
      // 사진 이름을 함께 보내기 전에 결정한 기록은 장수만 남아 있다.
      if (target.photoNames === undefined && item.decision) return { lines };
      const photos = namedPhotos(target.ids, target.photoNames);
      const count = (target.classChange as { photoCount?: unknown }).photoCount;
      return photos && photos.length === count ? { photos, lines } : missing;
    }
    default: {
      if ((WRITE_TOOLS as readonly string[]).includes(tool)) return writeChange(target);
      const ids = target.photo_id ? [target.photo_id] : target.ids;
      if (
        !Array.isArray(ids) ||
        !ids.length ||
        !ids.every((id) => typeof id === 'string' && /^[\w-]+$/.test(id))
      )
        return {};
      return { photos: [...new Set(ids)].map((id) => ({ id, name: cardName(item, id) ?? '' })) };
    }
  }
}
