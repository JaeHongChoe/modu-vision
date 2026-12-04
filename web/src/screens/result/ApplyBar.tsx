import { FieldEntry } from '../field/FieldScreen';
import { useNavigate } from 'react-router-dom';
import { useApi, useCapabilities, useProject, type Project } from '../../api';
import { enhancement as EM } from '../../messages.enhancement';
import { ModelNote } from './ModelNote';
import { Button } from '../../components/Button';
import { apply as M, common } from '../../messages';
import { applyBar as AB } from '../../messages.review';

/**
 * 결과 화면 아래의 "현장 적용". 화면마다 권하는 일은 하나다.
 * - 자동 합격이 보류 중이면 권하는 일은 위 자동 합격 블록의 "불량 사진 추가"다. 여기에는 주 단추를 두지 않고,
 *   폴더 검사는 보조 단추로 남기며 첫 문장에 보류 중이라 합격 후보도 사람이 확인한다고 말한다.
 * - 보류가 아니고 모델이 불량을 놓쳤으면 주 단추는 사진을 더 넣고 다시 학습하는 것이다.
 * - 그 밖에는 폴더 검사가 주 단추다.
 * 보고서·모델 패키지·화질 개선은 `다른 작업` 접힘 하나에 둔다.
 * `missed`는 검증 사진에서 놓친 불량 수이고, 모르면 생략한다.
 */
export function ApplyBar({
  projectId,
  missed,
  held = false,
  quiet = held,
}: {
  projectId: string;
  task?: Project['task'];
  missed?: number;
  /** 자동 합격 보류 중 */
  held?: boolean;
  /** 권하는 일이 위 자동 합격 블록에 있다 (보류, 불량 검증 없음). 여기에는 주 단추를 두지 않는다. */
  quiet?: boolean;
}) {
  const hasSite = Boolean(useApi().site);
  const project = useProject(projectId).data;
  const navigate = useNavigate();
  const caps = useCapabilities();
  const missedSome = missed !== undefined && missed > 0;
  const inspect = (
    <Button
      variant={missedSome || quiet ? 'default' : 'primary'}
      size="big"
      disabled={!caps.inspection}
      onClick={() => navigate(`/p/${projectId}/result/inspect`)}
    >
      {caps.inspection ? M.startInspection : common.buttonSoon(M.startInspection)}
    </Button>
  );
  const retrain = (
    <Button variant="primary" size="big" onClick={() => navigate(`/p/${projectId}/data`)}>
      {AB.addAndRetrain}
    </Button>
  );
  const others = (
    <>
      <FieldEntry id={projectId} />
      {hasSite && project && project.task !== 'anomaly' && project.task !== 'reading' && (
        <Button size="sm" onClick={() => navigate(`/p/${projectId}/result/enhancement`)}>
          {EM.impactOpen}
        </Button>
      )}
      {caps.modelPackage && (
        <Button size="sm" onClick={() => navigate(`/p/${projectId}/result/package`)}>
          {M.openPackage}
        </Button>
      )}
    </>
  );
  return (
    <div className="usebar">
      <div>
        <h2>{M.title}</h2>
        <p className={missedSome || held ? 'use-verdict bad' : undefined} role="status">
          {[
            held ? AB.heldLead : null,
            missedSome
              ? held
                ? AB.missedShort(missed)
                : AB.missedLead(missed)
              : missed === 0 && !held
                ? AB.cleanLead
                : null,
            !held && !missedSome && missed !== 0 ? M.readyLead : null,
          ]
            .filter(Boolean)
            .join(' ')}
        </p>
        {project && <ModelNote project={project} foldedActions={others} record />}
      </div>
      <div className="row">
        {missedSome && !quiet ? (
          <>
            {inspect}
            {retrain}
          </>
        ) : (
          inspect
        )}
      </div>
    </div>
  );
}
