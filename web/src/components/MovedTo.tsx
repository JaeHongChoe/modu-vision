import { Navigate, useLocation } from 'react-router-dom';

/**
 * 옮긴 화면의 이전 주소. 새 주소로 넘기되 주소의 질의(?…)·조각(#…)과 화면 상태(확인 시작 등)를 그대로 넘긴다.
 * 책갈피와 오늘 화면의 이전 링크가 계속 같은 화면을 연다.
 */
export function MovedTo({ to }: { to: string }) {
  const { search, hash, state } = useLocation();
  return <Navigate to={{ pathname: to, search, hash }} state={state as unknown} replace />;
}
