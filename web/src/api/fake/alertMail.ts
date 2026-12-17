import { ApiError } from '../types';
import type { AlertMailApi, AlertMailState, FailedMail, MailAttempt } from '../alertMail';
import { mail as M } from '../../messages.notify';

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const ADDRESS = /^[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;

/**
 * 가짜 메일 알림. 중계 서버는 합성 값이다. 'fail'이 든 주소가 있으면 중계 서버가 전달에 실패한다(합성).
 * `failedScene`이면 10회 실패한 메일 알림 하나가 운영 현황에 보인다.
 */
export function createFakeAlertMail(speedUp: number, failedScene: boolean): AlertMailApi {
  const routes = new Map<string, { recipients: string[]; at: string; attempts: MailAttempt[] }>();
  const failed = new Map<string, FailedMail[]>();
  let delivery = 0;
  const failedOf = (projectId: string) => {
    if (!failed.has(projectId) && failedScene && !routes.has(projectId))
      // 실패한 알림이 있다는 것은 받을 주소가 저장되어 있었다는 뜻이다
      routes.set(projectId, {
        recipients: [['quality', 'plant.test'].join('@')],
        at: '2026-11-30T23:00:00Z',
        attempts: [
          {
            deliveryId: 17,
            type: 'input_stopped',
            attemptedAt: '2026-12-01T05:20:00Z',
            attempt: 10,
            result: 'failed',
            error: 'connect_failed',
            reply: null,
          },
        ],
      });
    if (!failed.has(projectId))
      failed.set(
        projectId,
        failedScene
          ? [
              {
                deliveryId: 17,
                type: 'input_stopped',
                failedAt: '2026-12-01T05:20:00Z',
                attempts: 10,
              },
            ]
          : [],
      );
    return failed.get(projectId) ?? [];
  };
  const state = (projectId: string): AlertMailState => {
    const failures = failedOf(projectId);
    const route = routes.get(projectId);
    return {
      server: {
        configured: true,
        host: 'mail-relay.plant.test',
        port: 587,
        security: 'starttls',
        sender: ['vision-alerts', 'plant.test'].join('@'),
        authenticated: true,
      },
      enabled: Boolean(route),
      recipients: route?.recipients ?? [],
      configuredBy: route ? 'admin' : null,
      updatedAt: route?.at ?? null,
      pendingCount: 0,
      attempts: route ? [...route.attempts].reverse().slice(0, 20) : [],
      failed: failures,
    };
  };
  return {
    async getAlertMail(projectId) {
      await sleep(60 / speedUp);
      return state(projectId);
    },
    async setAlertMail(projectId, recipients) {
      await sleep(100 / speedUp);
      failedOf(projectId);
      const clean: string[] = [];
      for (const value of recipients) {
        const v = value.trim();
        if (!ADDRESS.test(v)) throw new ApiError('invalid_recipient', M.invalid(v));
        if (!clean.some((c) => c.toLowerCase() === v.toLowerCase())) clean.push(v);
      }
      if (clean.length > 20) throw new ApiError('validation_error', M.tooMany);
      if (clean.length === 0) routes.delete(projectId);
      else
        routes.set(projectId, {
          recipients: clean,
          at: new Date().toISOString(),
          attempts: routes.get(projectId)?.attempts ?? [],
        });
      return state(projectId);
    },
    async testAlertMail(projectId) {
      await sleep(80 / speedUp);
      failedOf(projectId);
      const route = routes.get(projectId);
      if (!route) throw new ApiError('mail_disabled', '메일 받을 주소를 먼저 저장하십시오.');
      delivery += 1;
      const failing = route.recipients.some((r) => r.includes('fail'));
      route.attempts.push({
        deliveryId: delivery,
        type: 'test',
        attemptedAt: new Date().toISOString(),
        attempt: 1,
        result: failing ? 'failed' : 'sent',
        error: failing ? 'connect_failed' : null,
        reply: null,
      });
      return { deliveryId: delivery };
    },
    async failedAlertMail(projectId) {
      await sleep(40 / speedUp);
      const items = failedOf(projectId);
      return {
        failed: items,
        retrying: [],
        blocked: items.length && !routes.has(projectId) ? 'recipients' : null,
      };
    },
    async retryAlertMail(projectId, deliveryId) {
      await sleep(60 / speedUp);
      const list = failedOf(projectId);
      if (!list.some((f) => f.deliveryId === deliveryId))
        throw new ApiError('not_found', '전송 실패 메일을 이 프로젝트에서 찾을 수 없습니다.');
      if (!routes.has(projectId))
        throw new ApiError('mail_disabled', '메일 받을 주소를 먼저 저장하십시오.');
      failed.set(
        projectId,
        list.filter((f) => f.deliveryId !== deliveryId),
      );
    },
  };
}
