import { useEffect, useRef, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { mayTakeFocus } from '../assistant/keepFocus';

/** 화면이 바뀌면 제목으로 포커스를 옮기고 맨 위로 올린다 (키보드·읽기 프로그램 사용자를 위해). */
export function PageHeading({ id, children }: { id?: string; children: ReactNode }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (mayTakeFocus()) ref.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  }, []);
  return (
    <h1 id={id} ref={ref} tabIndex={-1}>
      {children}
    </h1>
  );
}

/** 돌아갈 곳. 주소를 아는 화면은 `to`, 화면 상태를 정리하고 돌아가는 화면은 `onClick`을 준다. */
export type Back = { label: string } & ({ to: string } | { onClick: () => void });

/**
 * 모든 화면의 머리: 돌아가는 연결과 제목 위의 줄(한 줄), 제목, 한 문장.
 * 꺾쇠는 여기서 그린다(문구에 화살표를 넣지 않는다). 제목 위의 줄은 `프로젝트 · 운영 · 모델`처럼 넓은 것부터 적는다.
 */
export function PageHead({
  back,
  above,
  title,
  id,
  lead,
  children,
}: {
  back?: Back;
  above?: ReactNode;
  title: ReactNode;
  id?: string;
  lead?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="page-head">
      {(back || above) && (
        <div className="page-over">
          {back &&
            ('to' in back ? (
              <Link className="crumb" to={back.to}>
                {back.label}
              </Link>
            ) : (
              <button type="button" className="crumb" onClick={back.onClick}>
                {back.label}
              </button>
            ))}
          {above && <p className="eyebrow">{above}</p>}
        </div>
      )}
      <PageHeading id={id}>{title}</PageHeading>
      {lead && <p className="lead">{lead}</p>}
      {children}
    </div>
  );
}
