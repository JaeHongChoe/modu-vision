import { expect, it } from 'vitest';
import { app, training } from '../messages';
import { settings } from '../messages.access';
import { acceleration } from '../messages.acceleration';
import { enhancement } from '../messages.enhancement';
import { evaluation } from '../messages.evaluation';
import { lineResponse } from '../messages.lineResponse';
import { operatingModel, overview } from '../messages.operation';
import { trends } from '../messages.trends';

it.each([
  ['처리 시간 → 운영 현황', lineResponse.back, overview.title],
  ['추이 → 운영 현황', trends.back, overview.title],
  ['검사 실행 가속 → 운영 모델', acceleration.back, operatingModel.title],
  ['만든 평가표 → 품목 평가표', evaluation.back, evaluation.title],
  ['프로젝트 설정 → 결과 확인', settings.backToResult, app.steps.result],
  ['검사 영향 확인 → 결과 확인', enhancement.impactBack, app.steps.result],
  ['고급 학습 → 학습', training.backToTrain, app.steps.train],
])('돌아가는 연결의 이름은 가는 화면의 이름이다: %s', (_, label, title) => {
  expect(label).toBe(title);
});
