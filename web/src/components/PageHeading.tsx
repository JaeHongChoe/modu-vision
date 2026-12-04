import { useEffect, useRef, type ReactNode } from 'react';

/** 화면이 바뀌면 제목으로 포커스를 옮기고 맨 위로 올린다 (키보드·읽기 프로그램 사용자를 위해). */
export function PageHeading({ id, children }: { id?: string; children: ReactNode }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  }, []);
  return (
    <h1 id={id} ref={ref} tabIndex={-1}>
      {children}
    </h1>
  );
}
