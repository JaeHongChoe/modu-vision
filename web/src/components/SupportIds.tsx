import { Fold } from './Fold';
import { training as M } from '../messages';

/** 지원 문의에 쓰는 내부 식별자를 볼 수 있는 사람: 관리자, 또는 역할이 없는 단독 사용(그 사람이 관리자다) */
export function seesSupportIds(
  project: { access?: { role: string; actions: string[] } } | null | undefined,
) {
  const access = project?.access;
  return !access || access.role === 'admin' || access.actions.includes('admin');
}

/**
 * 관리자에게만 보이는 접힘: 모델·레시피의 내부 식별자. 화면 본문에는 모델 이름과 짧은 번호만 쓰고,
 * 지원 문의에 필요한 원래 값은 여기에만 둔다. 값이 없거나 관리자가 아니면 아무것도 그리지 않는다.
 */
export function SupportIds({
  show,
  items,
}: {
  show: boolean;
  items: [label: string, value: string | null | undefined][];
}) {
  const rows = items.filter((i): i is [string, string] => Boolean(i[1]));
  if (!show || rows.length === 0) return null;
  return (
    <Fold summary={M.supportIds} className="support-ids">
      <dl className="facts-list small">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt>{label}</dt>
            <dd className="mono">{value}</dd>
          </div>
        ))}
      </dl>
    </Fold>
  );
}
