import { Link } from 'react-router-dom';
import { region } from '../../messages.region';
import { classReview, routing } from '../../messages.routing';
import { evidence as E } from '../../messages.evidence';
import { evidenceState, isModelStop } from '../../domain/passEvidence';
import { ReentryDetails } from '../result/PassEvidence';
import { useFieldLimit } from './useFieldLimit';
import { fieldSample } from './evidenceSample';
import { useApi, type Project } from '../../api';
import { useRelease } from '../../api/release';
import { PassNote } from '../../components/ReleaseNote';
import type { OperatingModel } from '../../messages.designated';
import type { OverviewPassCriterion as PassCriterion } from '../../api/generated';
import { Button } from '../../components/Button';
import { LeftOutPhotos } from '../../components/LeftOutPhotos';
import { Card } from '../../components/Card';
import { missCounts } from '../../messages';
import { overview as M } from '../../messages.operation';
import { useSettingsAnchor } from '../admin/useSettingsAnchor';
import { cardHelpProps, CardHelpLink } from '../help/CardHelp';
import { readableCriterion, shownMinimum } from './criterion';
import { CriterionEditor, OriginalMinimum } from './CriterionEditor';
import { useAccount } from '../TeamSession';

const copy = M.passCriterion;

function ComparedPhotos({ criterion, task }: { criterion: PassCriterion; task: Project['task'] }) {
  const { facts, regionHold, regionEvaluation, certification } = criterion;
  const different = regionHold === 'inspection_region_changed';
  const dense = task === 'location' || task === 'segmentation';
  if (!facts && (regionEvaluation || different))
    return (
      <p className="small">
        {different && copy.differentArea} {regionEvaluation && copy.reassessed}
      </p>
    );
  return !facts ? (
    <p className="small">
      {task === 'enhancement'
        ? copy.enhancement
        : task === 'reading'
          ? copy.reading
          : certification?.reason === 'reevaluated'
            ? certification.notice
            : copy.unmeasured}
    </p>
  ) : (
    <>
      <p className="small">
        {(different || regionHold === 'inspection_region_hidden') && (
          <>
            {different && copy.differentArea} {region.status.originalMiss} ·{' '}
          </>
        )}
        {facts.misclassifiedDefects != null && (
          <strong className={facts.misclassifiedDefects ? 'warn-text' : undefined}>
            {classReview.count(facts.misclassifiedDefects)} ·{' '}
          </strong>
        )}
        {copy.measured(facts.defects, facts.missed)} ·{' '}
        {facts.split === 'test'
          ? copy.test
          : facts.split === 'val'
            ? copy.validation
            : copy.unknownSplit}
        {!!facts.misclassifiedDefects && (
          <>
            {' · '}
            {facts.missed === 0 && <>{classReview.reviewed} </>}
            {routing.classBlocked}
          </>
        )}
        {facts.missedLocations != null && (
          <> · {missCounts.locationsPhotos(facts.missedLocations)}</>
        )}
      </p>
      {certification?.notice && <p className="small">{certification.notice}</p>}
      {certification?.basis && <p className="small">{certification.basis}</p>}
      {facts.missedLocations != null ? (
        <p className="small muted">{copy.overlap}</p>
      ) : dense ? (
        <p className="small muted">{copy.locationsUnknown}</p>
      ) : null}
    </>
  );
}

/** 모델 지정 전에 정한 최소 장수와 지정한 모델에서 확인한 장수를 구별한다. */
export function SavedCriterion({
  criterion,
  modelId,
  task,
  stopped = false,
}: {
  stopped?: boolean;
  criterion: PassCriterion;
  modelId: string | null;
  task: Project['task'];
}) {
  const { automaticPass } = useRelease();
  if (!readableCriterion(criterion, modelId))
    return (
      <p role="alert" className="warn">
        {copy.invalid}
      </p>
    );
  const { rule } = criterion;
  return (
    <>
      <p>
        {rule === 'stored_evaluation' && !stopped && !criterion.regionHold && (
          <>
            <strong>{copy.stored_evaluation}</strong> ·{' '}
          </>
        )}
        {task === 'enhancement' || !automaticPass
          ? copy.existing(shownMinimum(criterion))
          : copy.minimum(shownMinimum(criterion))}
      </p>
      <OriginalMinimum criterion={criterion} />
      {!modelId ? (
        <p className="small muted">
          {task === 'enhancement' ? (
            copy.enhancement
          ) : (
            <>
              {copy.beforeModel} {copy.beforeDesignation}
            </>
          )}
        </p>
      ) : (
        <ComparedPhotos criterion={criterion} task={task} />
      )}
    </>
  );
}

/**
 * 자동 합격 기준과 그 변경. 지금 보류인지 열렸는지는 바로 위 상태 카드가 한 번 말하므로, 여기서는 기준과 잰 값만 보인다
 * (보류 규칙의 이름 "기준 미충족 · 합격 후보 재검"을 되풀이하지 않는다).
 */
export function PassCriterionCard({
  project,
  modelId,
  criterion,
  revision,
  stale,
  conflict,
  modelPending,
  onCheck,
  operating,
}: {
  project: Project;
  modelId: string | null;
  /** 현장 확인 수가 어느 모델의 수인지 (지정 이력) */
  operating?: OperatingModel | null;
  criterion: PassCriterion;
  revision?: string | null;
  stale: boolean;
  conflict: boolean;
  modelPending: boolean;
  onCheck: () => Promise<unknown>;
}) {
  const { automaticPass } = useRelease();
  useSettingsAnchor('op-pass-criterion', true);
  const api = useApi();
  const invalid = !readableCriterion(criterion, modelId);
  const account = useAccount();
  // 일부 팀 서버는 관리자 여부를 1로 보낸다. 접근 정보가 빠진 팀 응답은 권한으로 간주하지 않는다.
  const authority: unknown = project.access?.canDesignate;
  const canChange = authority === true || authority === 1 || (!account && !project.access);
  const Heading = modelId ? 'h3' : 'h2';
  const limit = useFieldLimit(project, modelId);
  const evidence = project.passEvidence;
  const field = modelId && evidence?.modelId === modelId && evidence.field ? evidence : null;
  const sample = field ? fieldSample(field) : null;
  const roleChanged =
    project.classificationMode === 'sorting'
      ? Boolean(project.normalLabel)
      : evidence?.reason === 'normal_label_changed';
  const stopped =
    !!project.normalLabelRequired ||
    (!!modelId && (roleChanged || (evidence?.modelId === modelId && isModelStop(evidence.reason))));
  const syncing = stale || conflict || modelPending || invalid;
  return (
    <Card pad className="stack op-criterion" {...cardHelpProps('criterion')}>
      <div className="op-todo-row">
        <Heading id="op-pass-criterion" tabIndex={-1} className="h3">
          {copy.title}
        </Heading>
        <CardHelpLink card="criterion" />
      </div>
      {(stale || modelPending) && (
        <p className="warn small row" role="status">
          {modelPending ? copy.modelPending : copy.stale}
          {!modelPending && (
            <Button size="sm" onClick={onCheck}>
              {copy.check}
            </Button>
          )}
        </p>
      )}
      {!modelPending && (
        <SavedCriterion
          criterion={criterion}
          modelId={modelId}
          task={project.task}
          stopped={stopped}
        />
      )}
      {!modelPending && !!criterion.facts?.leftOut && (
        <p className="small">
          <LeftOutPhotos projectId={project.id} modelId={modelId} count={criterion.facts.leftOut} />
        </p>
      )}
      {!modelPending && (
        <>
          {(criterion.regionEvaluation || criterion.regionHold) && (
            <p className="small">
              {criterion.regionEvaluation && (
                <>{region.status.evaluation(criterion.regionEvaluation)}. </>
              )}
              {criterion.regionHold && <strong>{region.status.hold[criterion.regionHold]} </strong>}
              <Link className="region-check-link" to={`/p/${project.id}/settings/region`}>
                {routing.regionLink}
              </Link>
            </p>
          )}
          {limit && !syncing && <p className="small warn-text">{limit}</p>}
          {!limit && stopped && (roleChanged || evidence?.reason) && (
            <p className="small">
              {roleChanged
                ? E.reason.normal_label_changed
                : field?.field?.deletedReview && evidence?.reason === 'overdue_audit'
                  ? E.field.deletedOverdue
                  : E.reason[evidence!.reason!]}{' '}
            </p>
          )}
          {field && !syncing && (
            <p className="small">
              {stopped && <strong>{copy.currentEvidence} · </strong>}
              {automaticPass && !limit && !stopped && evidenceState(field) === 'held' && (
                <strong>{copy.fieldLabel} </strong>
              )}
              {sample
                ? (!field.field?.waitingForReview || sample.defects > 0) &&
                  copy.field(sample.defects, sample.missed, operating)
                : copy.unknownField}
              {field.field?.deletedReview && <> {E.field.deletedCount}</>}
              {!field.field?.deletedReview && field.field?.waitingForReview && (
                <>
                  {' '}
                  {field.field.waitingForReview.secondCheck
                    ? E.field.earlierSecond
                    : routing.fieldPending}
                </>
              )}
              {field.field?.secondChecksPending && (
                <> {E.field.secondPending(field.field.secondChecksPending)}</>
              )}
              {automaticPass &&
                !field.field?.deletedReview &&
                field.needed != null &&
                field.needed > 0 && <> {routing.fieldNeed(field.needed)}</>}
              {automaticPass && sample && field.verified && <> {routing.fieldMet}</>}
            </p>
          )}
          {!syncing && field?.reentry && <ReentryDetails evidence={field} />}
          {project.task !== 'enhancement' && <PassNote />}
        </>
      )}
      {invalid && !conflict && !modelPending && !stale && (
        <div>
          <Button size="sm" onClick={onCheck}>
            {copy.check}
          </Button>
        </div>
      )}
      {api.changePassCriterion && canChange && (
        <CriterionEditor
          project={project}
          modelId={modelId}
          criterion={criterion}
          revision={revision}
          stale={stale || invalid}
          conflict={conflict}
          modelPending={modelPending}
          onCheck={onCheck}
          stopped={stopped}
          change={api.changePassCriterion}
        >
          {modelId && !invalid && (
            <>
              <ComparedPhotos criterion={criterion} task={project.task} />
              {project.task !== 'enhancement' && (
                <p className="small">
                  {sample
                    ? copy.field(sample.defects, sample.missed, operating)
                    : (limit ?? copy.unknownField)}
                </p>
              )}
            </>
          )}
        </CriterionEditor>
      )}
    </Card>
  );
}
