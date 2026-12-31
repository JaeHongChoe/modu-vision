import { useCallback, useContext, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useMutation } from '../../api/cacheWrite';
import { useApi, useCapabilities } from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { expertCheck as M } from '../../messages.access';
import { question as Q } from '../../messages.secondlabel';
import { ExpertSlot } from './ExpertSlot';
import { OpenRequest } from './OpenRequest';
import { PhotoQuestions } from './PhotoQuestions';
import { questionsKey } from './useQuestions';

export function PhotoClaimSlot({ photoId, ready }: { photoId: string; ready: boolean }) {
  const slot = useContext(ExpertSlot);
  const attach = slot?.attach;
  const host = useCallback(
    (node: HTMLDivElement | null) => attach?.(node && { node, ready }),
    [attach, ready],
  );
  return (
    <>
      <OpenRequest photoId={photoId} inViewer />
      {slot?.photoId === photoId && <div ref={host} className="expert-slot" aria-busy={!ready} />}
    </>
  );
}

export function ExpertFlag({
  projectId,
  photoId,
  inViewer = false,
  ready = true,
}: {
  projectId: string;
  photoId: string;
  inViewer?: boolean;
  ready?: boolean;
}) {
  const api = useApi().projectAccess;
  const shared = Boolean(useCapabilities().teamSettings);
  const slot = useContext(ExpertSlot);
  const cache = useQueryClient();
  const [reason, setReason] = useState('');
  const send = useMutation({
    mutationFn: () => api!.flag(projectId, { photoId, reason: reason.trim() }),
    onSuccess: () => {
      // 보냈다고 바로 알린다. 목록은 뒤에 읽는다
      void cache.invalidateQueries({ queryKey: questionsKey(projectId) });
      void cache.invalidateQueries({ queryKey: ['review-queue', projectId] });
    },
  });
  if (!api) return inViewer ? null : <OpenRequest photoId={photoId} inViewer={false} />;
  if (inViewer && slot?.kind === 'expert' && slot.photoId === photoId) return null;
  const open = !inViewer && <OpenRequest photoId={photoId} inViewer={false} />;
  const form = (
    <details className="expert-flag">
      <summary>{shared ? M.title : M.localTitle}</summary>
      {!shared && <p className="small muted">{M.localHint}</p>}
      <label className="flabel">
        {M.reason}
        <textarea
          className="input"
          rows={2}
          maxLength={1000}
          value={reason}
          readOnly={send.isPending || send.isSuccess}
          onChange={(e) => {
            if (send.isError) send.reset();
            setReason(e.target.value);
          }}
        />
      </label>
      {send.isSuccess ? (
        <div className="row">
          <span className="small" role="status">
            {shared ? M.sent : M.saved}
          </span>
          <LinkButton
            onClick={() => {
              send.reset();
              setReason('');
            }}
          >
            {M.next}
          </LinkButton>
        </div>
      ) : (
        <Button
          size="sm"
          disabled={!ready || !reason.trim() || send.isPending}
          onClick={() => send.mutate()}
        >
          {shared ? Q.send : M.save}
        </Button>
      )}
      {send.error && <FormError>{send.error.message}</FormError>}
    </details>
  );
  return (
    <>
      {open}
      <PhotoQuestions projectId={projectId} photoId={photoId} inViewer={inViewer} />
      {form}
    </>
  );
}
