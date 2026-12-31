import { Fragment, useEffect, useId, useState, type ReactNode } from 'react';
import { overview as M } from '../../messages.operation';

export type Notice = {
  key: string;
  title: string;
  count: number;
  render: (compact: boolean) => ReactNode;
  /** 접어도 보여야 하는 한 줄. 접는 줄이 없으면 render가 직접 그린다. */
  lead?: ReactNode;
  action?: ReactNode;
  acknowledge?: boolean;
  /** 합격 중단이나 불합격 유출 위험. 다른 줄을 읽는 중에 들어와도 맨 위에 둔다. */
  urgent?: boolean;
};

/** 읽는 중에는 보던 순서를 지켜 새 알림을 뒤에 붙인다. 급한 알림만 들어온 즉시 맨 위에 둔다. */
export function readingOrder<T extends Pick<Notice, 'key' | 'urgent'>>(
  notices: readonly T[],
  seen: readonly string[],
): T[] {
  const rank = (item: T) => {
    const index = seen.indexOf(item.key);
    return index >= 0 ? index : item.urgent ? -1 : seen.length;
  };
  return [...notices].sort((a, b) => rank(a) - rank(b));
}

function NoticeRow({
  item,
  compact,
  expanded,
  toggle,
}: {
  item: Notice;
  compact: boolean;
  expanded: boolean;
  toggle: () => void;
}) {
  const id = useId();
  return (
    <div className={compact ? 'op-notice-row' : undefined}>
      {compact && (
        <div className="op-notice-head">
          <button
            className="op-notice-toggle"
            type="button"
            aria-expanded={expanded}
            aria-controls={id}
            onClick={toggle}
          >
            <span aria-hidden="true">{expanded ? '▾' : '▸'}</span>
            <span>{item.title}</span>
            <span>{M.noticeCount(item.count)}</span>
          </button>
          {item.action}
        </div>
      )}
      {compact && item.lead}
      <div id={id} hidden={compact && !expanded}>
        {item.render(compact)}
      </div>
    </div>
  );
}

export function NoticeGroup({
  notices,
  settled,
  acknowledgement,
}: {
  notices: Notice[];
  /** 처음 읽는 알림이 모두 도착했다 */
  settled: boolean;
  acknowledgement: ReactNode;
}) {
  const [view, setView] = useState<{ order: string[]; open: string[] }>({ order: [], open: [] });
  const compact = notices.length >= 3;
  // 본문까지 보이던 한두 알림은 세 번째 알림이 들어와도 읽던 그대로 펼쳐 둔다.
  const whole = !compact && settled ? notices.map((item) => item.key).join() : null;
  useEffect(() => {
    if (whole !== null) setView({ order: whole.split(','), open: whole.split(',') });
  }, [whole]);
  // 마지막 줄을 닫으면 우선순위대로 돌려놓는다.
  const open = view.open.filter((key) => notices.some((item) => item.key === key));
  const rows = compact && open.length ? readingOrder(notices, view.order) : notices;
  const shared = rows.filter((item) => item.acknowledge);
  const read = !compact || shared.every((item) => open.includes(item.key));
  const items = rows.map((item) => {
    const expanded = open.includes(item.key);
    return (
      <Fragment key={item.key}>
        <NoticeRow
          item={item}
          compact={compact}
          expanded={expanded}
          toggle={() =>
            setView({
              order: rows.map((row) => row.key),
              open: expanded ? open.filter((key) => key !== item.key) : [...open, item.key],
            })
          }
        />
        {item === shared.at(-1) && read && acknowledgement}
        {item === shared.find((row) => open.includes(row.key)) && !read && (
          <p className="small muted">{M.upgradeNotices.openAll}</p>
        )}
      </Fragment>
    );
  });
  return (
    <>
      {compact && <div className="op-notice-total small muted">{M.noticeKinds(rows.length)}</div>}
      {items}
    </>
  );
}
