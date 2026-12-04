import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { useApi } from '../../api';
import { Button } from '../../components/Button';
export function ExpertFlag({ projectId, photoId }: { projectId: string; photoId: string }) {
  const api = useApi().projectAccess;
  const [reason, setReason] = useState('');
  const send = useMutation({
    mutationFn: () => api!.flag(projectId, { photoId, reason: reason.trim() }),
  });
  if (!api) return null;
  return (
    <details>
      <summary>전문가 확인 요청</summary>
      <label>
        확인이 필요한 이유{' '}
        <input
          maxLength={1000}
          value={reason}
          onChange={(e) => {
            send.reset();
            setReason(e.target.value);
          }}
        />
      </label>
      <Button
        disabled={!reason.trim() || send.isPending || send.isSuccess}
        onClick={() => send.mutate()}
      >
        확인 요청
      </Button>
      <p role="status">
        {send.error?.message ?? (send.isSuccess ? '담당자에게 확인을 요청했습니다.' : '')}
      </p>
    </details>
  );
}
