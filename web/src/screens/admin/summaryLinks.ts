import type { AdminSummary } from '../../api/setup';
import { operatePath } from '../operation/paths';

/** 관리 요약의 한 줄. 할 일이면 그 일을 하는 화면의 칸으로 가고, 프로젝트를 골라야 하면 목록을 연다. */
export type SummaryLine = string | { text: string; to: string } | { text: string; choose: true };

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

/**
 * 서버는 알림의 종류마다 수만 세고 어느 프로젝트인지는 묶어서 알려 준다. 확인할 프로젝트가 하나뿐이면 그 화면으로
 * 바로 가고, 여럿이거나 아직 다 읽지 않았으면 어느 프로젝트의 일인지 단정하지 않고 아래 목록을 연다.
 */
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
  const line = (text: string, path: (id: string) => string): SummaryLine =>
    only ? { text, to: path(only) } : listed.length ? { text, choose: true } : text;
  const settings = (anchor: string) => (id: string) =>
    `/admin/line-keys?project=${encodeURIComponent(id)}#${anchor}`;
  return {
    storage: (issue: string, text: string): SummaryLine =>
      STORAGE[issue] ? { text, to: STORAGE[issue] } : text,
    notices: (text: string) =>
      line(text, (id) => `${operatePath(id)}#${OPERATION_ANCHORS.notices}`),
    /** 복사 폴더의 확인은 프로젝트가 아니라 서버 폴더 화면에서 한다 */
    folders: (text: string): SummaryLine => ({ text, to: '/admin/folders' }),
    inputs: (text: string) => line(text, (id) => `${operatePath(id)}#${OPERATION_ANCHORS.status}`),
    mail: (text: string) => line(text, settings('alert-mail-title')),
    webhook: (text: string) => line(text, settings('webhook-title')),
  };
}
