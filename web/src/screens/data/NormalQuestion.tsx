import { useState } from 'react';
import { Button } from '../../components/Button';
import { TrainingBlocked } from '../../components/NextTrainingButton';
import { labelSize, recognisedNormalLabel } from '../../domain/dataset';
import type { Label } from '../../api';
import { board as M } from '../../messages';

/** 단추로 늘어놓는 이름표 수. 더 많으면 목록에서 고른다. */
const BUTTONS = 4;

/**
 * 학습 전에 한 번 묻는다: 어느 이름표가 양품인가. `다음: 학습` 자리에 나오며 답하기 전에는 학습으로 넘어가지 않는다.
 * 양품으로 보이는 이름은 제안만 하고, 사람이 확인하기 전에는 저장하지 않는다. 불량 이름표를 양품으로 두면 불량이 합격 후보가 된다.
 */
export function NormalQuestion({
  labels,
  disabled,
  error,
  onAnswer,
}: {
  labels: readonly Label[];
  disabled: boolean;
  /** 앞선 답을 저장하지 못한 이유 */
  error?: string | null;
  /** 빈 값은 종류만 분류 */
  onAnswer: (label: string) => void;
}) {
  const suggested = recognisedNormalLabel(labels.map((l) => l.name));
  const [picked, setPicked] = useState(suggested ?? '');
  return (
    <>
      <TrainingBlocked />
      <span className="why">
        {error && <span role="alert">{error} </span>}
        <span id="normal-question">
          <b>{M.normalAsk}</b> {suggested && M.normalSuggest(suggested)} {M.normalAskRest}
        </span>
      </span>
      <div className="row" role="group" aria-labelledby="normal-question">
        {labels.length <= BUTTONS ? (
          labels.map((label) => (
            <Button
              key={label.id}
              variant={label.name === suggested ? 'primary' : 'default'}
              disabled={disabled}
              onClick={() => onAnswer(label.name)}
            >
              {M.normalChoice(label.name, labelSize(label))}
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
              {labels.map((label) => (
                <option key={label.id} value={label.name}>
                  {M.normalChoice(label.name, labelSize(label))}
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
