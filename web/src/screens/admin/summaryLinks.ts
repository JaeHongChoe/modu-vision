import type { AdminSummary } from '../../api/setup';
import { operatePath } from '../operation/paths';

/** 관리 요약의 한 줄. 할 일이면 그 일을 하는 화면의 칸으로 가고, 프로젝트를 골라야 하면 목록을 연다. */
export type SummaryLine =
  | string
  | { text: string; to: string }
  | { text: string; choose: true; targets?: { name: string; to: string }[] };

type Alerts = AdminSummary['alerts'];

/** 운영 현황에서 알림과 멈춘 입력이 모여 있는 곳 */
export const OPERATION_ANCHORS = { notices: 'op-notices', status: 'op-status' } as const;

/** 서버 저장 공간 화면의 백업 칸. 디스크 칸은 그 화면의 첫 칸이다. */
const BACKUP = '/admin/storage#backup-title';
const STORAGE: Record<string, string> = {
  backup_failed: BACKUP,
  backup_overdue: BACKUP,
  low_disk_space: '/admin/storage',
};

/** 종류별 목록이 없는 이전 서버에서는 전체 목록으로 안내한다. */
export function alertLinks(alerts: Alerts) {
  const listed = alerts.affectedProjects ?? [];
  const only =
    listed.length === 1 &&
    alerts.projectsWithIssues === 1 &&
    alerts.nextOffset == null &&
    !alerts.unreadableFolders &&
    !alerts.unavailableProjects?.length
      ? listed[0]!.id
      : null;
  const line = (text: string, path: (id: string) => string, kind?: keyof Alerts): SummaryLine => {
    if (kind && alerts.projectIdsByAlert) {
      const ids = new Set(alerts.projectIdsByAlert[kind]);
      const targets = listed
        .filter((p) => ids.has(p.id))
        .map((p) => ({ name: p.name, to: path(p.id) }));
      if (!targets.length) return text;
      if (targets.length === 1 && !alerts.incomplete && alerts.nextOffset == null)
        return { text, to: targets[0]!.to };
      return { text, choose: true, targets };
    }
    return only ? { text, to: path(only) } : listed.length ? { text, choose: true } : text;
  };
  const settings = (anchor: string) => (id: string) =>
    `/admin/line-keys?project=${encodeURIComponent(id)}#${anchor}`;
  return {
    storage: (issue: string, text: string): SummaryLine =>
      STORAGE[issue] ? { text, to: STORAGE[issue] } : text,
    notices: (text: string, kind?: keyof Alerts) =>
      line(text, (id) => `${operatePath(id)}#${OPERATION_ANCHORS.notices}`, kind),
    /** 복사 폴더의 확인은 프로젝트가 아니라 서버 폴더 화면에서 한다 */
    folders: (text: string): SummaryLine => ({ text, to: '/admin/folders' }),
    inputs: (text: string) =>
      line(text, (id) => `${operatePath(id)}#${OPERATION_ANCHORS.status}`, 'stoppedInputs'),
    mail: (text: string) => line(text, settings('alert-mail-title'), 'blockedMailProjects'),
    webhook: (text: string) => line(text, settings('webhook-title'), 'heldAlerts'),
  };
}
