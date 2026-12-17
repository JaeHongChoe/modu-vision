import { describe, expect, it } from 'vitest';
import { Http } from './client';
import { createHttpAlertMail } from './alertMailHttp';

function setup(respond: (key: string) => unknown) {
  const calls: { method: string; url: string; body?: unknown }[] = [];
  const f = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace('/api/v2', '');
    const method = init.method ?? 'GET';
    calls.push({
      method,
      url,
      ...(typeof init.body === 'string' ? { body: JSON.parse(init.body) as unknown } : {}),
    });
    return new Response(JSON.stringify(respond(`${method} ${url}`)), { status: 200 });
  }) as typeof fetch;
  return { calls, mail: createHttpAlertMail(new Http({ fetch: f })) };
}

describe('메일 알림 어댑터', () => {
  it('받을 주소 저장, 시험 메일, 실패 목록과 다시 보내기를 서버 경로로 보낸다', async () => {
    const { mail, calls } = setup((key) =>
      key.endsWith('/failures')
        ? {
            failed: [{ deliveryId: 4 }],
            retrying: [{ deliveryId: 2, attempts: 5, type: 'reject_suspended', partial: true }],
            blocked: 'relay',
          }
        : { deliveryId: 4 },
    );
    await mail.setAlertMail('p 1', ['a', 'b']);
    await mail.testAlertMail('p 1');
    const status = await mail.failedAlertMail('p 1');
    expect(status.failed).toEqual([{ deliveryId: 4 }]);
    expect(status.retrying).toEqual([
      { deliveryId: 2, attempts: 5, type: 'reject_suspended', partial: true },
    ]);
    expect(status.blocked).toBe('relay');
    await mail.retryAlertMail('p 1', 4);
    await mail.getAlertMail('p 1');
    expect(calls.map((c) => `${c.method} ${c.url}`)).toEqual([
      'PUT /projects/p%201/alert-mail',
      'POST /projects/p%201/alert-mail/test',
      'GET /projects/p%201/alert-mail/failures',
      'POST /projects/p%201/alert-mail/failures/4/retry',
      'GET /projects/p%201/alert-mail',
    ]);
    expect(calls[0]?.body).toEqual({ recipients: ['a', 'b'] });
  });
});
