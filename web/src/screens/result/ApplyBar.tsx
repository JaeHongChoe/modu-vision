import { useNamedModel } from './useResultModel';
import { operatingStep } from './ModelUse';
import { useNavigate } from 'react-router-dom';
import { useApi, useCapabilities, useProject, type Project } from '../../api';
import { enhancement as EM } from '../../messages.enhancement';
import { ModelNote } from './ModelNote';
import { Button } from '../../components/Button';
import { apply as M, common, missCounts as MC } from '../../messages';
import { record } from '../../messages.record';
import { applyBar as AB } from '../../messages.review';
import { inspectionNeedsPretrained, weak as W } from '../../messages.weak';
import { PretrainedAdminLink, usePretrainedNeedsText } from '../../components/PretrainedPath';
import type { ValidationFacts } from '../../api/generated';
import type { DenseReading } from '../../domain/denseReading';
import { improveFirst, inspectionBlock } from '../../domain/nextStep';
import { operation } from '../../messages.operation';
import { useRoutingForecast } from '../../api/routingForecast';
import { region } from '../../messages.region';
import { result2 as R2 } from '../../messages.result2';
import { labelChanged, labelRequired } from '../../messages.evalcharts';
import { classReview } from '../../messages.routing';

/** 결과 화면의 운영 준비와 다음 작업. */
export function ApplyBar({
  projectId,
  missed,
  evaluationFacts,
  sorting = false,
  held = false,
  unverified = false,
  quiet = held || unverified,
  reading = null,
  unit = '개',
}: {
  projectId: string;
  task?: Project['task'];
  missed?: number;
  evaluationFacts?: ValidationFacts | null;
  sorting?: boolean;
  /** 자동 합격 보류 중 */
  held?: boolean;
  /** 양품만으로 정해 불량을 얼마나 놓치는지 확인하지 않았다 (자동 합격 알약의 "불량 검증 없음") */
  unverified?: boolean;
  /** 권하는 일이 위 자동 합격 블록에 있다 (보류, 불량 검증 없음). 여기에는 주 단추를 두지 않는다. */
  quiet?: boolean;
  /** 검출·분할 결과의 판단. 검사 금지이면 폴더 검사를 두지 않고 다음 할 일 한 문장만 둔다 */
  reading?: DenseReading | null;
  /** 놓친 불량 수의 단위. 제목과 같다 */
  unit?: string;
}) {
  const pinned = useNamedModel();
  const hasSite = Boolean(useApi().site);
  const project = useProject(projectId).data;
  const navigate = useNavigate();
  const caps = useCapabilities();
  const forecast = useRoutingForecast(
    projectId,
    sorting || pinned ? null : (project?.activeModelId ?? project?.latestModelId),
  );
  const checking = forecast.isFetching || forecast.isError;
  const changed = !sorting && (forecast.data?.regionMismatch || forecast.data?.regionHold);
  const measured = forecast.data?.regionEvaluation;
  const hold = forecast.data?.regionHold;
  const orientation = !sorting && !measured ? forecast.data?.evaluationOrientation : null;
  const errors = evaluationFacts?.misclassifiedDefects;
  const missedSome = checking
    ? false
    : changed || orientation
      ? (measured?.missed ?? 0) > 0
      : missed !== undefined && missed > 0;
  const block = inspectionBlock(reading);
  const forbidden = block !== null;
  const use =
    !checking && !forbidden && !changed && !project?.modelFilesChangedAt
      ? forecast.data?.modelUse
      : null;
  const designated = Boolean(use && project?.activeModelId);
  const improving = improveFirst({
    designated: Boolean(project?.activeModelId),
    forbidden,
    quiet: use ? false : quiet,
    missed: use ? use.code === 'misses' : missedSome,
    recordedMissed: missed !== undefined && missed > 0,
    checking,
  });
  const needsPretrained = usePretrainedNeedsText(inspectionNeedsPretrained);
  if (pinned) return null;
  const lead = forbidden
    ? block === 'pretrainedFile'
      ? needsPretrained
      : W.next[reading?.next ?? 'recall']
    : sorting
      ? operation.sorting.use
      : checking
        ? region.status.checkArea
        : orientation
          ? record.reevaluateWhy(orientation)
          : changed
            ? hold
              ? region.status.hold[hold]
              : region.status.checkPass
            : errors && missed === 0
              ? classReview.reviewed
              : missedSome
                ? AB.missedShort(missed!, unit)
                : unverified
                  ? AB.unverifiedLead
                  : held
                    ? AB.heldLead
                    : missed === 0
                      ? AB.cleanLead
                      : M.readyLead;
  const inspect = (
    <Button
      variant={improving || (!designated && (quiet || missedSome)) ? 'default' : 'primary'}
      size="big"
      disabled={!caps.inspection}
      onClick={() => navigate(`/p/${projectId}/operate/inspect`)}
    >
      {caps.inspection ? M.startInspection : common.buttonSoon(M.startInspection)}
    </Button>
  );
  // 검사 금지 모델: 검사·지정이 아니라 모델 개선으로 이끈다 (맨 위 판단 요약의 모델 개선과 같은 첫 행동)
  const advanced =
    forecast.data?.modelUse?.code === 'not_usable' ||
    !!forecast.data?.modelUse?.wrongClasses.length ||
    (!!reading?.pretrained && reading.pretrained !== 'used');
  const improve = advanced ? (
    <Button variant="primary" size="big" onClick={() => navigate(`/p/${projectId}/train/advanced`)}>
      {R2.decision.improveAdvanced}
    </Button>
  ) : (
    <Button variant="primary" size="big" onClick={() => navigate(`/p/${projectId}/data`)}>
      {R2.decision.improveAdd}
    </Button>
  );
  const retrain = (
    <Button
      variant={quiet && !use ? 'default' : 'primary'}
      size="big"
      onClick={() => navigate(`/p/${projectId}/data`)}
    >
      {AB.addAndRetrain}
    </Button>
  );
  // 현장에서 배운 것과 모델 패키지는 운영 → 모델로 옮겼다. 결과 확인에는 모델을 판단하는 일만 남긴다.
  const others = (
    <>
      {hasSite && project && project.task !== 'anomaly' && project.task !== 'reading' && (
        <Button size="sm" onClick={() => navigate(`/p/${projectId}/result/enhancement`)}>
          {EM.impactOpen}
        </Button>
      )}
    </>
  );
  return (
    <div className="usebar">
      <div>
        <h2 id="operating-preparation" tabIndex={-1}>
          {M.title}
        </h2>
        {!sorting &&
        (project?.normalLabelRequired || forecast.data?.holdReason === 'normal_label_required') ? (
          <p className="small">{labelRequired}</p>
        ) : !sorting && forecast.data?.holdReason === 'normal_label_changed' ? (
          <p className="small">{labelChanged}</p>
        ) : null}
        {orientation && !checking ? (
          <p className="small" data-testid="readiness-orientation">
            <strong>{record.reevaluateFirst(orientation)}</strong>
            {missed !== undefined && (
              <>
                {' · '}
                {record.earlierRecord} · {AB.missedFigure(missed)}
              </>
            )}
          </p>
        ) : checking || changed ? (
          <p className="small" data-testid="readiness-region">
            {project?.activeModelId && <>{AB.current} · </>}
            {checking ? (
              forecast.isError ? (
                region.status.failed
              ) : (
                region.status.loading
              )
            ) : measured ? (
              region.status.evaluation(measured)
            ) : (
              <>
                {region.status.currentMiss} · {region.status.notMeasured}
              </>
            )}
          </p>
        ) : (
          !sorting &&
          evaluationFacts !== undefined && (
            <>
              {errors != null && (
                <strong className={errors ? 'warn-text' : undefined}>
                  {classReview.count(errors)}
                </strong>
              )}
              <p className="small">
                {evaluationFacts ? AB.missedFigure(evaluationFacts.missed) : AB.missedUnmeasured}
                {/* 검출·분할: 위치를 찾지 못한 불량 사진은 다른 이름의 둘째 수로 따로 보인다 */}
                {evaluationFacts?.missedLocations != null && (
                  <>
                    {' · '}
                    <span data-testid="missed-locations">
                      {MC.locationsPhotos(evaluationFacts.missedLocations)}
                    </span>
                  </>
                )}
              </p>
            </>
          )
        )}
        {!checking && !changed && !orientation && !!evaluationFacts?.missedLocations && (
          <p className="small muted">{MC.locationsNote}</p>
        )}
        {project && (
          <ModelNote
            project={project}
            foldedActions={others}
            record
            pretrainedBlocked={block === 'pretrainedFile'}
            readiness={{
              lead: use && use.code !== 'usable' ? use.sentence : lead,
              operatingStep: designated && use ? operatingStep(use) : undefined,
              caution:
                checking ||
                !!hold ||
                sorting ||
                missedSome ||
                held ||
                unverified ||
                forbidden ||
                advanced ||
                use?.code === 'too_few',
              forbidden,
              action:
                advanced && block !== 'pretrainedFile' ? (
                  improve
                ) : forbidden ? (
                  block === 'pretrainedFile' ? (
                    <PretrainedAdminLink button />
                  ) : (
                    improve
                  )
                ) : improving ? (
                  retrain
                ) : (
                  inspect
                ),
              secondary: improving ? inspect : null,
            }}
          />
        )}
        {unverified && use && use.code !== 'usable' && (
          <p className="small warn-text">{AB.unverifiedLead}</p>
        )}
      </div>
    </div>
  );
}
