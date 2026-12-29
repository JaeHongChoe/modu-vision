import type { ReactNode } from 'react';
import { Link, NavLink, Navigate, Route, Routes } from 'react-router-dom';
import { useCanAdminister } from '../../api';
import { PageHeading } from '../../components/PageHeading';
import { admin as M } from '../../messages.admin';
import { usePageTitle } from '../../usePageTitle';
import { StorageReadNotice } from '../StorageReadNotice';
import { StoragePanel } from './StoragePanel';
import { LineKeysPanel } from './LineKeysPanel';
import { DecisionsPanel } from './DecisionsPanel';
import { GpuPanel } from './GpuPanel';
import { FoldersPanel } from './FoldersPanel';
import { AdminSummary } from './AdminSummary';
import { PretrainedPanel } from './PretrainedPanel';
import { UpgradePanel } from './UpgradePanel';
import { pretrained as P, summary as SM } from '../../messages.adminSetup';
import { gpu as G, line as L } from '../../messages.line';
import { upgrade as U } from '../../messages.serverCare';
import { UsersScreen, useAccount } from '../TeamSession';
import { useMaybeAssistant } from '../../assistant/context';
import { AssistantSettingsScreen } from '../../assistant/AssistantSettings';

interface Section {
  path: string;
  label: string;
}

/**
 * 관리 구역. 서버(GPU·저장 공간), 생산 라인(라인 연동·결정 기록), 사용자, 도우미 설정을 한 곳에 모은다.
 * 사용자는 계정 로그인이 있는 서버에서만, 도우미 설정은 도우미가 있는 배포에서만 보인다.
 */
export function useAdminSections(): { title: string; items: Section[] }[] {
  const account = useAccount();
  const assistant = useMaybeAssistant();
  // 관리자가 하는 순서대로: 계정 → 서버 폴더 → 라인 연동 → 결정 기록, 그다음 서버.
  // 항목이 하나뿐인 도우미 묶음은 두지 않고 도우미 설정을 서버 묶음 끝에 둔다.
  // 관리를 열면 요약(사용자·저장 공간·백업·GPU·알림·사전 학습 파일)이 먼저 보인다.
  const groups: { title: string; items: Section[] }[] = [
    { title: SM.group, items: [{ path: '', label: SM.nav }] },
  ];
  if (account) groups.push({ title: M.groups.people, items: [{ path: 'users', label: M.users }] });
  groups.push(
    {
      title: M.groups.line,
      items: [
        { path: 'folders', label: M.folders.nav },
        { path: 'line-keys', label: L.nav.keys },
        { path: 'decisions', label: L.nav.decisions },
      ],
    },
    {
      title: M.groups.server,
      items: [
        { path: 'gpus', label: G.nav },
        { path: 'pretrained', label: P.nav },
        { path: 'storage', label: M.storage },
        ...(account ? [{ path: 'upgrade', label: U.nav }] : []),
        ...(assistant ? [{ path: 'assistant', label: M.assistant }] : []),
      ],
    },
  );
  return groups;
}

/** 관리자가 아니면 처음 화면으로 돌아갈 길을 준다. 서버도 권한을 다시 확인한다. */
export function Forbidden() {
  usePageTitle(M.forbiddenTitle);
  return (
    <section className="screen notfound">
      <div>
        <p className="eyebrow">{M.eyebrow}</p>
        <PageHeading>{M.forbiddenTitle}</PageHeading>
        <p className="lead">{M.forbidden}</p>
      </div>
      <div>
        <Link className="btn primary" to="/">
          {M.home}
        </Link>
      </div>
    </section>
  );
}

function Page({ title, children }: { title: string; children: ReactNode }) {
  usePageTitle(title, M.title);
  return (
    <div className="stack admin-page">
      <div>
        <p className="eyebrow">{M.title}</p>
        <PageHeading>{title}</PageHeading>
      </div>
      {title !== L.nav.decisions && <StorageReadNotice />}
      {children}
    </div>
  );
}

export function AdminScreen() {
  const admin = useCanAdminister();
  const account = useAccount();
  const groups = useAdminSections();
  if (!admin) return <Forbidden />;
  const has = (path: string) => groups.some((g) => g.items.some((i) => i.path === path));
  return (
    <section className="admin-layout">
      <nav aria-label={M.nav} className="admin-nav">
        {groups.map((g) => (
          <div key={g.title} className="admin-group">
            <p className="admin-group-title">{g.title}</p>
            <ul>
              {g.items.map((s) => (
                <li key={s.path}>
                  <NavLink to={s.path ? `/admin/${s.path}` : '/admin'} end={!s.path}>
                    {s.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="admin-body">
        <Routes>
          <Route
            index
            element={
              <Page title={SM.title}>
                <AdminSummary team={Boolean(account)} />
              </Page>
            }
          />
          <Route
            path="gpus"
            element={
              <Page title={G.title}>
                <GpuPanel />
              </Page>
            }
          />
          <Route
            path="pretrained"
            element={
              <Page title={P.title}>
                <PretrainedPanel />
              </Page>
            }
          />
          <Route
            path="storage"
            element={
              <Page title={M.storage}>
                <StoragePanel />
              </Page>
            }
          />
          {has('upgrade') && (
            <Route
              path="upgrade"
              element={
                <Page title={U.title}>
                  <UpgradePanel />
                </Page>
              }
            />
          )}
          <Route
            path="line-keys"
            element={
              <Page title={L.nav.keys}>
                <LineKeysPanel />
              </Page>
            }
          />
          <Route
            path="folders"
            element={
              <Page title={M.folders.nav}>
                <FoldersPanel />
              </Page>
            }
          />
          <Route
            path="decisions"
            element={
              <Page title={L.nav.decisions}>
                <DecisionsPanel />
              </Page>
            }
          />
          {has('users') && <Route path="users" element={<UsersScreen />} />}
          {has('assistant') && <Route path="assistant" element={<AssistantSettingsScreen />} />}
          <Route path="*" element={<Navigate to="/admin" replace />} />
        </Routes>
      </div>
    </section>
  );
}
