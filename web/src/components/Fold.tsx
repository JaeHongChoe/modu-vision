import type { ReactNode } from 'react';

/**
 * 자세히 접힘. 한 문장으로 말할 수 있는 한계나 선택은 본문에 쓰고, 판단에 필요한 만큼의 부연만 여기 둔다.
 * 영문 코드와 지원 문의용 값도 여기나 title 속성에 둔다.
 */
export function Fold({
  summary,
  children,
  open,
  className,
  onToggle,
}: {
  summary: string;
  children: ReactNode;
  open?: boolean;
  className?: string;
  onToggle?: (open: boolean) => void;
}) {
  return (
    <details
      className={['adv', className].filter(Boolean).join(' ')}
      open={open}
      {...(onToggle && { onToggle: (e) => onToggle(e.currentTarget.open) })}
    >
      <summary>{summary}</summary>
      <div className="body">{children}</div>
    </details>
  );
}
