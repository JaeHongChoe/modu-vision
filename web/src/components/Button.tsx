import { forwardRef, type ButtonHTMLAttributes } from 'react';

type Variant = 'default' | 'primary' | 'danger' | 'ghost';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: 'sm' | 'big';
}

/**
 * 버튼 위계: primary(채운 파랑)는 화면마다 하나, 그 화면에서 다음으로 할 일에만 쓴다.
 * default(테두리)는 보조 동작, danger는 되돌릴 수 없는 동작, ghost는 도구 막대의 가벼운 동작이다.
 */
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'default', size, className, type = 'button', ...rest },
  ref,
) {
  const cls = [
    'btn',
    variant !== 'default' && variant,
    size === 'sm' && 'sm',
    size === 'big' && 'big',
    className,
  ]
    .filter(Boolean)
    .join(' ');
  return <button ref={ref} type={type} className={cls} {...rest} />;
});

/** 글자 버튼: 문장 안이나 보조 동작 옆의 가벼운 동작 */
export function LinkButton({
  className,
  type = 'button',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type={type} className={['link', className].filter(Boolean).join(' ')} {...rest} />;
}
