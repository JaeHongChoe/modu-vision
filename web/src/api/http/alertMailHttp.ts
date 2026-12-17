import type { AlertMailApi, AlertMailState, FailedMailList } from '../alertMail';
import type { Http } from './client';

const base = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/alert-mail`;

export function createHttpAlertMail(http: Http): AlertMailApi {
  const state = async (projectId: string, init?: RequestInit) => {
    const { data, headers } = await http.jsonWithHeaders<AlertMailState>(base(projectId), init);
    return { ...data, queueRevision: headers.get('X-Modu-Queue-Revision') ?? 'unknown' };
  };
  return {
    getAlertMail: (projectId) => state(projectId),
    setAlertMail: (projectId, recipients, revision, queueRevision) =>
      state(projectId, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          ...(revision && { 'X-Modu-Mail-Revision': revision }),
          ...(queueRevision && { 'X-Modu-Queue-Revision': queueRevision }),
        },
        body: JSON.stringify({ recipients }),
      }),
    testAlertMail: (projectId, revision) =>
      http.json<{ deliveryId: number }>(`${base(projectId)}/test`, {
        method: 'POST',
        headers: revision ? { 'X-Modu-Mail-Revision': revision } : {},
      }),
    failedAlertMail: (projectId) => http.get<FailedMailList>(`${base(projectId)}/failures`),
    async retryAlertMail(projectId, deliveryId) {
      await http.post(`${base(projectId)}/failures/${deliveryId}/retry`);
    },
  };
}
