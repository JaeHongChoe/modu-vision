import { ownership, roles } from '../../messages.access';
import { roleChange as T } from '../../messages.sfAdmin';
import type { Assignment } from '../../api/generated';
import type { Member, Snapshot } from '../../api/projectAccess';

/** 저장하려는 역할 하나. 되돌리기도 앞의 역할을 같은 방법으로 저장한다. */
export type RoleChange = {
  user: Member;
  role: Assignment['role'];
  revision?: string;
  /** 바꾸기 전에 저장돼 있던 개별 역할 (기본 역할이면 null) */
  before?: Assignment['role'];
  undo?: boolean;
};

/** 저장한 뒤 그 사람의 줄에 보이는 결과. 개별 역할을 지웠으면 무엇이 적용되는지 말한다. */
export function changeResult(v: RoleChange, s: Snapshot, name: string, time: string): string {
  if (v.user.username === s.owner && !v.role) return ownership.restored(name);
  const byDefault = !v.role && s.mode === 'team';
  const role = roles[v.role ?? (byDefault ? (s.defaultRole ?? 'team') : 'none')].name;
  const text = v.undo
    ? byDefault
      ? T.undoneDefault
      : T.undone
    : byDefault
      ? T.savedDefault
      : T.saved;
  return text(name, role, time);
}

/** 앞의 역할을 아는 변경만 되돌린다. 소유자의 역할과 이미 되돌린 변경은 되돌리지 않는다. */
export function canUndo(v: RoleChange | undefined, s: Snapshot): v is RoleChange {
  return !!v && !v.undo && v.before !== undefined && v.user.username !== s.owner;
}
