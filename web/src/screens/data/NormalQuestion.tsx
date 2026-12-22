import { useState } from 'react';
import { Button } from '../../components/Button';
import { TrainingBlocked } from '../../components/NextTrainingButton';
import { board as M } from '../../messages';

/** 단추로 늘어놓는 이름표 수. 더 많으면 목록에서 고른다. */
const BUTTONS = 4;

/**
 * 학습 전에 한 번 묻는다: 어느 이름표가 양품인가. `다음: 학습` 자리에 나오며 답하기 전에는 학습으로 넘어가지 않는다.
 * 이름으로 짐작해 미리 고르지 않는다. 불량 이름표를 양품으로 두면 불량이 합격 후보가 된다.
 */
export function NormalQuestion({
  labels,
  disabled,
  onAnswer,
}: {
  labels: readonly string[];
  disabled: boolean;
  /** 빈 값은 종류만 분류 */
  onAnswer: (label: string) => void;
}) {
  const [picked, setPicked] = useState('');
  return (
    <>
      <TrainingBlocked />
      <span className="why" id="normal-question">
        <b>{M.normalAsk}</b> {M.normalAskRest}
      </span>
      <div className="row" role="group" aria-labelledby="normal-question">
        {labels.length <= BUTTONS ? (
          labels.map((name) => (
            <Button key={name} disabled={disabled} onClick={() => onAnswer(name)}>
              {name}
            </Button>
          ))
        ) : (
          <>
            <select
              className="select"
              aria-label={M.normalAsk}
              value={picked}
              disabled={disabled}
              onChange={(e) => setPicked(e.currentTarget.value)}
            >
              <option value="">{M.normalAskPick}</option>
              {labels.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
            <Button disabled={disabled || !picked} onClick={() => onAnswer(picked)}>
              {M.normalAskSave}
            </Button>
          </>
        )}
        <Button variant="ghost" disabled={disabled} onClick={() => onAnswer('')}>
          {M.normalAskKinds}
        </Button>
      </div>
    </>
  );
}
