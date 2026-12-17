import { cardHelp as M } from '../../messages.inspect';
import { CARDS, helpPath, type CardHelpKey } from './manual';

/** 카드에 붙이는 설명서 주소 (F1이 이 카드의 절을 연다) */
export function cardHelpProps(card: CardHelpKey): { 'data-help': string } {
  const [slug, anchor] = CARDS[card];
  return { 'data-help': helpPath(slug, anchor) };
}

/** 카드 제목 옆의 작은 설명서 링크: 이 카드를 설명하는 절을 새 탭에서 연다. */
export function CardHelpLink({ card }: { card: CardHelpKey }) {
  const [slug, anchor, section] = CARDS[card];
  return (
    <a
      className="link small"
      href={helpPath(slug, anchor)}
      target="_blank"
      rel="noopener"
      aria-label={M.label(section)}
      title={M.label(section)}
    >
      {M.text}
    </a>
  );
}
