import type { ReactNode } from 'react';
import { VerdictShape } from './icons';

/**
 * 이름표: 중립 칩. tone은 프로젝트에 양품 이름표가 지정되어 있을 때만 준다
 * (그 이름표는 ok, 나머지는 bad). 지정이 없으면 어느 이름표가 양품인지 알 수 없으므로 색이 없다.
 */
export function Tag({
  tone,
  small,
  children,
}: {
  tone?: 'ok' | 'bad' | undefined;
  small?: boolean;
  children: ReactNode;
}) {
  return (
    <span className={['tag', tone, small && 'small'].filter(Boolean).join(' ')}>
      {tone && <VerdictShape tone={tone} />}
      {children}
    </span>
  );
}

/** 상태 표시. 색은 합격/불합격/재검과 점검 결과에만 쓴다. */
export function Pill({
  tone,
  title,
  children,
}: {
  tone?: 'ok' | 'warn' | 'bad';
  title?: string;
  children: ReactNode;
}) {
  return (
    <span className={['pill', tone].filter(Boolean).join(' ')} title={title}>
      {tone && <VerdictShape tone={tone === 'warn' ? 'recheck' : tone} />}
      {children}
    </span>
  );
}
