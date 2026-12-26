import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { CurveSeries } from '../../api';
import { SeriesCurves } from './TrainingCurves';

const partial: CurveSeries = {
  jobId: 'first',
  method: 'epochs',
  state: 'running',
  totalEpochs: 82,
  points: [
    { epoch: 1, trainLoss: 3 },
    { epoch: 2, trainLoss: 1 },
  ],
};
const draw = (patch: Partial<CurveSeries>) =>
  renderToStaticMarkup(<SeriesCurves series={{ ...partial, ...patch }} />);

describe('학습 곡선과 실제 회차 기록', () => {
  it('실제로 나온 점수의 계산 단위와 불량 확인 방법을 구분한다', () => {
    const regions = draw({ points: [{ epoch: 1, dice: 0.873, miou: 0.885 }] });
    expect(regions).toContain('검증 점수 읽는 법');
    expect(regions).toContain('배경을 빼고');
    expect(regions).toContain('배경도 한 종류로 포함');
    expect(regions).not.toContain('박스');
    const boxes = draw({ points: [{ epoch: 1, f1: 1, map50: 1, map: 0.989924 }] });
    expect(boxes).toContain('박스 겹침 기준을 50%');
    expect(boxes).toContain('95%까지 5%포인트씩');
    expect(boxes).toContain('검증한 회차마다');
    expect(boxes).toContain('놓친 불량 수');
    const labels = draw({ points: [{ epoch: 1, accuracy: 0.5, f1: 1 / 3 }] });
    expect(labels).toContain('이름표별 점수를 같은 비중으로');
    expect(labels).toContain('이름표를 잘못 판단한 사진');
    expect(labels).not.toContain('놓친 불량 수');
    expect(draw({})).not.toContain('검증 점수 읽는 법');
  });
  it('검증 점수 그림의 설명은 모델을 고르는 데 쓴 사진이라고 밝힌다', () => {
    const score = draw({ points: [{ epoch: 1, accuracy: 0.5 }] });
    const caption = score.match(/<figcaption.*?<\/figcaption>/g)!.join(' ');
    expect(caption).toContain('검증 점수');
    expect(caption).toContain('모델을 고르는 데 쓴 검증 사진');
    expect(draw({})).not.toContain('모델을 고르는 데 쓴');
  });
  it('아주 작은 손실이나 끝값에 가까운 검증 점수를 0과 100%로 바꾸지 않는다', () => {
    const near = draw({ points: [{ epoch: 1, trainLoss: 1e-6, accuracy: 0.99996, f1: 0.00004 }] });
    expect(near).toContain('학습 손실 0.000001');
    expect(near).toContain('정확도 99.99% 초과');
    expect(near).toContain('F1 0.01% 미만');
    const exact = draw({ points: [{ epoch: 1, trainLoss: 0, accuracy: 1, f1: 0 }] });
    expect(exact).toContain('학습 손실 0');
    expect(exact).toContain('정확도 100%');
    expect(exact).toContain('F1 0%');
  });
  it('재현율은 찾은 비율이므로 내려 쓰고 다른 점수는 그대로 쓴다', () => {
    const one = draw({ points: [{ epoch: 1, precision: 0.99986, recall: 0.99986 }] });
    expect(one).toContain('정밀도 99.99%');
    expect(one).toContain('재현율 99.9%');
    expect(one).not.toContain('재현율 99.99%');
    expect(draw({ points: [{ epoch: 1, recall: 1 }] })).toContain('재현율 100%');
  });
  it('학습 중에는 최대 회차까지, 완료 뒤에는 저장된 범위까지만 그린다', () => {
    const waiting = draw({ points: [] });
    expect(waiting).toContain('회차별 기록을 기다리는 중');
    expect(waiting).not.toContain('첫 회차가 끝나면');
    const running = draw({});
    expect(running).toContain('cc-tick-x">80</text>');
    expect(running).not.toContain('기록된 회차가 적습니다');
    const ended = draw({ state: 'done' });
    expect(ended).toContain('82회 중 2회 기록');
    expect(ended).toContain('기록된 회차가 적습니다');
    expect(ended).not.toContain('cc-tick-x">80</text>');
    expect(ended).toContain('cc-tick-x">2</text>');
    expect(draw({ state: 'done', totalEpochs: 2 })).not.toContain('기록된 회차가 적습니다');
  });
});
