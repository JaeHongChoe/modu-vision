import { modelStanding, TONE, type ModelFacts, type ShownStanding } from '../domain/modelStanding';
import { Pill } from './Tag';

/** 모델의 상태를 그리는 하나뿐인 표시. 첫 카드도 이것으로 그린다. */
export function StandingPill({ standing, word, title, plain }: ShownStanding) {
  if (plain) return <span className="small muted">{word}</span>;
  return (
    <Pill tone={TONE[standing]} {...(title ? { title } : {})}>
      {word}
    </Pill>
  );
}

export function ModelStanding(facts: ModelFacts) {
  return <StandingPill {...modelStanding(facts)} />;
}
