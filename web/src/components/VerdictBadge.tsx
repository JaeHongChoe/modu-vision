import type { Verdict } from '../api/types';
import { operation } from '../messages.operation';
import { Pill } from './Tag';
import { VerdictShape } from './icons';

/** 합격/불합격/재검 표시. 색과 함께 모양(✓ ✕ !)으로도 구별된다. 이름표 이름(kind)은 색 없이 보여 준다. */
export function VerdictBadge({
  tone,
  children,
  trial = false,
}: {
  tone: Verdict;
  children: string;
  trial?: boolean;
}) {
  const cls = tone === 'recheck' ? 're' : tone;
  const badge = (
    <span className={`vbadge ${cls}`}>
      {tone !== 'kind' && <VerdictShape tone={tone} />}
      {children}
    </span>
  );
  return trial ? (
    <div className="row">
      <Pill tone="warn">{operation.trial.tag}</Pill>
      {badge}
    </div>
  ) : (
    badge
  );
}
