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
