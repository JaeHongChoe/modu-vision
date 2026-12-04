import type { HTMLAttributes } from 'react';

export function Card({
  pad,
  className,
  ...rest
}: HTMLAttributes<HTMLDivElement> & { pad?: boolean }) {
  return <div className={['card', pad && 'pad', className].filter(Boolean).join(' ')} {...rest} />;
}
