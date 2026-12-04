import { usePersonName } from '../TeamSession';
import { useId, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useApi } from '../../api';
import type { Action } from '../../api/generated';
import type { QueueItem } from '../../api/projectAccess';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { Pill } from '../../components/Tag';
import { claim as M, queue as Q } from '../../messages.access';

/** 오늘에서 맡고 연 항목: 프로젝트 화면 위에 무엇을 맡았는지와 끝내는 단추를 둔다. */
export function ReviewAssignment() {
  const person = usePersonName();
  const { projectId = '' } = useParams();
  const item = (useLocation().state as { assignment?: QueueItem } | null)?.assignment;
  const api = useApi().projectAccess;
  const cache = useQueryClient();
  const navigate = useNavigate();
  const noteId = useId();
  const [note, setNote] = useState('');
  const save = useMutation({
    mutationFn: (action: Action['action']) => api!.act(projectId, { item: item!.id, action, note }),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ['review-queue', projectId] });
      navigate('/');
    },
  });
  if (!api || !item) return null;
  const decision = item.decision ? (M.decisions[item.decision] ?? item.decision) : '';
  const withNote = item.kind === 'expert' || item.kind === 'second';
  return (
    <Card className="claim-bar" aria-labelledby="claim-title">
      <div className="meta">
        <p className="row">
          <strong id="claim-title">{M.title}</strong>
          <Pill>{Q.kinds[item.kind]}</Pill>
        </p>
        {item.kind === 'second' && item.firstReviewer && (
          <p className="small">{M.firstBy(person(item.firstReviewer), decision)}</p>
        )}
        {item.reason && <p className="small">{M.reason(item.reason)}</p>}
      </div>
      {withNote && (
        <div className="note">
          <label className="flabel" htmlFor={noteId}>
            {M.note}
          </label>
          <input
            id={noteId}
            className="input"
            value={note}
            maxLength={1000}
            aria-describedby={noteId + '-hint'}
            onChange={(e) => setNote(e.target.value)}
          />
          <span className="hint" id={noteId + '-hint'}>
            {M.noteHint}
          </span>
        </div>
      )}
      <div className="acts">
        {item.kind === 'expert' && (
          <Button
            variant="primary"
            disabled={save.isPending}
            onClick={() => save.mutate('resolve')}
          >
            {M.resolve}
          </Button>
        )}
        {item.kind === 'second' && (
          <>
            <Button
              variant="primary"
              disabled={save.isPending}
              onClick={() => save.mutate('agree')}
            >
              {M.agree}
            </Button>
            <Button disabled={save.isPending} onClick={() => save.mutate('disagree')}>
              {M.disagree}
            </Button>
          </>
        )}
        <LinkButton disabled={save.isPending} onClick={() => save.mutate('release')}>
          {M.release}
        </LinkButton>
      </div>
      {save.error && <FormError>{save.error.message}</FormError>}
    </Card>
  );
}
