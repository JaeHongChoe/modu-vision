import { useId, useState } from 'react';
import { ApiError } from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { decisionWord } from '../../domain/inspection';
import { inspection as M } from '../../messages';

type Verdict = 'OK' | 'NG';

/**
 * 담당자의 이견 정리. 서로 다른 두 판정(효력이 남아 있는 판정과 다른 사람의 의견)을 보이고, 남길 판정과
 * 사유를 받아 기록한다. 기록한 판정과 사유는 판정 이력에 남는다. 검사 사진과 라인 기록이 함께 쓴다.
 */
export function SettlePanel({
  standing,
  opinion,
  busy,
  error,
  onSettle,
}: {
  /** 효력이 남아 있는 판정 (OK·NG) */
  standing: string;
  /** 다른 사람의 의견 (다른 사람의 확정을 되돌리려 해 기록된 이견이면 없다) */
  opinion?: string | null;
  busy: boolean;
  error?: unknown;
  onSettle: (decision: Verdict, reason: string) => void;
}) {
  const [choice, setChoice] = useState<Verdict | null>(null);
  const [reason, setReason] = useState('');
  const title = useId();
  const hint = useId();
  const ready = choice !== null && reason.trim().length > 0 && !busy;
  const failure =
    error instanceof ApiError && error.code === 'nothing_to_settle'
      ? M.settle.nothing
      : error instanceof Error
        ? error.message
        : null;
  return (
    <form
      className="stack"
      aria-labelledby={title}
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) onSettle(choice, reason.trim());
      }}
    >
      <h3 id={title}>{M.settle.title}</h3>
      <p className="small">
        {opinion
          ? M.settle.both(decisionWord(standing), decisionWord(opinion))
          : M.settle.one(decisionWord(standing))}
      </p>
      <p className="small muted">{M.settle.note}</p>
      <fieldset className="row">
        <legend className="small">{M.settle.choice}</legend>
        {(['OK', 'NG'] as const).map((value) => (
          <label key={value} className="row small">
            <input
              type="radio"
              name={title + '-choice'}
              value={value}
              checked={choice === value}
              onChange={() => setChoice(value)}
            />
            {decisionWord(value)}
          </label>
        ))}
      </fieldset>
      <label className="field">
        {M.settle.reason}
        <textarea
          className="input"
          maxLength={500}
          aria-describedby={hint}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <span id={hint} className="small muted">
          {M.settle.reasonHint}
        </span>
      </label>
      {failure && <FormError>{failure}</FormError>}
      <div>
        <Button type="submit" disabled={!ready}>
          {busy ? M.settle.saving : M.settle.submit}
        </Button>
      </div>
    </form>
  );
}
