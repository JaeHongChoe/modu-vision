import { useLayoutEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Button } from '../components/Button';
import { PageHeading } from '../components/PageHeading';
import { otherPerson as M } from '../messages.signin';
import { usePageTitle } from '../usePageTitle';
import { dropAnswers, openToday } from './signInKeeping';

/** 앞사람이 편집을 두고 떠나지 않기로 한 탭. 앞사람의 화면 대신 이 안내만 있다. */
export function OtherPerson() {
  const cache = useQueryClient();
  usePageTitle(M.title);
  // 앞 화면은 이미 문서에 없다. 가렸던 문서를 다시 보인다.
  useLayoutEffect(() => {
    dropAnswers(cache);
    document.documentElement.style.visibility = '';
  }, [cache]);
  return (
    <main id="main" className="login-page">
      <div className="card pad login-card">
        <PageHeading>{M.title}</PageHeading>
        <p>{M.body}</p>
        <Button variant="primary" onClick={openToday}>
          {M.open}
        </Button>
      </div>
    </main>
  );
}
