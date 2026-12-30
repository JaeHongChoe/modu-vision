import { Link } from 'react-router-dom';
import type { Project, Results } from '../../api';
import { operation } from '../../messages.operation';
import { regionLostInTraining } from '../../messages.region';
import { FilesChangedNotice } from '../operation/FilesChangedNotice';
import { operatePath } from '../operation/paths';

/**
 * 결과를 보인 모델에 대해 모든 역할이 알아야 하는 것: 파일이 바뀌어 판정을 멈췄는지, 비교하지 않고 지정했는지,
 * 가리지 않은 사진으로 학습했는지. 할 수 없는 일의 단추와 링크는 보이지 않는다.
 */
export function ModelNotices({ project, results }: { project: Project; results: Results }) {
  const operate = project.access?.actions.includes('operate') ?? true;
  return (
    <>
      <FilesChangedNotice project={project} />
      {results.designatedUncompared && (
        <p className="warn" role="status" data-testid="designated-uncompared">
          {operation.designatedUncompared.text}
          {operate && (
            <>
              {' '}
              <Link to={operatePath(project.id, 'model/field')}>
                {operation.designatedUncompared.link}
              </Link>
            </>
          )}
        </p>
      )}
      {results.regionLostInTraining && (
        <p className="warn" role="status" data-testid="region-lost">
          {regionLostInTraining(operate)}
        </p>
      )}
    </>
  );
}
