import { useEffect, type ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { LoadingBlock } from '../components/StateMessage';
import { accounts as M } from '../messages';
import { arrived, enter, foreignEntry, markEntry } from './signInKeeping';

function GoToday() {
  const navigate = useNavigate();
  useEffect(() => {
    arrived();
    navigate('/', { replace: true });
  }, [navigate]);
  return (
    <main id="main">
      <LoadingBlock text={M.loading} />
    </main>
  );
}

/** 이 로그인에서 연 화면만 그린다. 앞사람이 연 주소면 화면을 만들지 않으므로 그 화면의 요청도 나가지 않는다. */
export function OwnPages({ person, children }: { person: string; children: ReactNode }) {
  const { key } = useLocation();
  const signedIn = enter(person);
  const foreign = signedIn.home || foreignEntry(key, signedIn.mark);
  useEffect(() => {
    if (!foreign) markEntry(key, signedIn.mark);
  }, [foreign, key, signedIn.mark]);
  return foreign ? <GoToday key={key} /> : <>{children}</>;
}
