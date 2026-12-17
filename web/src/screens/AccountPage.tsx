import { Link } from 'react-router-dom';
import { accounts as M } from '../messages';
import { account as A, ssoAdmin as SA } from '../messages.team';
import { RetryNotice } from '../components/StateMessage';
import { PageHeading } from '../components/PageHeading';
import { usePageTitle } from '../usePageTitle';
import { PasswordChangeForm } from './AccountSecurity';
import { useSignInOptions } from './SignIn';
import { useAccount } from './TeamSession';

/**
 * 계정 메뉴의 비밀번호 변경 화면(내 계정). 사내 계정 로그인이 설정된 서버에서는 로그인 방법과
 * 연결된 사내 계정을 함께 보인다. 비밀번호가 없는 계정(사내 계정으로 처음 로그인해 만든 계정)은
 * 주소를 직접 열어도 현재 비밀번호를 묻지 않고 그렇게 말한다.
 */
export function AccountPasswordScreen() {
  usePageTitle(M.changePassword);
  const user = useAccount();
  const options = useSignInOptions();
  const ssoName = options.isSuccess ? options.data.sso?.name : undefined;
  const noPassword = user?.password_login === false;
  return (
    <section className="screen account-password">
      <div>
        <PageHeading>{M.changePassword}</PageHeading>
        {!noPassword && <p className="lead">{M.changePasswordLead}</p>}
      </div>
      {user && options.isError && (
        <RetryNotice message={SA.loadFailed} onRetry={() => void options.refetch()} />
      )}
      <div className="account-sections">
        {noPassword ? (
          <div className="card pad notice" role="status">
            <h2 className="h3">{A.noPasswordTitle}</h2>
            {user.sso_linked ? (
              <>
                {user.sso_pending ? (
                  <p>{A.pending}</p>
                ) : (
                  ssoName && <p>{A.noPasswordBody(ssoName)}</p>
                )}
                <p>{A.noPasswordAsk}</p>
              </>
            ) : (
              <p>{A.detached}</p>
            )}
            <div>
              <Link className="btn" to="/">
                {A.home}
              </Link>
            </div>
          </div>
        ) : (
          <div className="card pad">
            <PasswordChangeForm user={user} onDone={() => {}} />
          </div>
        )}
        {user && ssoName && (
          <div className="card pad account-methods">
            <h2 className="h3">{A.methodsTitle}</h2>
            <dl className="account-facts">
              <dt>{A.username}</dt>
              <dd>{user.username}</dd>
              <dt>{A.passwordRow}</dt>
              <dd>{noPassword ? A.passwordOff : A.passwordOn}</dd>
              <dt>{A.ssoRow(ssoName)}</dt>
              <dd>{user.sso_linked ? A.ssoLinked(user.sso_identity) : A.ssoNotLinked}</dd>
            </dl>
            {user.sso_pending && <p className="small warn">{A.pending}</p>}
            {!user.sso_linked && !noPassword && (
              <p className="small muted">{A.ssoLinkHint(ssoName)}</p>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
