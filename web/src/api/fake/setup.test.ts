import { describe, expect, it } from 'vitest';
import { createFakeSetup, FAKE_PRETRAINED_CONTENT } from './setup';
import { formatGiB } from '../../domain/format';

const fake = (noPretrained = true) =>
  createFakeSetup({ speedUp: 1000, noPretrained, diskFull: false, team: true });

describe('가짜 서버의 사전 학습 파일', () => {
  it('승인 대상과 같은 내용만 설치하고 승인 근거를 남긴다', async () => {
    const setup = fake();
    expect((await setup.getPretrainedFiles()).items.map((i) => i.state)).toEqual([
      'missing',
      'missing',
    ]);
    const file = new File([FAKE_PRETRAINED_CONTENT.yolox_tiny!], 'yolox_tiny_8x8.pth');
    const up = await setup.uploadPretrained('yolox_tiny', file, () => undefined);
    await expect(setup.completePretrainedUpload(up.uploadId, '  ')).rejects.toMatchObject({
      code: 'licence_note_required',
    });
    const after = await setup.completePretrainedUpload(up.uploadId, 'Apache-2.0 확인');
    const row = after.items.find((i) => i.recipe === 'yolox_tiny')!;
    expect(row.state).toBe('approved');
    expect(row.licenceNote).toBe('Apache-2.0 확인');
    expect((await setup.getAdminSummary()).pretrained.approved).toBe(1);
  });

  it('저장된 승인은 다른 화면의 제출로 덮어쓰지 않는다', async () => {
    const setup = fake();
    const recipe = 'yolox_tiny';
    const upload = () =>
      setup.uploadPretrained(
        recipe,
        new File([FAKE_PRETRAINED_CONTENT[recipe]!], '시험.bin'),
        () => undefined,
      );
    const first = await upload();
    const review = await setup.completePretrainedUpload(first.uploadId, '처음 승인');
    const previous = review.items.find((i) => i.recipe === recipe)!;
    const other = await upload();
    await expect(setup.completePretrainedUpload(other.uploadId, '다시 전송')).rejects.toMatchObject(
      {
        code: 'approval_changed',
      },
    );
    await expect(setup.approveInstalledPretrained(recipe, '새 검토')).rejects.toMatchObject({
      code: 'approval_changed',
    });
    expect((await setup.getPretrainedFiles()).items.find((i) => i.recipe === recipe)).toEqual(
      previous,
    );
  });

  it('한 글자라도 다르면 전체 해시가 달라 거절하고 받은 파일을 버린다', async () => {
    const setup = fake();
    const text = FAKE_PRETRAINED_CONTENT.segnext_t!;
    const file = new File([text.slice(0, -1) + 'X'], 'mscan_t_20230227-119e8c9f.pth');
    const up = await setup.uploadPretrained('segnext_t', file, () => undefined);
    await expect(setup.completePretrainedUpload(up.uploadId, '검토')).rejects.toMatchObject({
      code: 'hash_mismatch',
    });
    const row = (await setup.getPretrainedFiles()).items.find((i) => i.recipe === 'segnext_t')!;
    expect(row.state).toBe('missing');
    expect(row.pendingUpload).toBeNull();
  });

  it('멈춘 업로드는 같은 파일로 받은 곳부터 이어 간다', async () => {
    const setup = fake();
    const file = new File([FAKE_PRETRAINED_CONTENT.yolox_tiny!], 'yolox_tiny_8x8.pth');
    const stop = new AbortController();
    await expect(
      setup.uploadPretrained(
        'yolox_tiny',
        file,
        (p) => {
          if (p.receivedBytes > 0) stop.abort();
        },
        stop.signal,
      ),
    ).rejects.toMatchObject({ code: 'aborted' });
    const pending = (await setup.getPretrainedFiles()).items[0]!.pendingUpload!;
    expect(pending.receivedBytes).toBeGreaterThan(0);
    const seen: number[] = [];
    await setup.uploadPretrained('yolox_tiny', file, (p) => seen.push(p.receivedBytes));
    expect(seen[0]).toBe(pending.receivedBytes);
  });

  it('팀 설치의 백업 기록과 다음 예약을 준다', async () => {
    const b = await fake(false).getBackups();
    expect(b.schedule).toBe('active');
    expect(b.nextRunAt).toBeTruthy();
    expect((b.history ?? []).map((h) => h.kind)).toEqual(['scheduled', 'manual']);
  });
});

describe('저장 공간 크기', () => {
  it('바이트부터 GiB까지 이진 단위를 구분하고 측정하지 못한 값은 구분한다', () => {
    expect(formatGiB(Number.NaN)).toBe('미측정');
    expect(formatGiB(-1)).toBe('미측정');
    expect(formatGiB(0)).toBe('0 B');
    expect(formatGiB(37)).toBe('37 B');
    expect(formatGiB(300 * 1024)).toBe('300 KiB');
    expect(formatGiB(5.25 * 1024 ** 2)).toBe('5.3 MiB');
    expect(formatGiB(157 * 1024 ** 2)).toBe('157 MiB');
    expect(formatGiB(312 * 1024 ** 3)).toBe('312.0 GiB');
    expect(formatGiB(1500 * 1024 ** 3)).toBe('1,500.0 GiB');
  });
});
