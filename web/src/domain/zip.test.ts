import { describe, expect, it } from 'vitest';
import { buildZip, contractOf, listZip, readPackage } from './zip';

const enc = new TextEncoder();

describe('zip 읽기', () => {
  it('저장 방식 zip의 목록과 내용을 읽는다', async () => {
    const bytes = buildZip([
      { name: 'a.txt', data: enc.encode('안녕') },
      { name: 'b/c.bin', data: new Uint8Array([1, 2, 3]) },
    ]);
    const entries = listZip(bytes);
    expect(entries?.map((e) => [e.name, e.size])).toEqual([
      ['a.txt', 6],
      ['b/c.bin', 3],
    ]);
    expect(listZip(new Uint8Array(10))).toBeNull();
  });

  it('metadata.json의 규격과 LICENCE.txt를 읽고, 모르는 값은 비운다', async () => {
    const meta = {
      engine: 'e',
      classes: ['a', 'b'],
      input_size: [64, 32],
      mean: [0, 0, 0],
      std: [1, 1, 1],
      pretrained: true,
      pretrained_source: 'timm/x',
      policy: { threshold: 0.7 },
      trainingPhotosBySplit: { train: 5, val: 2 },
      runtimeVersions: { onnxruntime: '1.0' },
    };
    const zip = buildZip([
      { name: 'metadata.json', data: enc.encode(JSON.stringify(meta)) },
      { name: 'LICENCE.txt', data: enc.encode('이용 안내') },
      { name: 'model.onnx', data: new Uint8Array(4) },
    ]);
    const pkg = await readPackage('m1', new Blob([zip as BlobPart]));
    expect(pkg.filename).toBe('model-m1.zip');
    expect(pkg.files.map((f) => f.name)).toEqual(['metadata.json', 'LICENCE.txt', 'model.onnx']);
    expect(pkg.contract).toMatchObject({
      engine: 'e',
      inputSize: [64, 32],
      threshold: 0.7,
      suspendOK: null,
      pretrained: true,
      pretrainedSource: 'timm/x',
      trainingPhotosBySplit: { train: 5, val: 2 },
    });
    expect(pkg.licence).toBe('이용 안내');
  });

  it('압축된(deflate) 항목도 읽는다', async () => {
    const text = '{"classes":["x"]}';
    const compressed = new Uint8Array(
      await new Response(
        new Blob([enc.encode(text)]).stream().pipeThrough(new CompressionStream('deflate-raw')),
      ).arrayBuffer(),
    );
    const stored = buildZip([{ name: 'metadata.json', data: enc.encode(text) }]);
    // 저장 방식 zip의 항목 하나를 deflate 항목으로 바꿔 쓴다 (방식 8, 압축 크기).
    const out = new Uint8Array(stored.length - text.length + compressed.length);
    const nameLen = 'metadata.json'.length;
    const localEnd = 30 + nameLen;
    out.set(stored.subarray(0, localEnd));
    out.set(compressed, localEnd);
    const rest = stored.subarray(localEnd + text.length);
    out.set(rest, localEnd + compressed.length);
    const dv = new DataView(out.buffer);
    dv.setUint16(8, 8, true);
    dv.setUint32(18, compressed.length, true);
    const central = localEnd + compressed.length;
    dv.setUint16(central + 10, 8, true);
    dv.setUint32(central + 20, compressed.length, true);
    dv.setUint32(out.length - 22 + 16, central, true);
    const pkg = await readPackage('m', new Blob([out as BlobPart]));
    expect(pkg.contract.classes).toEqual(['x']);
  });

  it('zip을 읽지 못해도 내려받을 파일은 그대로 돌려준다', async () => {
    const blob = new Blob([new Uint8Array([1, 2, 3])]);
    const pkg = await readPackage('m', blob);
    expect(pkg.files).toEqual([]);
    expect(pkg.blob).toBe(blob);
  });

  it('이상 점수의 두 경계와 불합격 기준 없음, 이전 단일 기준을 구분한다', () => {
    const policy = { threshold: 0.89, failThreshold: 0.9591 };
    const contract = contractOf({
      policy,
      trial: true,
      trainingPhotosBySplit: { test: 3, val: 4, train: 11 },
      inspectionRegion: { revision: 8, exclude: [{ handling: 'mask' }], evaluated: false },
    });
    expect(contract).toMatchObject({
      trial: true,
      threshold: 0.89,
      failThreshold: 0.9591,
      region: { revision: 8, masked: true, evaluated: false },
    });
    expect(Object.keys(contract.trainingPhotosBySplit)).toEqual(['train', 'val', 'test']);
    expect(contractOf({ policy: { failThreshold: null } }).failThreshold).toBeNull();
    expect(contractOf({ policy: { threshold: 0.89 } }).failThreshold).toBeUndefined();
  });

  it('종류 분류와 양품·불량 분류, 검사 영역 밖의 가림을 구분한다', () => {
    const task = 'classification';
    expect(contractOf({ task, policy: { normal: [] } }).sorting).toBe(true);
    expect(
      contractOf({ task, policy: { normal: ['양품'], threshold: 1, defectThreshold: 0.6 } }),
    ).toMatchObject({
      sorting: false,
      threshold: 1,
      defectThreshold: 0.6,
    });
    expect(
      contractOf({
        inspectionRegion: { revision: 3, outside: 'mask', include: [{}], evaluated: true },
      }).region,
    ).toEqual({ revision: 3, masked: true, evaluated: true });
  });

  it('정상 이름표가 바뀐 패키지는 평가를 보류하고 과거의 놓침을 지금의 수치로 읽지 않는다', () => {
    const approvalBlockedBy = 'inspection_region_normal_changed';
    const { region } = contractOf({
      inspectionRegion: { revision: 1, evaluated: false, approvalBlockedBy },
    });
    expect(region).toEqual({ revision: 1, evaluated: false, masked: false, approvalBlockedBy });
  });

  it('다시 평가한 검사 영역의 놓침과 자동 불합격 중지를 함께 읽는다', () => {
    const latestEvaluation = {
      originalTotal: 158,
      evaluated: 158,
      missed: 1,
      falseRejects: 17,
      review: 2,
    };
    const approvalBlockedBy = 'inspection_region_missed';
    const inspectionRegion = { revision: 3, evaluated: true, latestEvaluation, approvalBlockedBy };
    const policy = { suspendOK: true, automaticRejectHeld: true };
    expect(contractOf({ policy, inspectionRegion })).toMatchObject({
      ...policy,
      region: { latestEvaluation, approvalBlockedBy, evaluated: true },
    });
    const ignored = contractOf({
      policy: { automaticRejectHeld: 'false' },
      inspectionRegion: {
        ...inspectionRegion,
        latestEvaluation: { ...latestEvaluation, missed: -1 },
        approvalBlockedBy: 'constructor',
      },
    });
    expect(ignored.automaticRejectHeld).toBeUndefined();
    expect(ignored.region?.approvalBlockedBy).toBeUndefined();
    expect(ignored.region?.latestEvaluation?.missed).toBeNull();
  });

  it('metadata가 이상해도 규격을 비워 둔다', () => {
    expect(contractOf(null)).toMatchObject({
      engine: null,
      inputSize: null,
      classes: [],
      threshold: null,
    });
    expect(contractOf({ input_size: [1] }).inputSize).toBeNull();
  });
});
