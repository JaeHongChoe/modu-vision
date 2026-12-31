import {
  Fragment,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { overview as M } from '../../messages.operation';

export type Notice = {
  key: string;
  title: string;
  count: number | null;
  render: (compact: boolean) => ReactNode;
  /** 접어도 보여야 하는 한 줄. 접는 줄이 없으면 render가 직접 그린다. */
  lead?: string | null;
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

/**
 * 사람이 방금 펼친 알림의 머리와 첫 줄이 알림 칸의 아래 끝과 거기 붙은 단추에 가리면 칸만 내린다. 앞 알림의 머리 한 줄은 자리가
 * 있는 한 남긴다. 화면 전체와 초점은 움직이지 않는다.
 */
function showFirstLine(head: HTMLElement) {
  const row = head.closest('.op-notice-row');
  const box = head.closest('.op-notices');
  const body = row?.lastElementChild;
  if (!row || !box || !body) return;
  const text = document.createRange();
  text.selectNodeContents(body.querySelector('p') ?? body);
  const line = text.getClientRects()[0];
  if (!line) return;
  const frame = box.getBoundingClientRect();
  const top = frame.top + box.clientTop;
  const band = row.querySelector<HTMLElement>('.op-notice-next')?.offsetHeight ?? 0;
  const hidden = line.bottom - (top + box.clientHeight - band);
  const most = head.getBoundingClientRect().top - top;
  if (hidden <= 0 && most >= 0) return;
  const before = row.previousElementSibling?.querySelector('.op-notice-toggle > :nth-child(2)');
  const kept = before ? before.getBoundingClientRect().top - top : most;
  box.scrollTop += Math.min(most, Math.max(kept, Math.ceil(hidden)));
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
  toggle: (head: HTMLElement) => void;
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
            aria-describedby={item.lead ? `${id}-lead` : undefined}
            onClick={(event) => toggle(event.currentTarget)}
          >
            <span aria-hidden="true">{expanded ? '▾' : '▸'}</span>
            <span>{item.title}</span>
            <span>{item.count === null ? M.passCopy.checking : M.noticeCount(item.count)}</span>
          </button>
          {item.action}
        </div>
      )}
      {compact && item.lead && (
        <p id={`${id}-lead`} className="op-notice-lead">
          {item.lead}
        </p>
      )}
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
  // 사람이 누른 때에만 한 번 맞춘다. 정기 조회로 다시 그릴 때는 비어 있다.
  const pressed = useRef<HTMLElement | null>(null);
  useLayoutEffect(() => {
    if (pressed.current) showFirstLine(pressed.current);
    pressed.current = null;
  });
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
          toggle={(head) => {
            pressed.current = expanded ? null : head;
            setView({
              order: rows.map((row) => row.key),
              open: expanded ? open.filter((key) => key !== item.key) : [...open, item.key],
            });
          }}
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
