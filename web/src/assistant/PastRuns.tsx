import { useQuery } from '@tanstack/react-query';
import { assistant as M } from '../messages';
import { useAssistantApi } from './context';
import type { RunSummary } from './types';

const MAX = 8;
const HEADER_ONLY = 2 ** 31 - 1;

export interface PastRun extends RunSummary {
  message: string;
}

/** 이 프로젝트(또는 전체)의 지난 요청. 목록 응답에는 문장이 없어, 사건 없이 머리글만 받아 채운다. */
export function usePastRuns(project: string | undefined, enabled: boolean) {
  const api = useAssistantApi();
  return useQuery({
    queryKey: ['assistant', 'runs', project ?? 'all'],
    enabled,
    queryFn: async (): Promise<PastRun[]> => {
      const list = (await api.listRuns(project)).slice(0, MAX);
      return Promise.all(
        list.map(async (r) => {
          try {
            const head = await api.events(r.id, HEADER_ONLY);
            return { ...r, state: head.state, message: head.message };
          } catch {
            return { ...r, message: '' };
          }
        }),
      );
    },
  });
}

const clip = (text: string, n = 48) => (text.length > n ? `${text.slice(0, n)}…` : text);

export function PastRuns({
  runs,
  loading,
  failed,
  currentId,
  onOpen,
}: {
  runs: PastRun[] | undefined;
  loading: boolean;
  failed: boolean;
  currentId: string | undefined;
  onOpen: (id: string) => void;
}) {
  if (failed) return <p className="small muted">{M.past.loadFailed}</p>;
  if (loading || !runs) return null;
  if (runs.length === 0) return <p className="small muted">{M.past.empty}</p>;
  return (
    <ul className="past">
      {runs.map((r) => (
        <li key={r.id}>
          <button
            type="button"
            className="past-row"
            aria-current={r.id === currentId ? 'true' : undefined}
            aria-label={M.past.openLabel(clip(r.message) || r.id)}
            onClick={() => onOpen(r.id)}
          >
            <span className="past-msg">{clip(r.message) || r.id}</span>
            <span className={`past-state ${r.state}`}>{M.past.states[r.state] ?? r.state}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
