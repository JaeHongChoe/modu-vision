import { useEffect, useSyncExternalStore } from 'react';
import { useCapabilities, useCanAdminister, type Project } from '../../api';
import { useLocation } from 'react-router-dom';
import { help as M } from '../../messages.help';
import { cardHelpHref, helpFor, helpPath, titleOf } from './manual';
import './help.css';

// 화질 개선의 두 탭은 주소를 공유한다. 화면에 실제로 열린 탭이 바뀔 때만 도움말도 바꾼다.
function observeTab(update: () => void) {
  const root = document.getElementById('main');
  const observer = new MutationObserver(update);
  if (root)
    observer.observe(root, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ['aria-selected'],
    });
  return () => observer.disconnect();
}

const inactive = () => () => {};
function currentTab() {
  const id = document.querySelector('#main [role=tab][id^="enh-tab-"][aria-selected=true]')?.id;
  return id === 'enh-tab-pairs' ? 'pairs' : id === 'enh-tab-recipe' ? 'recipe' : undefined;
}
function useScreenHelp(project?: Project, projectUnavailable?: boolean) {
  const { pathname, state, search, hash } = useLocation();
  const actions = project?.access?.actions;
  const enhancement =
    /\/train\/enhancement\/?$/.test(pathname) ||
    (project?.task === 'enhancement' && /\/train\/?$/.test(pathname));
  const tab = useSyncExternalStore(enhancement ? observeTab : inactive, currentTab);
  return helpFor(pathname, state, {
    task: project?.task,
    search,
    hash,
    projectUnavailable,
    enhancementTab: enhancement ? tab : undefined,
    teamSettings: useCapabilities().teamSettings,
    administrator: useCanAdminister(),
    manage: actions?.includes('manage'),
    operate: actions?.includes('operate'),
    label: actions?.includes('label'),
    inspect: actions?.includes('inspect'),
    export: actions?.includes('export'),
  });
}

/** 머리글의 도움말: 지금 화면을 설명하는 설명서 쪽과 절을 새 탭으로 연다. F1로도 연다. */
export function HelpButton({
  project,
  projectUnavailable,
}: {
  project?: Project;
  projectUnavailable?: boolean;
}) {
  const { pathname } = useLocation();
  const { slug, anchor } = useScreenHelp(project, projectUnavailable);
  const href = helpPath(slug, anchor);
  const label = M.buttonLabel(slug ? titleOf(slug) : M.title);
  const onHelp = pathname === '/help' || pathname.startsWith('/help/');

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'F1' || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const contextual = cardHelpHref();
      if (onHelp && !contextual) return;
      e.preventDefault();
      // 카드마다 설명서의 절이 다른 화면은 초점(없으면 포인터)이 있는 카드의 절을 연다.
      window.open(contextual ?? href, '_blank', 'noopener');
    };
    // F1은 화면의 일이 아니라 도움말이다. 도우미 안에서도 받는다 (activity.ts).
    window.addEventListener('keydown', key, true);
    return () => window.removeEventListener('keydown', key, true);
  }, [href, onHelp]);

  if (onHelp) return null;
  return (
    <a
      className="btn help-btn"
      href={href}
      target="_blank"
      rel="noopener"
      aria-label={label}
      title={label}
      aria-keyshortcuts="F1"
    >
      <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="2" />
        <path
          d="M9.4 9.3a2.7 2.7 0 0 1 5.2 1c0 1.8-2.6 2.2-2.6 4"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
        />
        <circle cx="12" cy="17.3" r="1.2" fill="currentColor" />
      </svg>
      <span className="help-btn-text">{M.button}</span>
    </a>
  );
}
