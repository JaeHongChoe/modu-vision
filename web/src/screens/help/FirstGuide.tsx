import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useProjects } from '../../api';
import { roles } from '../../messages.access';
import { firstGuide as M } from '../../messages.help';
import type { User } from '../../api/session';
import { useAccount } from '../TeamSession';
import { Button } from '../../components/Button';
import {
  firstModelGuide,
  forgetGuideSeen,
  guideRole,
  guideScreen,
  guideSeen,
  markGuideSeen,
} from './guideState';
import { helpPath } from './manual';
import './help.css';

/**
 * 처음 로그인한 사용자에게 한 번 보이는 역할별 세 줄 안내. 팀 로그인이 있는 서버에서만 보인다.
 * `오늘` 화면에만 보이고(다른 작업 화면 위에는 얹지 않는다), 닫으면 이 브라우저에서 다시 보이지 않는다
 * (사용자별로 기억). 도움말 화면의 `처음 안내 다시 보기`로 다시 연다.
 */
export function FirstGuide() {
  const user = useAccount();
  const { pathname } = useLocation();
  if (!user || user.password_change_required) return null;
  if (!guideScreen(pathname)) return null;
  return <Guide user={user} />;
}

/** 도움말 화면의 다시 보기 단추. 팀 로그인이 있는 서버에서만 보인다. */
export function ReopenGuide() {
  const user = useAccount();
  const navigate = useNavigate();
  if (!user || user.password_change_required) return null;
  return (
    <Button
      size="sm"
      onClick={() => {
        forgetGuideSeen(user.id);
        navigate('/');
      }}
    >
      {M.reopen}
    </Button>
  );
}

function Guide({ user }: { user: User }) {
  const projects = useProjects();
  const [closed, setClosed] = useState(false);
  if (closed || guideSeen(user.id)) return null;
  if (projects.isPending) return null;
  if (!user.administrator && projects.isError)
    return (
      <section className="first-guide-error card pad notice row" role="alert">
        <span>{M.projectsFailed}</span>
        <Button size="sm" disabled={projects.isFetching} onClick={() => void projects.refetch()}>
          {M.projectsRetry}
        </Button>
      </section>
    );
  const role = guideRole(!!user.administrator, projects.data);
  const seenAs = role === 'adminFirst' ? firstModelGuide(user.id) : user.id;
  if (guideSeen(seenAs)) return null;
  const guide = M.roles[role];
  const name =
    role === 'sample'
      ? M.roles.sample.name
      : role === 'none'
        ? M.start
        : roles[role === 'adminFirst' ? 'admin' : role].name;
  /** 첫 모델이 없는 관리자: 첫 프로젝트 만들기가 주 단추이고 사용자 관리는 보조다 */
  const startsFirst = role === 'adminFirst';
  const close = () => {
    markGuideSeen(seenAs);
    setClosed(true);
  };
  return (
    <section className="first-guide card" aria-labelledby="first-guide-title">
      <div className="first-guide-body">
        <h2 id="first-guide-title">{M.title(name)}</h2>
        <ol>
          {guide.lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ol>
        <p className="first-guide-note">{M.note}</p>
      </div>
      <div className="first-guide-actions">
        {startsFirst && (
          <Button
            variant="primary"
            onClick={() => {
              const heading = document.getElementById('home-create');
              heading?.focus({ preventScroll: true });
              heading?.scrollIntoView({ block: 'start' });
            }}
          >
            {M.startFirst}
          </Button>
        )}
        {!!user.administrator && (
          <Link className={startsFirst ? 'btn' : 'btn primary'} to="/admin/users">
            {M.manageUsers}
          </Link>
        )}
        <a
          className="btn"
          href={helpPath(guide.page, 'anchor' in guide ? guide.anchor : undefined)}
          target="_blank"
          rel="noopener"
        >
          {M.open}
        </a>
        <button type="button" className="btn" onClick={close}>
          {M.dismiss}
        </button>
      </div>
    </section>
  );
}
