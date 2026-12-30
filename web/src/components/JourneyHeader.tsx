import type { Step } from '../api/types';
import { app } from '../messages';

/** 여정 막대의 칸. `operate`(운영)는 서버의 단계 기록(reached)에 없는 화면 쪽 칸이다. */
export type JourneyStep = Step | 'operate';

export const STEP_LABELS: [JourneyStep, string][] = [
  ['start', app.steps.start],
  ['data', app.steps.data],
  ['train', app.steps.train],
  ['result', app.steps.result],
  ['operate', app.steps.operate],
];

interface JourneyHeaderProps {
  current: JourneyStep | null;
  /** 지금까지 가 본 단계 (운영은 결과 확인까지 왔으면 열린다) */
  reached: ReadonlySet<JourneyStep>;
  /** 학습이 진행 중이면 '학습' 단계는 누를 수 없다 */
  trainingRunning: boolean;
  /** 학습 화면에서 확인한 자료 준비 여부. 사진 화면으로 돌아가는 길은 열어 둔다. */
  dataReady?: boolean;
  photoCount?: number;
  /** 학습을 마친 모델이 있는가. 학습 칸은 가 보았는지가 아니라 이것으로 채운다. */
  trained?: boolean;
  /** 운영 안쪽에서 운영 현황으로 돌아갈 수 있다. */
  insideOperation?: boolean;
  hasProject: boolean;
  /** 프로젝트를 읽지 못해 어느 단계까지 마쳤는지 모른다. 빈 동그라미는 할 일로 읽히므로 그리지 않는다. */
  unread?: boolean;
  /** 운영 칸을 그리지 않는다 (사진 복원처럼 운영할 판정이 없는 작업) */
  noOperate?: boolean;
  /**
   * 학습 칸을 그리지 않는다 (검사자처럼 학습하지 않는 역할). 뒤의 결과 확인이 끝났는데 빈칸으로 남으면 할 일로 읽힌다.
   * 주소로 학습 화면을 직접 연 동안에는 지금 있는 곳이므로 그린다.
   */
  noTrain?: boolean;
  onNavigate: (step: JourneyStep) => void;
}

/**
 * 여정 표시: 만드는 네 단계와, 구분선 뒤의 `운영` 영역. 가 본 단계는 눌러서 돌아갈 수 있다.
 * 운영은 끝나는 단계가 아니라 머무는 곳이므로 완료 표시를 붙이지 않는다.
 */
export function JourneyHeader({
  current,
  reached,
  trainingRunning,
  dataReady = true,
  photoCount,
  trained = false,
  hasProject,
  unread = false,
  insideOperation = false,
  noOperate = false,
  noTrain = false,
  onNavigate,
}: JourneyHeaderProps) {
  const steps = STEP_LABELS.filter(
    ([k]) => !(k === 'operate' && noOperate) && !(k === 'train' && noTrain && current !== 'train'),
  );
  const idx = steps.findIndex(([k]) => k === current);
  const unknown = (key: JourneyStep) => unread && key !== 'start' && key !== current;
  return (
    <nav aria-label={app.journeyNav}>
      <ol className="journey">
        {steps.map(([key, label], i) => {
          const visited = reached.has(key);
          const area = key === 'operate';
          const state =
            i === idx
              ? 'cur'
              : key === 'train'
                ? trained
                  ? 'done'
                  : ''
                : !area && visited && (key !== 'data' || (dataReady && photoCount !== 0))
                  ? 'done'
                  : '';
          const can =
            visited &&
            (i !== idx || (area && insideOperation)) &&
            !(key === 'train' && trainingRunning) &&
            hasProject;
          return (
            <li
              key={key}
              className={[state, area ? 'area' : '', unknown(key) ? 'unread' : '']
                .filter(Boolean)
                .join(' ')}
            >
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
