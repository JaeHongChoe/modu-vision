import { expect, test, type Page } from '@playwright/test';
import { api, trainFast, upload } from './site-helpers';
import { partImage } from './images';
import type { ModelList } from '../src/api/training';

test('모델 이름과 메모는 편집한 칸만 저장하고 같은 칸을 고치면 작성한 값과 먼저 저장된 값을 함께 보인다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '모델 설명',
    task: 'classification',
  });
  await upload(
    id,
    Array.from({ length: 24 }, (_, i) => ({
      name: `${i}.png`,
      path: (i % 2 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 3000, i % 2 === 0),
    })),
  );
  const modelId = await trainFast(id);
  const list = async () =>
    (await api<ModelList>('/projects/' + id + '/models')).items.find((m) => m.id === modelId);
  const edit = async (p: Page) => {
    await p.goto('/p/' + id + '/operate/model');
    await p.getByRole('button', { name: '기록된 설정 보기' }).click();
    const form = p.locator('.recorded form');
    return {
      name: form.getByLabel('이름', { exact: true }),
      note: form.getByLabel('메모', { exact: true }),
      save: form.getByRole('button', { name: '저장', exact: true }),
    };
  };
  const another = await page.context().newPage();
  try {
    const a = await edit(page);
    const b = await edit(another);
    await a.name.fill('표면 확인');
    await b.note.fill('조명 변경');
    await b.save.click();
    await expect.poll(list).toMatchObject({ name: null, note: '조명 변경' });
    await a.save.click();
    await expect.poll(list).toMatchObject({ name: '표면 확인', note: '조명 변경' });
    await expect(a.note).toHaveValue('조명 변경');
    await a.note.fill('검증 재확인');
    await b.note.fill('두 번째 기록');
    await b.save.click();
    await expect.poll(list).toMatchObject({ name: '표면 확인', note: '두 번째 기록' });
    await a.save.click();
    await expect(page.locator('.recorded [role=alert]')).toContainText(
      '다른 곳에서 메모를 수정했습니다',
    );
    await expect(page.locator('.recorded-value')).toHaveText('두 번째 기록');
    await expect(a.note).toHaveValue('검증 재확인');
    await expect(a.save).toBeDisabled();
    expect(await list()).toMatchObject({ name: '표면 확인', note: '두 번째 기록' });
    await page.getByRole('button', { name: '작성한 값으로 계속 편집' }).click();
    await expect(a.note).toHaveValue('검증 재확인');
    await a.save.click();
    await expect.poll(list).toMatchObject({ name: '표면 확인', note: '검증 재확인' });
    await b.note.fill('다른 메모');
    await b.save.click();
    await another.getByRole('button', { name: '저장된 값 사용' }).click();
    await expect(b.note).toHaveValue('검증 재확인');
    await expect(b.save).toBeDisabled();
    expect(await list()).toMatchObject({ name: '표면 확인', note: '검증 재확인' });
  } finally {
    await another.close();
  }
});
