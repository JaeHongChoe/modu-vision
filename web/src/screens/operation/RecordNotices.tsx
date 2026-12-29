import { Link } from 'react-router-dom';
import type { OperationsStatus } from '../../api/generated';
import { WarningBox } from '../../components/Warning';
import { formatDateTime } from '../../domain/format';
import { overview } from '../../messages.operation';
import { operatePath } from './paths';

const W = overview.waits;
const D = overview.displacedReject;

type Waits = Pick<
  NonNullable<OperationsStatus['waitingInspections']>[number],
  'since' | 'reason' | 'message'
>;
type Displaced = Omit<
  NonNullable<OperationsStatus['displacedRejects']>['items'][number],
  'run' | 'name'
> & { run?: string; name?: string | null };

/**
 * 결과를 지금 저장할 수 없어 기다리는 검사. 무엇을 해야 하는지는 서버 문장이 말한다.
 * 검사 화면에서는 `inspections` 없이, 운영 현황에서는 어느 검사인지와 함께 보인다.
 */
export function WaitingNotice({
  waits,
  hideTitle = false,
  inspections = [],
}: {
  hideTitle?: boolean;
  waits: Waits;
  inspections?: readonly string[];
}) {
  return (
    <WarningBox
      tone="warn"
      title={hideTitle ? '' : W.title[waits.reason]}
      body={overview.stopped.body(waits.message, formatDateTime(waits.since) || null)}
    >
      {inspections.length > 0 && (
        <span className="small">{overview.stopped.inspections(inspections)}</span>
      )}
    </WarningBox>
  );
}

type Listed = {
  run: string | null;
  photoId: number | null;
  name: string | null;
  decisionId?: string;
};

/** 사진마다 이름과 번호, 그 사진을 다시 판정하는 곳 */
function PhotoList({
  projectId,
  label,
  items,
}: {
  projectId: string;
  label: string;
  items: readonly Listed[];
}) {
  const L = overview.unlinkedReject;
  return (
    <ul aria-label={label}>
      {items.map((item) => (
        <li key={item.decisionId ?? `${item.run}-${item.photoId}`}>
          {L.item(item.name, item.run, item.photoId)}{' '}
          {item.run ? (
            <Link
              className="link"
              to={operatePath(projectId, `inspect/${encodeURIComponent(item.run)}`)}
            >
              {L.openRun}
            </Link>
          ) : (
            item.decisionId && (
              <Link
                className="link"
                to={operatePath(projectId, `inspect/line/${encodeURIComponent(item.decisionId)}`)}
              >
                {L.openLine}
              </Link>
            )
          )}
        </li>
      ))}
    </ul>
  );
}

/** 업데이트가 재검으로 되돌린 이어받은 판정: 어느 검사의 어느 사진인지 적는다. */
export function ReturnedNotice({
  projectId,
  hideTitle = false,
  returned,
}: {
  hideTitle?: boolean;
  projectId: string;
  returned: NonNullable<OperationsStatus['returnedInheritedDecisions']>;
}) {
  const M = overview.returnedInherited;
  const items = returned.items ?? [];
  return (
    <div className="warn" role="group" aria-label={M.title}>
      {!hideTitle && <b>{M.title}</b>}
      <p>{M.body(returned.count, formatDateTime(returned.at) || null)}</p>
      {items.length > 0 && <PhotoList projectId={projectId} label={M.listLabel} items={items} />}
      {returned.count > items.length && (
        <p className="small">
          {items.length > 0 && M.more(returned.count - items.length)}{' '}
          <Link className="link" to={operatePath(projectId, 'inspect')}>
            {M.link}
          </Link>
        </p>
      )}
    </div>
  );
}

/** 판정 기록을 대조할 수 없어 재검으로 두는 합격 판정. 각 사진을 다시 판정하는 곳으로 간다. */
export function UnmatchedNotice({
  projectId,
  hideTitle = false,
  count,
  items,
}: {
  hideTitle?: boolean;
  projectId: string;
  count: number;
  items: readonly Listed[];
}) {
  const M = overview.unmatchedPass;
  return (
    <div className="warn" role="group" aria-label={M.title}>
      {!hideTitle && <b>{M.title}</b>}
      <p>{M.body(count)}</p>
      <PhotoList projectId={projectId} label={M.listLabel} items={items} />
      {count > items.length && (
        <p className="small">{overview.unlinkedReject.more(count - items.length)}</p>
      )}
    </div>
  );
}

/** 사람이 불합격으로 판정한 사진의 번호에 이제 다른 사진이 있다. 불합격은 유지되며, 어느 검사의 어느 사진인지 적는다. */
export function DisplacedRejectNotice({
  projectId,
  hideTitle = false,
  count,
  items,
  closedAccount = false,
}: {
  hideTitle?: boolean;
  projectId: string;
  count: number;
  items: readonly Displaced[];
  /** 판정한 사람의 계정이 닫혔을 때 할 일도 적는다 (담당자가 보는 운영 현황) */
  closedAccount?: boolean;
}) {
  return (
    <div className="warn" role="group" aria-label={D.title}>
      {!hideTitle && <b>{D.title}</b>}
      <p>{closedAccount ? `${D.body(count)} ${D.closedAccount}` : D.body(count)}</p>
      <ul aria-label={D.listLabel}>
        {items.map((item) => (
          <li key={`${item.run ?? ''}-${item.photoId}-${item.name ?? ''}-${item.at}`}>
            {D.item(
              item.name ?? null,
              item.run ?? null,
              item.photoId,
              formatDateTime(item.at) || item.at,
            )}{' '}
            {item.run && (
              <Link
                className="link"
                to={operatePath(projectId, `inspect/${encodeURIComponent(item.run)}`)}
              >
                {overview.unlinkedReject.openRun}
              </Link>
            )}
          </li>
        ))}
      </ul>
      {count > items.length && (
        <p className="small">{overview.unlinkedReject.more(count - items.length)}</p>
      )}
    </div>
  );
}
