import { knownReindex } from '../domain/reindex';
import { record } from '../messages.record';
import { assistantLocal as L } from '../messages.assistantLocal';
import { decisionChange, type Verification } from './decisionApproval';
import { jobApproval } from './jobApproval';
import { accessChanges } from './accessChanges';
import { inspectionChanges, missingInspection } from './inspectionApproval';
import { operationChanges } from './operationApproval';
import { labelChanges, missingPreview } from './labelPreview';
import { removalPreview } from './removal';
import { projectChanges } from './projectChanges';
import { keyChange, webhookChange } from './deliveryApproval';
import { settingsChange } from './settingsApproval';
import { gpuChange, incompleteSettings } from './settingsSummary';
import type { ApprovalItem } from './timeline';

type Preview = {
  warning?: string;
  verification?: Verification;
  lines?: string[];
  lists?: { title: string; users: string[] }[];
  photos?: { id: string; name: string }[];
};

/** 승인 카드와 음성 안내가 같은 프로젝트와 변경 내역을 확인한다. */
export function approvalPreview(
  item: ApprovalItem,
  project: string | null,
  person: (name: string) => string = (name) => name,
): Preview {
  const { tool, target } = item;
  if (tool === 'set_gpu_settings') {
    const lines = gpuChange(target);
    return lines ? { lines } : { warning: incompleteSettings };
  }
  if (!project || target.project_id !== project) {
    return { warning: tool === 'patch_project' ? L.project.missing : L.approvalProjectMissing };
  }
  switch (tool) {
    case 'cancel_job': {
      const preview = jobApproval(item);
      return preview ? { lines: preview.lines } : { warning: L.jobApproval.missing };
    }
    case 'revoke_inference_key': {
      const lines = keyChange(item);
      return lines ? { lines } : { warning: L.lineKey.missing };
    }
    case 'delete_project': {
      const lines = removalPreview(item, project);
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
          O.projectNumber(project),
          O.total(reindex),
          O.changes(reindex),
          O.effects(reindex),
          ...(reindex.added && reindex.missing ? [O.movement] : []),
          O.check(reindex),
        ],
      };
    }
    case 'delete_photo':
    case 'delete_photos': {
      const ids = tool === 'delete_photo' ? [target.photo_id] : target.ids;
      const names = target.photoNames;
      const missing = { warning: L.deletionMissing };
      if (
        item.recoverable !== false ||
        !Number.isSafeInteger(item.photoCount) ||
        !Array.isArray(ids) ||
        !ids.length ||
        ids.length > (item.photoCount ?? 0) ||
        new Set(ids).size !== ids.length ||
        (tool === 'delete_photo' ? target.ids !== undefined : target.photo_id !== undefined) ||
        !names ||
        typeof names !== 'object' ||
        Array.isArray(names) ||
        Object.keys(names).length !== ids.length
      )
        return missing;
      const photos = [];
      for (const id of ids) {
        if (
          typeof id !== 'string' ||
          !/^[\w-]+$/.test(id) ||
          !Object.hasOwn(names, id) ||
          typeof names[id] !== 'string' ||
          !names[id]!.trim()
        )
          return missing;
        photos.push({ id, name: names[id]! });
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
      return lines ? { lines } : { warning: L.settingsChange.missing };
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
      return lines ? { lines } : { warning: missingPreview };
    }
    default: {
      const ids = target.photo_id ? [target.photo_id] : target.ids;
      if (
        !Array.isArray(ids) ||
        !ids.length ||
        !ids.every((id) => typeof id === 'string' && /^[\w-]+$/.test(id))
      )
        return {};
      return { photos: [...new Set(ids)].map((id) => ({ id, name: '' })) };
    }
  }
}
