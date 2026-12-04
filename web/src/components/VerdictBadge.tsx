import type { Verdict } from '../api/types';
import { VerdictShape } from './icons';

/** 합격/불합격/재검 표시. 색과 함께 모양(✓ ✕ !)으로도 구별된다. 이름표 이름(kind)은 색 없이 보여 준다. */
export function VerdictBadge({ tone, children }: { tone: Verdict; children: string }) {
  const cls = tone === 'recheck' ? 're' : tone;
  return (
    <span className={`vbadge ${cls}`}>
      {tone !== 'kind' && <VerdictShape tone={tone} />}
      {children}
    </span>
  );
}
