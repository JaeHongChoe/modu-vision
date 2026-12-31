/**
 * 지금 운영 모델의 수임을 밝히는 문구. 다른 모델을 지정하면 수를 처음부터 세므로, 언제 지정한 모델의 수인지와
 * 이전 운영 모델의 기록이 빠졌음을 함께 말한다. 이전 운영 모델이 놓쳤을 불량은 따로 한 줄로 남긴다.
 */
import { num } from './domain/num';

export interface OperatingModel {
  /** 화면에 쓰는 모델 번호 */
  number: string;
  /** 지금 운영 모델로 지정한 시각. 지정 이력에 없으면 null */
  designated: string | null;
  /** 이 프로젝트에 이전 운영 모델이 있었다 */
  earlier: boolean;
}

export const designatedModel = {
  name: (model?: OperatingModel | null) =>
    model
      ? `현재 운영 모델(${[model.number, model.designated && `${model.designated} 지정`].filter(Boolean).join(' · ')})`
      : '현재 운영 모델',
  scope: (model?: OperatingModel | null) =>
    model?.earlier ? ' 이전 운영 모델의 기록은 이 수에 포함하지 않습니다.' : '',
  /** 조회 기간에 이전 운영 모델이 자동 합격 보류 중에 합격으로 판단한 사진 */
  earlier: (r: { models: number; held: number; confirmedFail: number }) =>
    `이전 운영 모델${r.models > 1 ? ` ${num(r.models)}개` : ''}의 보류 기간 대조: 합격으로 판단한 사진 ${num(r.held)}장 중 ${num(r.confirmedFail)}장을 사람이 불합격으로 확정했습니다.`,
} as const;

export const modelFiles = {
  missingOrChanged: '운영 모델 파일이 없거나 바뀌었습니다.',
  restore: '확인된 전체 사본을 되돌려 놓은 뒤 운영 모델을 다시 지정하십시오.',
  effect: '자동 판정을 멈췄습니다. 들어오는 사진은 모두 재검으로 보냅니다.',
};
/** 학습을 마칠 때 성과를 확인하지 못한 모델의 합격 후보. 사진의 사유와 자동 합격의 조건이 같은 문장을 쓴다. */
export const learningUnchecked =
  '이 모델은 학습 성과를 자동으로 확인하지 못했습니다. 다시 학습하여 확인될 때까지 합격 후보는 사람이 확인합니다.';

export const modelFilesNotice = `${modelFiles.missingOrChanged} ${modelFiles.restore} ${modelFiles.effect}`;
