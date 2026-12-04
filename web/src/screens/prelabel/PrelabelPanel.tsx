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
import { calibrationStatement } from '../../domain/prelabel';
import { prelabelPanel as P } from '../../messages.editor';
import { prelabel as M } from '../../messages.site';

/** 검출 프로젝트의 사전 박스 시작·진행·중지. 학습을 마친 모델이 있을 때만 보인다. */
export function PrelabelPanel({ project }: { project: Project }) {
  const modelId = project.activeModelId ?? project.latestModelId ?? null;
  const calibration = usePrelabelCalibration(project.id, modelId);
  const job = usePrelabelJob(project.id, project.latestPrelabelJobId);
  const start = useStartPrelabel(project.id);
  const cancel = useCancelPrelabel(project.id);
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
        : M.progress(current.completedPhotos, current.totalPhotos);
    body = (
      <div className="stack" role="status">
        <p>{current.cancellation.requested ? M.cancelling : label}</p>
        <ProgressBar
          value={current.totalPhotos ? current.completedPhotos / current.totalPhotos : 0}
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
        <p role="status">{M.cancelled}</p>
      ) : current?.state === 'failed' ? (
        <p role="alert">{current.error ?? M.failed}</p>
      ) : null;
    const recommended = rows.find((r) => r.budget === 3 && r.threshold !== null)?.budget ?? budget;
    const chosen = rows.find((r) => r.budget === budget);
    const startButton = (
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
    );
    const choice = (
      <div className="stack">
        <BudgetChoice rows={c.budgets} value={budget} onChange={setBudget} />
        <p className="small muted">{M.startNote}</p>
      </div>
    );
    body = (
      <div className="stack">
        {outcome}
        {statement && (
          <p className={c.status === 'insufficient_validation' ? 'prelabel-note warn' : 'muted'}>
            {statement}
          </p>
        )}
        {c.status === 'not_calibrated' && (
          <div className="row">
            <Button
              variant="primary"
              disabled={start.isPending}
              onClick={() => start.mutate({ modelId })}
            >
              {start.isPending ? M.starting : M.calibrate}
            </Button>
          </div>
        )}
        {c.status === 'ready' && made && current && (
          // 만든 뒤에는 한 줄로 접는다. 다시 만들기는 접힘 안에.
          <div className="prelabel-bar">
            <p role="status">{P.bar(current.totalPhotos)}</p>
            <details className="adv">
              <summary>{P.barRemake}</summary>
              <div className="body stack">
                {choice}
                <div className="row">{startButton}</div>
              </div>
            </details>
          </div>
        )}
        {c.status === 'ready' && !made && (
          <>
            <div className="row">{startButton}</div>
            {chosen && <p className="small muted">{foundText(chosen)}</p>}
            <details className="adv">
              <summary>{P.other}</summary>
              <div className="body">{choice}</div>
            </details>
          </>
        )}
      </div>
    );
  } else body = null;

  return (
    <Card pad className="prelabel-panel" aria-labelledby="prelabel-title">
      <div className="head-row">
        <h2 id="prelabel-title" className="h3">
          {M.title}
        </h2>
      </div>
      {body}
      {error && (
        <div role="alert" className="stack">
          <p>{error.message}</p>
          {calibration.isError && (
            <Button size="sm" onClick={() => void calibration.refetch()}>
              {M.retry}
            </Button>
          )}
        </div>
      )}
    </Card>
  );
}

function BudgetChoice({
  rows,
  value,
  onChange,
}: {
  rows: PrelabelBudgetRow[];
  value: PrelabelBudget;
  onChange: (b: PrelabelBudget) => void;
}) {
  return (
    <fieldset className="budget-choice">
      <legend className="flabel">{M.budgetTitle}</legend>
      <p className="small muted">{M.budgetHelp}</p>
      <p className="small muted">{M.lead}</p>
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
                <span className="small muted">{foundText(row)}</span>
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

/** 검증 사진으로 잰 적중을 한 문장으로: "결함 10개 중 약 6개를 미리 찾았습니다" */
function foundText(row: PrelabelBudgetRow): string {
  if (row.threshold === null) return M.budgetNoProposals();
  const n = Math.round(row.pointingRecall * 10);
  return n > 0 ? P.found(n) : P.noneFound;
}
