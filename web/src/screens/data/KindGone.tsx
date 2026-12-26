import { useState } from 'react';
import { Button } from '../../components/Button';
import { labelEdit as L } from '../../messages.labeledit';

/** 종류가 없어져 저장하지 못한 박스: 이유를 적고, 박스를 화면에 둔 채 바꿀 종류를 묻는다. */
export function KindGone({
  gone,
  classes,
  likely,
  onPick,
}: {
  gone: readonly { cls: string; count: number }[];
  classes: readonly string[];
  /** 이름이 바뀐 것으로 보이면 그 새 이름 */
  likely: (cls: string) => string | null;
  onPick: (from: string, to: string) => void;
}) {
  if (!gone.length) return null;
  return (
    <div className="kind-gone stack" role="alert">
      {gone.map(({ cls, count }) => (
        <KindRow
          key={cls}
          cls={cls}
          count={count}
          classes={classes}
          likely={likely(cls)}
          onPick={(to) => onPick(cls, to)}
        />
      ))}
    </div>
  );
}

function KindRow({
  cls,
  count,
  classes,
  likely,
  onPick,
}: {
  cls: string;
  count: number;
  classes: readonly string[];
  likely: string | null;
  onPick: (to: string) => void;
}) {
  const guess = likely && classes.includes(likely) ? likely : null;
  const [picked, setPicked] = useState<string | null>(null);
  const value = picked !== null && classes.includes(picked) ? picked : (guess ?? '');
  return (
    <div className="stack">
      <p className="small">
        {L.kindGone([{ cls, count }])} {guess && `${L.kindLikely(cls, guess)} `}
        {classes.length ? L.kindAsk : L.kindNone}
      </p>
      {classes.length > 0 && (
        <div className="row">
          <select
            className="input"
            aria-label={L.kindPick(cls)}
            value={value}
            onChange={(e) => setPicked(e.target.value)}
          >
            {!value && <option value="">{L.kindChoose}</option>}
            {classes.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <Button size="sm" variant="primary" disabled={!value} onClick={() => onPick(value)}>
            {L.kindApply}
          </Button>
        </div>
      )}
    </div>
  );
}
