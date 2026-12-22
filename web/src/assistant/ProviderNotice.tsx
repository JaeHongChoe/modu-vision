import type { UseQueryResult } from '@tanstack/react-query';
import { Button } from '../components/Button';
import { assistantLocal as L } from '../messages.assistantLocal';
import { ReadFailure } from '../screens/StorageReadNotice';
import type { AssistantStatus } from './types';

/** 이전 응답은 현재 전송처를 보증하지 않는다. */
export function providerKnown(state: AssistantStatus | undefined) {
  return (
    state?.configured === true &&
    (state.provider === 'subscription' ||
      ((state.provider === 'local' || state.provider === 'openai') &&
        typeof state.model === 'string' &&
        !!state.model.trim()))
  );
}

/**
 * 패널 머리 아래의 한 줄: 지금 어느 공급자에게 요청이 가는지, 자료가 어디까지 가는지.
 * 사내 설치 모델이면 지정한 모델 서버로만 보내며 어느 조건에서 사내망 안에 머무는지 말하고, 도구 호출이 없으면 설명만 한다고 알린다.
 */
export function ProviderNotice({
  project,
  changed,
  status,
}: {
  project?: string;
  changed: boolean;
  status: UseQueryResult<AssistantStatus>;
}) {
  if (status.isPending || status.isFetching)
    return (
      <p role="status" className="ap-provider">
        {L.providerLoading}
      </p>
    );
  if (status.isError || (status.data?.configured !== false && !providerKnown(status.data)))
    return (
      <div className="ap-provider">
        <ReadFailure
          standalone
          error={status.error}
          projectId={project}
          message={L.providerUnknown}
          onRetry={() => void status.refetch()}
        />
      </div>
    );
  const s = status.data;
  if (!s?.configured || !s.provider) return null;
  if (changed)
    return (
      <div className="ap-provider changed" role="alert">
        <span>{L.activeDestinationChanged}</span>
        <Button size="sm" onClick={() => void status.refetch()}>
          {L.checkProvider}
        </Button>
      </div>
    );
  const local = s.provider === 'local';
  const title =
    s.provider === 'local'
      ? L.panelLocal(s.model ?? '')
      : s.provider === 'openai'
        ? L.panelExternal(s.model ?? '')
        : L.panelSubscription;
  const note = local
    ? L.panelLocalNote
    : s.provider === 'openai'
      ? L.panelExternalNote
      : L.panelSubscriptionNote;
  return (
    <section
      className={`ap-provider ${s.provider}`}
      aria-label={L.providerLabel}
      data-provider={s.provider}
    >
      <strong>{title}</strong>
      <span className="ap-provider-note">{note}</span>
      {s.filenamesAllowed && <p className="as-warn">{L.filenamesAllowed}</p>}
      {local && s.toolCalling === false && (
        <p className="as-warn" role="note">
          {L.panelToolless}
        </p>
      )}
    </section>
  );
}
