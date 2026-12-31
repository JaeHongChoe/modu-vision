import { useEffect, useSyncExternalStore } from 'react';
import { useApi } from '../../api';
import { ownSignIn, signInIsOwn } from '../../api/ownSignIn';
import { useAccount } from '../TeamSession';
import { wakeDrafts, windowDraft } from './windowDraft';

const isOwn = (owner?: string) => () => signInIsOwn(owner) || ownSignIn(owner);

/** 어느 화면에서든 이 문서가 만든 초안을 이어서 보내고, 창에 남아 있던 것은 떠나기 전에 묻게 한다 */
export function useUnsentDrafts() {
  const owner = useAccount()?.id;
  const { site } = useApi();
  useEffect(() => wakeDrafts(site, { owner, own: isOwn(owner) }), [site, owner]);
}

/**
 * 리더를 만들기 전의 영역·규칙·정답. 서버에 사람마다 프로젝트에 하나 두어 다른 PC에서 열어도 이어서 쓴다.
 * 이 창이 보내지 않은 내용은 화면이 아니라 문서가 가진다(windowDraft). ‘사진과 이름표’와 ‘학습’은 같은 초안을 본다.
 */
export function useDraft(projectId: string) {
  const owner = useAccount()?.id;
  const draft = windowDraft(useApi().site, { projectId, owner, own: isOwn(owner) });
  const { draft: content, sync } = useSyncExternalStore(draft.subscribe, draft.get, draft.get);
  useEffect(() => {
    draft.open();
    return () => draft.close();
  }, [draft]);
  const { update, retry, choose, show } = draft;
  return [content, update, { sync, retry, choose, show }] as const;
}
