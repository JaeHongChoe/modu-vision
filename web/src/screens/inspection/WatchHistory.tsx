import type { InspectionRun } from '../../api';
import { formatStampSeconds } from '../../domain/format';
import { watchChange } from '../../domain/inspection';
import { modelNumber, numberedModelTitle } from '../../domain/modelNames';
import { watchHistory as M } from '../../messages.inspect';

/** 접수 기록만으로 표시한다. 지금 프로젝트의 설정과 이 감시가 마지막으로 적용한 값은 다를 수 있다. */
export function WatchHistory({ run }: { run: InspectionRun }) {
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
                  watchChange(
                    entry,
                    index + 1 === changes.length ? run.total : changes[index + 1]?.lastPhotoNumber,
                  ),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
