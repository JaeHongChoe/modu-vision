import type { ReactNode } from 'react';
import { PageHeading } from './PageHeading';

export interface HeroFact {
  text: string;
  tone?: 'ok' | 'bad';
}

/**
 * 결과 화면의 첫 블록: 결과를 말하는 첫 문장(제목), 사실 세 줄, 그다음 할 일.
 * 분류 결과 화면의 형식을 다른 유형의 결과에도 쓴다.
 */
export function ResultHero({
  eyebrow,
  headline,
  facts,
  advice,
  aside,
}: {
  eyebrow: string;
  headline: string;
  facts: readonly HeroFact[];
  advice?: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <div className="verdict-hero">
      <div>
        <p className="eyebrow">{eyebrow}</p>
        <PageHeading>{headline}</PageHeading>
        <ul className="facts">
          {facts.map((f) => (
            <li key={f.text} className={f.tone}>
              {f.text}
            </li>
          ))}
        </ul>
        {advice && <div className="advice">{advice}</div>}
      </div>
      {aside}
    </div>
  );
}
