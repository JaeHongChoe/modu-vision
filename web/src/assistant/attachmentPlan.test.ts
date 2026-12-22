import { describe, expect, it } from 'vitest';
import { ApiError } from '../api/types';
import { friendlyMessage } from '../api/errors';
import { assistant as M } from '../messages';
import { MAX_FILE_BYTES } from '../domain/uploadPlan';
import { attachmentIssue, attachmentSize, planAttachment, uploadProblem } from './attachmentPlan';

const file = (path: string, size = 49) =>
  ({ webkitRelativePath: path, name: path.split('/').at(-1), size }) as File;

describe('도우미가 첨부할 자료', () => {
  it('판정으로 바꾸어도 사용자가 한 장을 선택하기 전에 파일을 빼거나 보내지 않는다', () => {
    const photos = [file('하나.png'), file('둘.png')];
    const plan = planAttachment(photos, 'predict', 'goodbad');
    expect(plan.batches.flat().map((entry) => entry.file)).toEqual(photos);
    expect(attachmentIssue(plan, 'predict')).toBe('판정할 사진을 한 장만 선택하십시오.');
    expect(attachmentIssue(plan, 'import_photos')).toBeNull();
    expect(
      attachmentIssue(planAttachment(photos.slice(1), 'predict', 'goodbad'), 'predict'),
    ).toBeNull();
  });
  it('보내지 못하는 두 번째 사진도 사용자 확인 전에는 자동으로 빼지 않는다', () => {
    const files = [file('첫 장.png'), file('큰 사진.jpg', MAX_FILE_BYTES + 1)];
    const plan = planAttachment(files, 'predict', 'goodbad');
    expect(plan.skipped).toEqual([{ name: '큰 사진.jpg', reason: 'too_large' }]);
    expect(attachmentIssue(plan, 'predict')).toBeTruthy();
  });
  it('영역 분할은 사진과 같은 경로의 이름표를 짝으로 보내고 사진만 센다', () => {
    const files = [
      file('폴더/하나.png', 715),
      file('폴더/하나.json', 59),
      file('폴더/둘.json'),
      file('폴더/.임시/셋.png'),
      file('폴더/.임시/셋.json'),
    ];
    const plan = planAttachment(files, 'import_photos', 'segmentation');
    expect(plan).toMatchObject({ files: 2, photos: 1, bytes: 774 });
    expect(plan.batches[0]?.map((entry) => entry.path)).toEqual(['하나.png', '하나.json']);
    expect(plan.skipped).toHaveLength(3);
    expect(M.attachSummary(plan.photos, attachmentSize(plan.bytes), plan.files - plan.photos)).toBe(
      '사진 1장 · 이름표 파일 1개 · 774바이트 첨부',
    );
    expect(planAttachment(files, 'predict', 'segmentation')).toMatchObject({
      files: 1,
      photos: 1,
      bytes: 715,
    });
  });
  it('작은 사진, 아직 보내지 않은 사진, 큰 사진의 크기를 구별한다', () => {
    expect([0, 18, 1024, 6144, 1024 ** 2].map(attachmentSize)).toEqual([
      '0바이트',
      '18바이트',
      '1 KiB',
      '6 KiB',
      '1.0 MiB',
    ]);
  });
  it('묶음 수나 용량 때문에 일부만 보낼 수 있으면 시작하지 않는다', () => {
    const files = Array.from({ length: 121 }, (_, i) => file(i + '.png', MAX_FILE_BYTES));
    expect(
      attachmentIssue(planAttachment(files, 'import_photos', 'location'), 'import_photos'),
    ).toContain('30');
    expect(
      attachmentIssue(planAttachment(files.slice(1), 'import_photos', 'location'), 'import_photos'),
    ).toBeNull();
  });
  it('허용량·저장 공간 안내와 취소 사유만 안전하게 표시한다', () => {
    for (const code of ['upload_quota', 'job_quota', 'disk_nearly_full']) {
      const message = friendlyMessage(code, '', { retryAfterSeconds: 1800 });
      expect(uploadProblem(new ApiError(code, message))).toBe(message);
      expect(uploadProblem(new ApiError(code, message), true)).toBe(message);
    }
    const restored = friendlyMessage('upload_quota', '', {
      retryAfterSeconds: 90,
      windowSeconds: 420,
    });
    expect(restored).toContain('7분');
    expect(restored).not.toContain('하루');
    expect(friendlyMessage('upload_quota', '', { retryAfterSeconds: 90 })).not.toContain('하루');
    expect(uploadProblem(new ApiError('aborted', ''))).toBe(M.uploadCancelled);
    expect(uploadProblem(new ApiError('other', '내부 오류'))).toBe(M.uploadFailed);
    expect(uploadProblem(new Error('내부 오류'), true)).toBe(M.files.sendFailed);
  });
});
