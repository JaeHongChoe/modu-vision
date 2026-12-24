import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { InspectionRow, Project } from '../../api';
import type { AppliedInspectionRegion } from '../../api/generated';
import { useInspectionRegion } from '../../api/regionHooks';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { inspectionTask } from '../../domain/tasks';
import { region } from '../../messages.region';

const M = region.inspection;

export function AppliedRegion({
  region: applied,
  task,
  watch,
  children,
}: {
  task: Project['task'];
  region?: AppliedInspectionRegion | null;
  watch?: boolean;
  children?: ReactNode;
}) {
  if (!applied || applied.whole) return null;
  return (
    <p className="small" role="note">
      <strong className={applied.masked ? 'warn-text' : undefined}>
        {M.applied(applied.revision, applied.masked, task === 'goodbad' || task === 'kinds')}
      </strong>{' '}
      {watch && M.watch}
      {children}
    </p>
  );
}

/** 새 검사만 현재 규칙을 읽습니다. 이미 접수한 사진은 접수 당시 기록을 보입니다. */
export function StartingRegion({ project }: { project: Project }) {
  const supported = project.task !== 'reading' && project.task !== 'enhancement';
  const state = useInspectionRegion(supported ? project.id : undefined);
  if (!supported) return null;
  const link = <Link to={`/p/${project.id}/settings/region`}>{M.see}</Link>;
  if (state.isError)
    return (
      <p className="small" role="alert">
        {M.notice} {link}
      </p>
    );
  return (
    <AppliedRegion task={project.task} region={state.data?.region}>
      {state.data?.region.masked && inspectionTask(project) !== 'kinds' && <>{M.noPass} </>}
      {link}
    </AppliedRegion>
  );
}

/** 비교 창에서는 판정하지 않습니다. 자동 합격 확인 표본에는 모델 입력을 노출하지 않습니다. */
export function ReviewedRegion({
  row,
  task,
  showInput,
}: {
  row: InspectionRow;
  task: Project['task'];
  showInput: boolean;
}) {
  const [at, setAt] = useState<number | null>(null);
  const { modelInputUrl, previewUrl } = row;
  return (
    <AppliedRegion task={task} region={row.appliedRegion}>
      {showInput && row.appliedRegion?.masked && modelInputUrl && previewUrl && (
        <>
          <button type="button" className="link" onClick={() => setAt(0)}>
            {M.compare}
          </button>
          {at !== null && (
            <PhotoLightbox
              photos={[
                { id: `masked-${row.id}`, file: row.name, url: modelInputUrl },
                { id: `original-${row.id}`, file: row.name, url: previewUrl },
              ]}
              index={at}
              onIndex={setAt}
              onClose={() => setAt(null)}
              caption={() => (at === 0 ? M.masked : M.original)}
            />
          )}
        </>
      )}
    </AppliedRegion>
  );
}
