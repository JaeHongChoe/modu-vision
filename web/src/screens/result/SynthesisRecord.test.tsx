import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { RecordedSynthesis } from './SynthesisRecord';

it('혼합 학습에서 실제 불량 사용을 합성 전용과 혼동하지 않는다', () => {
  const html = renderToStaticMarkup(
    <RecordedSynthesis
      synthesis={{
        mode: 'mixed',
        targetClass: '얼룩',
        kinds: ['crack'],
        size: [8, 48],
        roiFraction: [0.13, 0.25, 0.936, 0.99],
        syntheticPerGood: 0.25,
        realFraction: 1,
        pasteFraction: 0.4,
      }}
      counts={{
        goodPhotos: 4,
        realDefectPhotos: 5,
        realDefectRegions: 5,
        syntheticDefects: 1,
        pastedDefects: 1,
      }}
    />,
  );
  expect(html).toContain(
    '혼합 학습에 직접 쓰거나 붙여넣는 실제 불량은 학습용 사진에서만 가져옵니다.',
  );
  expect(html).not.toContain('평가에만 쓰입니다.');
  expect(html).toContain('생성 설정의 이름표</dt><dd>얼룩');
  expect(html).toContain('생성 설정의 모양</dt><dd>균열');
  expect(html).toContain('합성 캔버스 한 변 (원본 픽셀)</dt><dd>8~48');
  expect(html).toContain('13% · 25% · 93.6% · 99%');
  expect(html).toContain('생성 수 설정</dt><dd>0.25');
  expect(html).toContain('직접 사용 확률</dt><dd>100%');
  expect(html).toContain('붙여넣기 확률</dt><dd>40%');
  expect(html).toContain('실제 불량</dt><dd>5장 · 영역 5개');
  expect(html).toContain('합성한 불량</dt><dd>1개');
});

it('실패한 후보의 합성 범위를 보여 주고 모델이나 생성 수를 추정하지 않는다', () => {
  const failed = renderToStaticMarkup(
    <RecordedSynthesis
      failedCandidate
      synthesis={{ mode: 'mixed', size: [3, 12], roiFraction: [0, 0, 1, 1] }}
      counts={null}
    />,
  );
  expect(failed).toContain('3~12');
  expect(failed).toContain('사진 전체');
  expect(failed).toContain('실패한 후보의 설정입니다.');
  expect(failed).not.toContain('이 모델에는');
  expect(failed).not.toContain('0개');
});

it('설정이 없는 이전 기록을 합성 전용으로 추정하지 않는다', () => {
  const old = renderToStaticMarkup(
    <RecordedSynthesis synthesis={null} counts={{ realDefectPhotos: 2 }} />,
  );
  expect(old).toContain('학습 방식 기록 없음');
  expect(old).not.toContain('합성 전용');
  expect(old).not.toContain('평가에만 쓰입니다.');
  const only = renderToStaticMarkup(
    <RecordedSynthesis synthesis={{ mode: 'syntheticOnly' }} counts={null} />,
  );
  expect(only).toContain('합성 전용');
  expect(only).toContain('평가에만 쓰입니다.');
  expect(only).toContain('이 모델에는 합성한 불량 수가 기록되어 있지 않습니다.');
});

it('패치 모델이 구별하지 않는 이름표를 학습 종류로 단정하지 않는다', () => {
  const old = renderToStaticMarkup(
    <RecordedSynthesis patch synthesis={{ mode: 'mixed', targetClass: '얼룩' }} counts={null} />,
  );
  expect(old).toContain('기록용 이름표</dt><dd>얼룩');
  expect(old).toContain('원본 패치 모델은 이름표별로 불량을 구분하지 않습니다.');
  expect(old).not.toContain('생성 설정의 이름표');
});
