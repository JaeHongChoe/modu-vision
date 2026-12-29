import type { ReactNode } from 'react';
import { RichText } from './RichText';

/** 자동 점검 상자 */
export function WarningBox({
  tone,
  title,
  body,
  children,
}: {
  tone: 'warn' | 'info' | 'ok';
  title: string;
  body: string;
  children?: ReactNode;
}) {
  const cls = tone === 'warn' ? 'warn' : tone === 'info' ? 'warn info' : 'warn okk';
  return (
    <div className={cls}>
      {title && <b>{title}</b>}
      <p>
        <RichText text={body} />
      </p>
      {children ? <div className="acts">{children}</div> : null}
    </div>
  );
}
