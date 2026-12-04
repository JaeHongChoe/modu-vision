import type { Step } from '../api/types';
import { app } from '../messages';

export const STEP_LABELS: [Step, string][] = [
  ['start', app.steps.start],
  ['data', app.steps.data],
  ['train', app.steps.train],
  ['result', app.steps.result],
];

interface JourneyHeaderProps {
  current: Step;
  /** 지금까지 가 본 단계 */
  reached: ReadonlySet<Step>;
  /** 학습이 진행 중이면 '학습' 단계는 누를 수 없다 */
  trainingRunning: boolean;
  hasProject: boolean;
  onNavigate: (step: Step) => void;
}

/** 네 단계 여정 표시. 가 본 단계는 눌러서 돌아갈 수 있다. */
export function JourneyHeader({
  current,
  reached,
  trainingRunning,
  hasProject,
  onNavigate,
}: JourneyHeaderProps) {
  const idx = STEP_LABELS.findIndex(([k]) => k === current);
  return (
    <nav aria-label={app.journeyNav}>
      <ol className="journey">
        {STEP_LABELS.map(([key, label], i) => {
          const visited = reached.has(key);
          const state =
            i === idx ? 'cur' : (visited && i < idx) || (visited && key !== 'train') ? 'done' : '';
          const can = visited && i !== idx && !(key === 'train' && trainingRunning) && hasProject;
          return (
            <li key={key} className={state}>
              <button
                type="button"
                aria-label={label}
                disabled={!can}
                aria-current={i === idx ? 'step' : undefined}
                onClick={() => onNavigate(key)}
              >
                <span className="dot" aria-hidden="true" />
                <span className="lb">{label}</span>
                <span className="lb-short" aria-hidden="true">
                  {app.stepsShort[key]}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
