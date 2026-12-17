import { describe, expect, it } from 'vitest';
import { createFakeAlertMail } from './alertMail';

const at = (name: string) => [name, 'plant.test'].join('@');

describe('가짜 메일 알림', () => {
  it('주소를 검사하고 중복을 한 번만 저장하며, 끄면 시험 메일을 거절한다', async () => {
    const mail = createFakeAlertMail(1000, false);
    await expect(mail.setAlertMail('p', [at('a'), 'not an address'])).rejects.toMatchObject({
      code: 'invalid_recipient',
    });
    const saved = await mail.setAlertMail('p', [at('a'), at('A'), ` ${at('b')} `]);
    expect(saved.recipients).toEqual([at('a'), at('b')]);
    expect(saved.enabled).toBe(true);
    await mail.testAlertMail('p');
    expect((await mail.getAlertMail('p')).attempts[0]).toMatchObject({
      type: 'test',
      result: 'sent',
    });
    await mail.setAlertMail('p', []);
    await expect(mail.testAlertMail('p')).rejects.toMatchObject({ code: 'mail_disabled' });
  });

  it('실패한 알림은 받을 주소가 있을 때만 다시 보낸다', async () => {
    const mail = createFakeAlertMail(1000, true);
    expect((await mail.failedAlertMail('p')).failed).toHaveLength(1);
    expect((await mail.getAlertMail('p')).recipients).toEqual([at('quality')]);
    expect((await mail.failedAlertMail('p')).blocked).toBeNull();
    await mail.setAlertMail('p', []);
    expect((await mail.failedAlertMail('p')).blocked).toBe('recipients');
    await expect(mail.retryAlertMail('p', 17)).rejects.toMatchObject({ code: 'mail_disabled' });
    expect((await mail.failedAlertMail('p')).failed).toHaveLength(1);
    await mail.setAlertMail('p', [at('a')]);
    await mail.retryAlertMail('p', 17);
    expect(await mail.failedAlertMail('p')).toEqual({ failed: [], retrying: [], blocked: null });
  });
});
