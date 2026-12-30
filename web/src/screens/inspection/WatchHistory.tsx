import { useQuery } from '@tanstack/react-query';
import { useApi, type InspectionRun } from '../../api';
import { formatStampSeconds } from '../../domain/format';
import { uncertainPeriodStart, watchChange, watchRange } from '../../domain/inspection';
import { modelNumber, numberedModelTitle } from '../../domain/modelNames';
import { watchHistory as M } from '../../messages.inspect';
import { RunWatchProgress } from '../operation/WatchDelay';

/** 마지막 구간에 접수한 사진이 있는지. 사진 번호가 건너뛴 검사에서만 그 구간의 첫 사진을 읽는다. */
function useLastPeriodPhotos(projectId: string, run: InspectionRun): boolean | undefined {
  const api = useApi();
  const after = uncertainPeriodStart(run);
  // 목록과 같은 키 아래에 두어 새로 처리한 사진이 있을 때 함께 다시 읽는다.
  const first = useQuery({
    queryKey: ['inspectionRows', projectId, run.id, 'lastPeriod', after],
    queryFn: () => api.listInspectionRows(projectId, run.id, { after: after ?? 0, limit: 1 }),
    enabled: after !== null,
  });
  if (first.data?.items.length) return true;
  // 목록에는 처리한 사진만 있다. 처리할 사진이 남아 있으면 사진이 없다고 말하지 않는다.
  return first.data && run.processed >= run.total ? false : undefined;
}

/** 접수 기록만으로 표시한다. 지금 프로젝트의 설정과 이 감시가 마지막으로 적용한 값은 다를 수 있다. */
export function WatchHistory({ projectId, run }: { projectId: string; run: InspectionRun }) {
  const photos = useLastPeriodPhotos(projectId, run);
  if (!run.watch) return null;
  const changes = run.modelSwitches ?? [];
  const first = changes[0];
  return (
    <>
      <p className="small field-hint" role="status">
        {M.admitted} · {first && <>{M.period(changes.length + 1)} · </>}
        <strong>
          {numberedModelTitle({ id: run.modelId, displayName: run.modelDisplayName })}
        </strong>
      </p>
      {first && (
        <details className="small">
          <summary>{M.title}</summary>
          <ul>
            <li>
              {[
                M.period(1),
                formatStampSeconds(run.createdAt),
                first.lastPhotoNumber === 0 && M.empty,
                M.model(modelNumber(first.previousModelId)),
              ]
                .filter(Boolean)
                .join(' · ')}
            </li>
            {changes.map((entry, index) => (
              <li key={index}>
                {[
                  M.period(index + 2),
                  formatStampSeconds(entry.at),
                  watchChange(entry, null, watchRange(run, index, photos)),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </li>
            ))}
          </ul>
        </details>
      )}
      <RunWatchProgress run={run} />
    </>
  );
}
