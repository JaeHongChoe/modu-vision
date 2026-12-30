import type { ReactNode } from 'react';
import { app } from '../messages';
import { CheckIcon } from './icons';
import { ProgressBar } from './ProgressBar';

export interface StepItem {
  title: string;
  state: 'todo' | 'now' | 'done';
  detail?: ReactNode;
  /** 0~1. 있으면 막대를 보여 준다. */
  progress?: number | null;
  progressLabel?: string;
}

/** 단계 목록: 끝난 단계는 체크 표시, 진행 중인 단계는 강조색 번호. */
export function StepList({ items }: { items: StepItem[] }) {
  return (
    <ol className="steps" aria-live="polite">
      {items.map((it, i) => (
        <li key={it.title} className={it.state === 'todo' ? '' : it.state}>
          <span className="n" aria-hidden="true">
            {it.state === 'done' ? <CheckIcon size={16} /> : i + 1}
          </span>
          <div className="tx">
            <b>
              {it.title}
              {it.state === 'now' && <span className="sr"> {app.stepRunning}</span>}
              {it.state === 'done' && <span className="sr"> {app.stepDone}</span>}
            </b>
            {it.detail ? <p>{it.detail}</p> : null}
            {it.progress !== undefined && (
              <ProgressBar value={it.progress} label={it.progressLabel ?? app.stepProgress} />
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}
