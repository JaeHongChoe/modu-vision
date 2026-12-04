import type { ReactNode } from 'react';

/** 입력·요청 오류를 알리는 한 줄. 스크린 리더에 바로 읽히고 오류 색으로 보인다. */
export function FormError({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="form-error">
      {children}
    </p>
  );
}
