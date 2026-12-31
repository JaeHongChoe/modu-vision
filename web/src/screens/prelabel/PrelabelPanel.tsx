import { useEffect, useMemo, useState } from 'react';
import {
  PRELABEL_BUDGETS,
  isActivePrelabel,
  useCancelPrelabel,
  usePrelabelCalibration,
  usePrelabelJob,
  useStartPrelabel,
  type PrelabelBudget,
  type PrelabelBudgetRow,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { ProgressBar } from '../../components/ProgressBar';
import { calibrationStatement, prelabelEvidence, prelabelWorkload } from '../../domain/prelabel';
import { mostlyWrong } from './proposalRules';
import { modelInputBlocked } from '../../domain/tasks';
import { prelabelPanel as P } from '../../messages.editor';
import { proposalMaking as N } from '../../messages.proposals';
import { prelabel as M } from '../../messages.site';
import { trainingState } from '../../messages.trainingState';

/** 검출 프로젝트의 사전 박스 시작·진행·중지. 학습을 마친 모델이 있을 때만 보인다. */
export function PrelabelPanel({ project, targets }: { project: Project; targets: number | null }) {
  const modelId = modelInputBlocked(project)
    ? null
    : (project.activeModelId ?? project.latestModelId ?? null);
  const calibration = usePrelabelCalibration(project.id, modelId);
  const job = usePrelabelJob(project.id, project.latestPrelabelJobId);
  const start = useStartPrelabel(project.id);
  const cancel = useCancelPrelabel(project.id);
  const [unfold, setUnfold] = useState(false);
  const [budget, setBudget] = useState<PrelabelBudget>(3);

  const rows = useMemo(
    () => (calibration.data?.status === 'ready' ? calibration.data.budgets : []),
    [calibration.data],
  );
  useEffect(() => {
    if (rows.length && !rows.some((r) => r.budget === budget && r.threshold !== null)) {
      const first = rows.find((r) => r.threshold !== null);
      if (first) setBudget(first.budget);
    }
  }, [rows, budget]);

  if (!modelId) return null;
  const current = job.data && job.data.modelId === modelId ? job.data : null;
  const active = current && isActivePrelabel(current.state);
  const error = start.error ?? cancel.error ?? calibration.error ?? job.error;

  let body;
  if (active && current) {
    const label =
      current.budget === null
        ? M.calibrating(current.completedPhotos, current.totalPhotos)
        : current.totalPhotos
          ? M.progress(current.completedPhotos, current.totalPhotos)
          : M.starting;
    body = (
      <div className="stack prelabel-row" role="status">
        <p>{current.cancellation.requested ? M.cancelling : label}</p>
        <ProgressBar
          value={current.totalPhotos ? current.completedPhotos / current.totalPhotos : null}
          label={label}
        />
        <div className="row">
          <Button
            size="sm"
            disabled={current.cancellation.requested || cancel.isPending}
            onClick={() => cancel.mutate(current.id)}
          >
            {M.cancel}
          </Button>
        </div>
      </div>
    );
  } else if (calibration.isPending) {
    body = (
      <p role="status" className="muted">
        {M.loading}
      </p>
    );
  } else if (calibration.data) {
    const c = calibration.data;
    const statement = calibrationStatement(c);
    const made = current?.state === 'done' && current.budget !== null;
    const outcome =
      current?.state === 'stopped' ? (
        <p role="status">
          {N.stopped(current.budget === null, current.completedPhotos, current.totalPhotos)}
        </p>
      ) : current?.state === 'failed' ? (
        <p role="alert">{current.error ?? M.failed}</p>
      ) : null;
    const recommended = rows.find((r) => r.budget === 3 && r.threshold !== null)?.budget;
    const chosen = rows.find((r) => r.budget === budget);
    // 만들기 전에는 단추 옆에, 만든 뒤에는 `다시 만들기` 접힘 안에 둔다(편집기의 높이를 줄이지 않게).
    const weak = chosen && mostlyWrong(chosen, c.validationPhotos, c.truthBoxes);
    const warning = weak ? (
      <p className="prelabel-note warn small">{N.mostlyWrong(weak.wrong, weak.found)}</p>
    ) : null;
    const startButton =
      targets && chosen?.threshold != null ? (
        <Button
          variant="primary"
          disabled={start.isPending}
          onClick={() => start.mutate({ modelId, budget })}
        >
          {start.isPending
            ? M.starting
            : budget === recommended
              ? P.startRecommended(budget)
              : P.start(budget)}
        </Button>
      ) : null;
    const choice = (
      <div className="stack">
        <BudgetChoice
          rows={c.budgets}
          truthBoxes={c.truthBoxes}
          value={budget}
          onChange={setBudget}
        />
        {c.excludedTrainDuplicates ? (
          <p className="small muted">{P.excluded(c.excludedTrainDuplicates)}</p>
        ) : null}
      </div>
    );
    body = (
      <div className="stack prelabel-row">
        {outcome}
        {targets === 0 ? (
          <p className="small muted">{P.noTargets}</p>
        ) : targets == null ? (
          <p className="small muted" role="status">
            {P.loading}
          </p>
        ) : (
          !made &&
          c.status !== 'insufficient_validation' && <p className="small">{P.targets(targets)}</p>
        )}
        {statement && (
          <p
            className={
              c.status === 'insufficient_validation' ? 'prelabel-note warn' : 'small muted'
            }
          >
            {statement}
          </p>
        )}
        {c.status === 'not_calibrated' && (
          <div className="row">
            <Button disabled={start.isPending} onClick={() => start.mutate({ modelId })}>
              {start.isPending ? M.starting : M.calibrate}
            </Button>
          </div>
        )}
        {c.status === 'ready' && made && current && (
          // 만든 뒤에는 한 줄로 접는다. 다시 만들기는 접힘 안에.
          <div className="prelabel-bar">
            <p role="status">{N.bar(current.totalPhotos)}</p>
            <details className="adv">
              <summary>{targets ? P.barRemake : P.criteria}</summary>
              <div className="body stack">
                {choice}
                {warning}
                {!!targets && <p className="small">{P.targets(targets)}</p>}
                {startButton && <div className="row">{startButton}</div>}
              </div>
            </details>
          </div>
        )}
        {c.status === 'ready' && !made && (
          <>
            {startButton && <div className="row">{startButton}</div>}
            {warning}
            {!rows.some((r) => r.threshold != null) ? (
              <div className="prelabel-note warn">
                <p>{P.noProposals}</p>
                <p>{trainingState.sameAgain}</p>
              </div>
            ) : (
              chosen && (
                <p className="small muted">
                  {c.validationPhotos ? P.validation(c.validationPhotos) + ' · ' : ''}
                  {prelabelEvidence(chosen, c.truthBoxes)} {P.varies}
                </p>
              )
            )}
            <details className="adv">
              <summary>{P.other}</summary>
              <div className="body">{choice}</div>
            </details>
          </>
        )}
      </div>
    );
  } else body = null;

  const contents = (
    <>
      {body}
      {error && (
        <div role="alert" className="stack">
          <p>{error.message}</p>
          {calibration.isError && (
            <div className="row">
              <Button size="sm" onClick={() => void calibration.refetch()}>
                {M.retry}
              </Button>
            </div>
          )}
        </div>
      )}
    </>
  );

  // 정확도를 맞추기 전에는 초안을 만들 수 없다. 사진마다 하는 일이 아니므로 접어 둔다.
  const waiting = calibration.data?.status === 'not_calibrated';
  // 새 제안을 만들 사진이 없어도 정확도와 이력은 열어 볼 수 있다.
  if (targets === 0 || waiting)
    return (
      <details
        className="prelabel-panel adv"
        open={unfold || Boolean(active || error)}
        onToggle={(e) => setUnfold(e.currentTarget.open)}
      >
        <summary>
          {M.title} · {targets === 0 ? P.none : M.calibrate}
        </summary>
        <div className="body stack">{contents}</div>
      </details>
    );

  return (
    <Card pad className="prelabel-panel" aria-labelledby="prelabel-title">
      <h2 id="prelabel-title" className="h3">
        {M.title}
      </h2>
      {contents}
    </Card>
  );
}

function BudgetChoice({
  rows,
  truthBoxes,
  value,
  onChange,
}: {
  rows: PrelabelBudgetRow[];
  truthBoxes: number | undefined;
  value: PrelabelBudget;
  onChange: (b: PrelabelBudget) => void;
}) {
  return (
    <fieldset className="budget-choice">
      <legend className="flabel">{M.budgetTitle}</legend>
      <p className="small muted">{N.budgetHelp}</p>
      {rows.length > 1 &&
        rows.every((row) => row.threshold != null && row.threshold === rows[0]?.threshold) && (
          <p className="small">{P.sameThreshold}</p>
        )}
      <div className="budget-rows">
        {PRELABEL_BUDGETS.map((b) => {
          const row = rows.find((r) => r.budget === b);
          if (!row) return null;
          const disabled = row.threshold === null;
          return (
            <label key={b} className={`budget-row${value === b ? ' on' : ''}`}>
              <input
                type="radio"
                name="prelabel-budget"
                checked={value === b}
                disabled={disabled}
                onChange={() => onChange(b)}
              />
              <span>
                <b>{M.budgetLabel(b)}</b>
                <span className="small muted">
                  {prelabelEvidence(row, truthBoxes)} {!disabled && prelabelWorkload(row)}
                </span>
                {row.truncatedPhotos > 0 && (
                  <span className="small warn-text">{N.truncated(row.truncatedPhotos)}</span>
                )}
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
