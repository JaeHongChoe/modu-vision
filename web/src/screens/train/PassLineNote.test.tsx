import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { createFakeApi } from '../../api/fake';
import { NO_PASS_LINE } from '../../api/fake/training';
import { PassLineNote } from './StartChecks';

describe('합격선을 정할 수 없는 모델의 학습 전 안내', () => {
  it('서버가 준 문장을 그대로 적고, 없으면 아무것도 그리지 않는다', () => {
    const text = renderToStaticMarkup(<PassLineNote notice={NO_PASS_LINE} />);
    expect(text).toContain('자동 합격이 열리지 않으며');
    expect(renderToStaticMarkup(<PassLineNote notice={undefined} />)).toBe('');
  });
  it('양품 이름표가 있는 여러 종류 분류에서 학습 계획과 모델 목록이 같은 사실을 알린다', async () => {
    const api = createFakeApi({ speedUp: 1000 });
    const p = await api.createProject({ task: 'kinds', name: '시험' });
    await api.importPhotos(p.id, {});
    const said = async () => ({
      plan: (await api.getTrainingPlan(p.id, '보통')).passLineNotice,
      models: (await api.getTrainingCatalogue(p.id)).models
        .filter((m) => m.passLineNotice)
        .map((m) => m.model),
    });
    expect(await said()).toEqual({ plan: undefined, models: [] });
    const data = await api.getDataset(p.id);
    if (data.kind !== 'classification') throw new Error(data.kind);
    expect(data.labels.length).toBeGreaterThan(2);
    await api.setNormalLabel(p.id, data.labels[0]!.name, data.settingsRevision);
    expect(await said()).toEqual({
      plan: NO_PASS_LINE,
      models: (await api.getTrainingCatalogue(p.id)).models.map((m) => m.model),
    });
  });
});
