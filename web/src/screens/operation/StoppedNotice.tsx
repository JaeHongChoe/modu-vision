import type { OperationsStatus } from '../../api/generated';
import { WarningBox } from '../../components/Warning';
import { formatDateTime } from '../../domain/format';
import { overview } from '../../messages.operation';
import { unnamedStop } from '../../messages.smallrows';

const M = overview.stopped;

/**
 * 서버가 시작하지 못했거나 읽을 수 없는 프로젝트, 읽을 수 없는 검사. 누가 무엇을 해야 하는지는 서버 문장이 말한다.
 * `named`: 여러 프로젝트가 나오는 화면(오늘)에서는 어느 프로젝트인지도 적는다. 서버가 이름을 주지 않은 사람에게는
 * 이름을 물어볼 곳을 적는다.
 */
export function StoppedNotice({
  stopped,
  hideTitle = false,
  named = false,
}: {
  hideTitle?: boolean;
  stopped: NonNullable<OperationsStatus['stopped']>;
  named?: boolean;
}) {
  const title = M.title[stopped.reason];
  const body = M.body(stopped.message, formatDateTime(stopped.since) || null);
  return (
    <WarningBox
      tone="warn"
      title={hideTitle ? '' : named ? `${stopped.name ?? M.unnamed}: ${title}` : title}
      body={named && !stopped.name ? `${body} ${unnamedStop}` : body}
    >
      {stopped.inspections.length > 0 && (
        <span className="small">{M.inspections(stopped.inspections)}</span>
      )}
    </WarningBox>
  );
}
