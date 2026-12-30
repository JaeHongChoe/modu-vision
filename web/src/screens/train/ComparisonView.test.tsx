import { StaticRouter } from 'react-router-dom';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type {
  ComparedCall,
  ComparedPhoto,
  ModelComparison,
  ModelListItem,
} from '../../api/training';
import type { Project } from '../../api';
import { ComparisonView } from './ComparisonView';

const GOODS = 9;
const photos: ComparedPhoto[] = Array.from({ length: 13 }, (_, i) => ({
  id: `p${i}`,
  name: `${i}.png`,
  defective: i >= GOODS,
  truth: [i >= GOODS ? '불량' : '양품'],
  width: 64,
  height: 64,
}));
/** 양품에 대한 답만 다르고 불량은 모두 불합격으로 본 분류 모델 */
const model = (modelId: string, rejects: number) => {
  const calls: ComparedCall[] = photos.map((p, i) => {
    const bad = p.defective || i < rejects;
    return {
      photoId: p.id,
      prediction: bad ? '불량' : '양품',
      verdict: bad ? 'NG' : 'REVIEW',
      modelVerdict: bad ? 'NG' : 'OK',
      score: 0.9,
      misclassifiedDefect: false,
      missed: false,
    };
  });
  return {
    modelId,
    total: 13,
    photoIdsHash: 'same',
    defects: 4,
    misclassifiedDefects: 0,
    missed: 0,
    falseRejects: rejects,
    review: GOODS - rejects,
    wrong: rejects,
    msPerPhoto: null,
    sizeBytes: 1000,
    photos: calls,
  };
};
const item = (id: string, displayName: string) =>
  ({ id, displayName, model: 'efficientnet_b0', createdAt: 0 }) as ModelListItem;

function draw(models: ReturnType<typeof model>[], extra: Partial<ModelComparison> = {}) {
  const html = renderToStaticMarkup(
    <StaticRouter location="/p/p/operate/model">
      <ComparisonView
        project={{ id: 'p', task: 'goodbad' } as unknown as Project}
        comparison={{
          split: 'test',
          splitDigest: 'd',
          usedForSelection: false,
          usedForPassPolicy: false,
          total: 13,
          photoIdsHash: 'same',
          rankingAllowed: true,
          photos,
          models,
          ...extra,
        }}
        items={[
          item('job_aaaaaa', '첫 모델'),
          item('job_bbbbbb', '둘째 모델'),
          item('job_cccccc', '셋째 모델'),
        ]}
        catalogue={undefined}
        activeModelId={null}
        onDesignate={() => {}}
        onReady={() => {}}
        onClose={() => {}}
      />
    </StaticRouter>,
  );
  const table = /<table class="data-table comparison-summary">[\s\S]*?<\/table>/.exec(html)![0];
  const text = (part: string) => part.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
  const rows = [...table.matchAll(/<tr[\s\S]*?<\/tr>/g)].slice(1).map((r) => r[0]);
  return { html: text(html), rows, lines: rows.map(text) };
}

describe('모델 비교표', () => {
  it('양품을 모두 불합격으로 본 모델은 맨 아래에 붉은 표시로 있고, 재검 주의는 그 모델의 이름을 말한다', () => {
    const { html, rows, lines } = draw([model('job_aaaaaa', GOODS), model('job_bbbbbb', 0)]);
    expect(lines[0]).toContain('둘째 모델');
    expect(lines[0]).toContain('놓친 불량 공동 최소');
    expect(lines[0]).toContain('동률 중 과검출 최소');
    expect(lines[1]).toContain('첫 모델');
    expect(lines[1]).toContain('양품 9장을 모두 불량으로 봄');
    expect(rows[1]).toMatch(/class="pill bad"/);
    expect(lines[1]).not.toMatch(/최소/);
    expect(html).toContain(
      '‘둘째 모델 · 번호 bbbbbb’ 모델은 비교한 13장 중 9장을 사람이 확인해야 합니다.',
    );
    expect(html).not.toContain('‘첫 모델 · 번호 aaaaaa’ 모델은 비교한');
    expect(html).toContain('같으면 과검출, 모델이 확신하지 못한 사진이 적은 순서입니다.');
    expect(html).toContain('양품을 모두 불량으로 본 모델은 놓친 불량이 적어도 맨 아래에 둡니다.');
  });

  it('사람이 확인할 사진은 모델 목록의 재검과 보류한 합격 후보로 나누어 적고, 나눈 수가 없으면 적지 않는다', () => {
    const split = { ...model('job_aaaaaa', 0), modelReview: 2, heldPasses: 7 };
    const { html, lines } = draw([split, model('job_bbbbbb', 0)]);
    expect(html).toContain('사람이 확인할 사진');
    expect(lines.find((l) => l.includes('첫 모델'))).toContain('9장 재검 2 + 보류한 합격 후보 7');
    expect(lines.find((l) => l.includes('둘째 모델'))).not.toContain('보류한 합격 후보');
  });

  it('동률이면 함께 표시하고 붉은 표시와 맨 아래 설명은 없다', () => {
    const { html, lines } = draw([model('job_aaaaaa', 2), model('job_bbbbbb', 2)]);
    expect(lines[0]).toContain('첫 모델');
    for (const line of lines) {
      expect(line).toContain('놓친 불량 공동 최소');
      expect(line).not.toContain('동률 중');
    }
    expect(html).not.toContain('모두 불량으로');
  });

  it('정답이 달라 순위를 매기지 않으면 순서를 바꾸지 않고, 자기 기록으로 확인한 표시만 단다', () => {
    const { lines } = draw([model('job_aaaaaa', GOODS), model('job_bbbbbb', 0)], {
      rankingAllowed: false,
      differentLabelPhotos: 1,
    });
    expect(lines[0]).toContain('첫 모델');
    expect(lines[0]).toContain('양품 9장을 모두 불량으로 봄');
    expect(lines.join()).not.toMatch(/최소/);
  });
});
