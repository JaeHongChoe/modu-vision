import { describe, expect, it } from 'vitest';
import { approvalReceipt, currentApproval, type FileApproval } from './pretrained';
import type { PretrainedFile, PretrainedFiles } from './setup';
import { pretrained as M } from '../messages.adminSetup';

const target: PretrainedFile = {
  recipe: 'segnext_t',
  task: 'segmentation',
  model: '분할 모델',
  fileName: '자료.bin',
  publisher: '기록',
  notice: '검토',
  licence: '별도 검토',
  sourcePage: '',
  licenceUrl: '',
  sha256: 'a'.repeat(64),
  state: 'missing',
};
const upload = {
  uploadId: 'transfer',
  recipe: target.recipe,
  fileName: target.fileName,
  sizeBytes: 20,
  receivedBytes: 20,
  chunkBytes: 4,
  startedAt: '2026-01-01T12:00:00Z',
};
const apply: FileApproval = { kind: 'approve', licenceNote: '시험 승인', upload };
const receipt: PretrainedFile = {
  ...target,
  state: 'approved',
  approvedAt: '2026-01-01T12:10:00Z',
  approvedBy: '검토자',
  approvedVia: 'upload',
  sizeBytes: 20,
  licenceNote: apply.licenceNote,
};
const packet = (...items: PretrainedFile[]): PretrainedFiles => ({ enabled: true, items });

describe('사전 학습 파일 승인 응답', () => {
  it('올린 파일과 서버에 직접 복사한 파일의 승인 경로를 구분한다', () => {
    const direct = { ...receipt, approvedVia: 'server_path' as const };
    const approval: FileApproval = { kind: 'approve', licenceNote: apply.licenceNote };
    expect(approvalReceipt(packet(receipt), target, apply)).toEqual(receipt);
    expect(approvalReceipt(packet(direct), target, approval)).toEqual(direct);
    expect(approvalReceipt(packet(receipt), target, approval)).toBeNull();
    expect(approvalReceipt(packet(direct), target, apply)).toBeNull();
    expect(currentApproval(receipt, { ...receipt })).toBe(true);
    expect(M.done('분할용', true)).toContain('설치하고 승인 기록을 남겼습니다.');
    expect(M.done('분할용', false)).toContain(
      '서버에 복사한 분할용 파일의 전체 SHA-256을 확인하고 승인 기록을 남겼습니다.',
    );
    expect(M.done('분할용', false)).not.toContain('설치하고');
  });

  it('여러 기록, 빈 기록, 다른 대상·근거와 맞지 않는 해시를 승인으로 인정하지 않는다', () => {
    for (const invalid of [{}, packet(), packet(receipt, receipt)])
      expect(approvalReceipt(invalid as PretrainedFiles, target, apply)).toBeNull();
    const cases: Partial<PretrainedFile>[] = [
      { state: 'unapproved' },
      { recipe: 'yolox_tiny' },
      { task: 'detection' },
      { model: '다른 모델' },
      { fileName: '다른 자료' },
      { sha256: 'b'.repeat(64) },
      { pendingUpload: upload },
      { sizeBytes: 21 },
      { sizeBytes: null },
      { approvedBy: null },
      { approvedAt: 'invalid' },
      { approvedVia: 'command' },
      { licenceNote: '다른 근거' },
    ];
    for (const changed of cases) {
      const item = { ...receipt, ...changed };
      expect(approvalReceipt(packet(item), target, apply)).toBeNull();
      expect(currentApproval(receipt, item)).toBe(false);
    }
    expect(currentApproval(receipt, { ...receipt, approvedBy: '다른 검토자' })).toBe(false);
    expect(currentApproval(receipt, { ...receipt, approvedAt: '2026-01-01T13:10:00Z' })).toBe(
      false,
    );
  });
});
