import type { AccelerationView } from '../../api/acceleration';
import { Card } from '../../components/Card';
import { formatDateTime } from '../../domain/format';
import { acceleration as X } from '../../messages.acceleration';
import { operation } from '../../messages.operation';
import { install as I } from '../../messages.install';

const runtimeName = (id: string) => X.runtimes.name[id] ?? id;

/**
 * 검사 판정 장치(시작 시 확인 결과와 실행 중 전환)와, 빠진 가속 실행 프로그램을 서버 관리자가 설치하는 방법.
 * 명령은 서버가 자기 설치 폴더로 만들어 준다. 프로그램은 제품에 들어 있지 않고 설치 도구가 사용 조건을 먼저 보여 준다.
 */
export function AccelerationInstall({
  view,
  canManage,
}: {
  view: AccelerationView;
  canManage: boolean;
}) {
  const device = view.inspection;
  const guide = view.install ?? [];
  if (!device && guide.length === 0) return null;
  const onGpu = device ? device.device !== 'cpu' : false;
  return (
    <Card pad role="region" className="stack" aria-labelledby="accel-install">
      <h2 id="accel-install" className="h3">
        {I.runtimes.title}
      </h2>
      {device && (
        <div className="stack accel-device" data-testid="inspection-device">
          <p>
            <span className={`pill ${onGpu ? 'ok' : 'quiet'}`}>
              {I.device.title} · {onGpu ? I.device.gpu : I.device.cpu}
            </span>{' '}
            {device.since
              ? operation.inspectionFallback.body(
                  formatDateTime(device.since) ?? device.since,
                  device.message,
                )
              : device.message}
          </p>
          {device.fix && (
            <p className="small">
              <strong>{I.device.fixLabel}</strong> {device.fix}
            </p>
          )}
          {device.checkedAt && (
            <p className="small muted">
              {I.device.checked(formatDateTime(device.checkedAt) ?? '—')}
            </p>
          )}
        </div>
      )}
      <p className="small muted">{I.runtimes.lead}</p>
      <ul className="accel-install-list">
        {guide.map((g) => (
          <li key={g.id} className="stack" data-testid={`runtime-install-${g.id}`}>
            <p>
              <strong>{runtimeName(g.id)}</strong>{' '}
              <span className={`pill ${g.installed ? 'ok' : 'quiet'}`}>
                {g.installed ? I.runtimes.installed : I.runtimes.missing}
              </span>
            </p>
            <p className="small">
              {I.runtimes.licence}:{' '}
              <a className="link" href={g.licenceUrl} target="_blank" rel="noreferrer noopener">
                {g.licence}
              </a>
            </p>
            {g.blockedReason && (
              <p className="small">{I.runtimes.blocked[g.blockedReason] ?? g.blockedReason}</p>
            )}
            {!g.installed && !g.blockedReason && (!canManage || (g.commands ?? []).length > 0) && (
              <>
                {g.acceptanceRequired && <p className="small">{I.runtimes.acceptance}</p>}
                {canManage ? (
                  <>
                    <pre
                      className="code-block"
                      tabIndex={0}
                      aria-label={I.runtimes.commandsLabel(runtimeName(g.id))}
                    >
                      {(g.commands ?? []).join('\n')}
                    </pre>
                    <p className="small muted">{I.runtimes.commandsNote}</p>
                  </>
                ) : (
                  <p className="small muted">{I.runtimes.manageOnly}</p>
                )}
              </>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}
