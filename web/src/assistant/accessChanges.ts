import { assignable, permission, roles, settings } from '../messages.access';
import { assistantLocal as L } from '../messages.assistantLocal';
import { roleName } from './settingsSummary';
import type { ApprovalItem } from './timeline';

type Target = ApprovalItem['target'];
type Person = (username: string) => string;
type List = { title: string; users: string[] };
const copy = L.access;
const teamRoles = ['team', 'viewer', 'labeller', 'inspector'] as const;
const effective = [...teamRoles, 'manager', 'admin'] as const;
const validDefault = (role: unknown): role is (typeof teamRoles)[number] =>
  teamRoles.some((name) => name === role);
const validRole = (role: unknown): role is (typeof effective)[number] | null =>
  role === null || effective.some((name) => name === role);
const validMode = (mode: unknown) => mode === 'team' || mode === 'assigned';
const name = (v: unknown): v is string => typeof v === 'string' && !!v.trim();
const names = (values: unknown): values is string[] =>
  Array.isArray(values) && values.every(name) && new Set(values).size === values.length;

function assignment(t: Target, person: Person) {
  const { userId, username, ownerAssignment, role, previousRole, nextRole } = t;
  if (
    !name(userId) ||
    !name(username) ||
    typeof ownerAssignment !== 'boolean' ||
    !validRole(previousRole) ||
    !validRole(nextRole) ||
    (role !== null && !assignable.some((value) => value === role))
  )
    return null;
  const admin = previousRole === 'admin';
  if (admin !== (nextRole === 'admin')) return null;
  if (!admin) {
    if (role !== null && role !== nextRole) return null;
    if (role === null && (ownerAssignment ? nextRole !== 'manager' : nextRole === 'manager'))
      return null;
  }
  const lines = [L.project.change(person(username), roleName(previousRole), roleName(nextRole))];
  if (admin) {
    lines.push(role === null ? copy.unassign : copy.assign(roleName(role)), copy.admin);
  } else {
    if (role === null) lines.push(ownerAssignment ? copy.owner : copy.unassign);
    lines.push(roles[nextRole ?? 'none'].can);
  }
  return { lines, lists: [] as List[] };
}

function teamAccess(t: Target, person: Person) {
  const {
    mode,
    previousMode,
    previousDefaultRole: before,
    nextDefaultRole: after,
    defaultRole,
    losingUsers,
    losingAccess,
    gainingUsers,
    affectedDefaultUsers: changed,
  } = t;
  if (
    !validMode(mode) ||
    !validMode(previousMode) ||
    !validDefault(before) ||
    !validDefault(after) ||
    (defaultRole !== null && !validDefault(defaultRole)) ||
    (defaultRole ?? before) !== after ||
    !names(losingAccess) ||
    !names(losingUsers) ||
    losingUsers.length !== losingAccess.length ||
    !names(gainingUsers) ||
    !names(changed) ||
    !names([...losingUsers, ...gainingUsers, ...changed]) ||
    (losingUsers.length && (mode !== 'assigned' || previousMode !== 'team')) ||
    (gainingUsers.length && (mode !== 'team' || previousMode !== 'assigned')) ||
    (changed.length && (mode !== 'team' || previousMode !== 'team' || before === after))
  )
    return null;
  const lines = [
    previousMode === mode
      ? settings.access.title + ' · ' + settings.access[mode].label
      : L.project.change(
          settings.access.title,
          settings.access[previousMode].label,
          settings.access[mode].label,
        ),
    before === after
      ? permission.defaultRole + ' · ' + roleName(after)
      : L.project.change(permission.defaultRole, roleName(before), roleName(after)),
    mode === 'team' ? roles[after].can : copy.assignedOnly,
  ];
  const lists: List[] = [];
  for (const [label, users] of [
    [copy.lost, losingUsers],
    [copy.gained, gainingUsers],
    [copy.affected, changed],
  ] as const) {
    if (!users.length) continue;
    const title = copy.count(label, users.length);
    if (users.length <= 3) lines.push(title + ' · ' + users.map(person).join(', '));
    else lists.push({ title, users: users.map(person) });
  }
  if (!losingUsers.length && !gainingUsers.length && !changed.length) lines.push(copy.unchanged);
  return { lines, lists };
}

/** 이전 기록의 미확인 값으로 새로운 권한 변경을 승인하지 않는다. */
export function accessChanges(item: ApprovalItem, person: Person) {
  if (!name(item.target.project_id) || !name(item.target.projectName)) return null;
  if (item.tool === 'assign_role') return assignment(item.target, person);
  if (item.tool === 'set_access') return teamAccess(item.target, person);
  return null;
}
