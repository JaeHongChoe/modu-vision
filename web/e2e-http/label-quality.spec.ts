import { expect, test } from '@playwright/test';
import { openFind } from '../e2e/label-page';
import { api, call, detectionImage, seedDetection, upload } from './site-helpers';
import { partImage } from './images';

/**
 * 진짜 백엔드의 불량 정의서와 이름표 품질 화면. 사진은 시험이 만든 합성 PNG다.
 * 이 시험 서버는 한 사람만 쓰므로 두 사람 확인의 독립 표시는 팀 서버 시험(e2e-team/label-quality)이 걷는다.
 */
type Book = {
  version: number;
  classes: {
    cls: string;
    definition: string;
    criteria: string;
    references: { id: string; kind: string; caption: string; width: number; height: number }[];
  }[];
};

test('불량 정의서: 정의와 기준 사진은 서버에 판으로 남고, 기준 사진은 원본과 따로 보관된다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await seedDetection('정의서 시험', 6, 3);
  await page.goto(`/p/${id}/settings`);
  await page.getByRole('link', { name: '이름표 품질 열기' }).click();
  await expect(page.getByRole('heading', { name: '이름표 품질', level: 1 })).toBeVisible();
  await expect(page.getByText('작성 전', { exact: true })).toBeVisible();

  const card = page.locator('.db-class', { hasText: '긁힘' });
  await card.getByRole('button', { name: '정의 고치기' }).click();
  await card.getByLabel('정의').fill('표면을 따라 난 가는 선 모양의 흠입니다.');
  await card.getByLabel('판정 기준').fill('길이 0.5 mm 이상이면 불량입니다.');
  await card.getByRole('button', { name: '저장' }).click();
  await expect(page.getByText('제1판', { exact: true })).toBeVisible();
  let book = await api<Book>(`/projects/${id}/defect-book`);
  expect(book.version).toBe(1);
  expect(book.classes.find((c) => c.cls === '긁힘')).toMatchObject({
    definition: '표면을 따라 난 가는 선 모양의 흠입니다.',
    criteria: '길이 0.5 mm 이상이면 불량입니다.',
  });

  // 불량 예: 프로젝트 사진에서 고른다
  await card.getByRole('button', { name: '‘긁힘’ 불량 예 추가' }).click();
  const drawer = page.getByRole('dialog');
  const find = drawer.getByLabel('사진 이름으로 찾기');
  const add = drawer.getByRole('button', { name: '추가', exact: true });
  const pick = drawer.getByRole('button', { name: 'part-000.png' });
  await expect(pick.locator('img')).toHaveCSS('object-fit', 'contain');
  await pick.click();
  await expect(add).toBeInViewport({ ratio: 1 });
  await expect(drawer.getByText('선택한 사진 · part-000.png')).toBeVisible();
  await find.fill('검색 결과 없음');
  await expect(add).toBeDisabled();
  await expect(drawer.getByText(/선택한 사진/)).toHaveCount(0);
  await find.fill('part-000');
  await expect(add).toBeDisabled();
  await drawer.getByRole('button', { name: 'part-000.png' }).click();
  await drawer.getByLabel('설명').fill('가운데의 가는 선');
  await drawer.getByRole('button', { name: '추가', exact: true }).click();
  await expect(page.getByText('제2판', { exact: true })).toBeVisible();
  book = await api<Book>(`/projects/${id}/defect-book`);
  const ref = book.classes.find((c) => c.cls === '긁힘')!.references[0]!;
  expect(ref).toMatchObject({ kind: 'defect', caption: '가운데의 가는 선' });
  const image = await call(`/projects/${id}/defect-book/references/${ref.id}`);
  expect(image.status).toBe(200);
  // 화면의 기준 사진이 실제로 그려진다
  const thumb = card.locator('.db-kind.defect img').first();
  await expect(thumb).toBeVisible();
  expect(await thumb.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);

  // 편집하는 동안 다른 담당자가 저장하면: 입력은 남고, 첫 저장은 거절되며, 지금 저장된 내용이 보인다
  await card.getByRole('button', { name: '정의 고치기' }).click();
  await api(
    `/projects/${id}/defect-book/classes/${encodeURIComponent('긁힘')}`,
    { definition: '다른 담당자가 고친 정의', criteria: '', expectedVersion: 2 },
    'PUT',
  );
  await card.getByLabel('정의').fill('늦게 저장한 정의');
  await card.getByRole('button', { name: '저장' }).click();
  await expect(
    card.getByRole('alert').filter({ hasText: '다른 담당자가 정의서를 고쳤습니다' }),
  ).toBeVisible();
  await expect(card.getByLabel('정의')).toHaveValue('늦게 저장한 정의');
  await expect(card.locator('.db-current')).toContainText('다른 담당자가 고친 정의');
  book = await api<Book>(`/projects/${id}/defect-book`);
  expect(book.version).toBe(3);
  expect(book.classes.find((c) => c.cls === '긁힘')!.definition).toBe('다른 담당자가 고친 정의');
  // 저장된 내용을 확인한 뒤 한 번 더 저장하면 그 판 위에 바뀐다
  await card.getByRole('button', { name: '저장' }).click();
  await expect(page.getByText('제4판', { exact: true })).toBeVisible();
  await expect(card).toContainText('늦게 저장한 정의');
  book = await api<Book>(`/projects/${id}/defect-book`);
  expect(book.classes.find((c) => c.cls === '긁힘')!.definition).toBe('늦게 저장한 정의');

  // 기준 사진 삭제
  await page.reload();
  await page.getByRole('button', { name: '‘긁힘’ 불량 예 1번 삭제' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '삭제' }).click();
  await expect(page.getByText('제5판', { exact: true })).toBeVisible();
  book = await api<Book>(`/projects/${id}/defect-book`);
  expect(book.classes.find((c) => c.cls === '긁힘')!.references).toEqual([]);

  // 일치 점수: 아직 두 사람 확인이 없고, 기준은 서버에 저장된다
  await page.getByRole('radio', { name: '일치 점수' }).click({ force: true });
  await expect(page.getByRole('radio', { name: '일치 점수' })).toBeChecked();
  await expect(page.getByText(/아직 독립 표시가 없습니다/)).toBeVisible();
  await expect(page.getByText(/두 사람 확인은 팀으로 사용할 때/)).toBeVisible();
  await page.getByLabel('일치 기준').fill('96');
  await expect(page.getByRole('button', { name: '기준 적용' })).toBeDisabled();
  await page.getByLabel('일치 기준').fill('72');
  await page.getByRole('button', { name: '기준 적용' }).click();
  await expect(page.getByText('일치 기준을 72%로 바꿨습니다.')).toBeVisible();
  await page.getByLabel('일치 기준').fill('70');
  await page.getByRole('button', { name: '기준 적용' }).click();
  await expect(page.getByText('일치 기준을 70%로 바꿨습니다.')).toBeVisible();
  expect((await api<{ threshold: number }>(`/projects/${id}/label-quality`)).threshold).toBe(0.7);

  // 저장은 끝났지만 목록을 다시 받는 동안 다음 값을 입력할 수 있다.
  const field = page.getByLabel('일치 기준');
  const apply = page.getByRole('button', { name: '기준 적용' });
  let resume!: () => void;
  const paused = new Promise<void>((resolve) => {
    resume = resolve;
  });
  let started!: () => void;
  const refreshing = new Promise<void>((resolve) => {
    started = resolve;
  });
  await page.route(
    (u) => u.pathname.endsWith('/label-quality') && u.searchParams.has('days'),
    async (route) => {
      started();
      await paused;
      await route.continue();
    },
    { times: 1 },
  );
  try {
    await field.fill('71');
    await apply.click();
    await refreshing;
    await field.fill('73');
    await expect(apply).toBeDisabled();
  } finally {
    resume();
  }
  await expect(apply).toBeEnabled();
  await expect(field).toHaveValue('73');
  await expect(page.getByText('일치 기준을 71%로 바꿨습니다.')).toHaveCount(0);
  expect((await api<{ threshold: number }>(`/projects/${id}/label-quality`)).threshold).toBe(0.71);
  await apply.click();
  await expect(page.getByText('일치 기준을 73%로 바꿨습니다.')).toBeVisible();
  expect((await api<{ threshold: number }>(`/projects/${id}/label-quality`)).threshold).toBe(0.73);

  // 사람별 작업량: 확인한 사진 6장과 박스 3개
  await page.getByRole('radio', { name: '사람별 작업량' }).click({ force: true });
  await expect(page.getByRole('radio', { name: '사람별 작업량' })).toBeChecked();
  const stats = await api<{ people: { person: string; confirmed: number; labels: number }[] }>(
    `/projects/${id}/label-quality?days=7`,
  );
  const me = stats.people[0]!;
  expect(me).toMatchObject({ confirmed: 6, labels: 3 });
  await expect(page.locator('#main tbody tr').first()).toContainText('6');
  expect(errors).toEqual([]);
});

test('불량 정의서에서 첫 120장 밖의 사진을 찾고 미리 보기가 확인된 원본만 등록한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '기준 사진 검색',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 125 }, (_, i) => ({
      name: `view-${i}.png`,
      path: `${i === 0 ? '양품' : '불량'}/view-${i}.png`,
      buffer: partImage(i + 1, i !== 0),
    })),
  );
  await upload(id, [
    { name: '표면-126.png', path: '불량/표면-126.png', buffer: partImage(126, true) },
  ]);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/data`);
  await openFind(page);
  await page.getByLabel('사진 이름 검색').fill('표면-126');
  await page.getByRole('button', { name: '표면-126.png', exact: true }).click();
  await page.getByRole('button', { name: '선택한 사진 1장의 태그와 촬영 정보 지정' }).click();
  const tag = '검토를 마친 불량 기준 사진';
  await page.getByRole('combobox', { name: '붙일 태그' }).fill(tag);
  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: '적용', exact: true }).click();
  const tagged = page.getByRole('combobox', { name: '태그', exact: true });
  await tagged.selectOption({ label: tag + ' (1)' });
  await expect(tagged).toHaveCSS('text-overflow', 'ellipsis');
  await expect(page.getByText('태그 ' + tag, { exact: true })).toBeVisible();
  await page.goto(`/p/${id}/settings`);
  await page.getByRole('link', { name: '이름표 품질 열기' }).click();
  await page.getByRole('button', { name: '‘불량’ 해당 예 추가' }).click();
  const dialog = page.getByRole('dialog');
  const search = dialog.getByLabel('사진 이름으로 찾기');
  const add = dialog.getByRole('button', { name: '추가', exact: true });
  const pick = dialog.getByRole('button', { name: '표면-126.png' });
  const tags = dialog.getByRole('combobox', { name: '태그', exact: true });
  await tags.selectOption({ label: tag });
  await expect(dialog.getByRole('listbox').getByRole('option')).toHaveCount(1);
  await pick.click();
  const enlarge = dialog.getByRole('button', { name: '선택한 사진 크게 보기' });
  await expect(enlarge).toBeInViewport({ ratio: 1 });
  await dialog.getByLabel('설명').fill('확인 중입니다.');
  await enlarge.click();
  const preview = page.locator('.lightbox');
  await expect(preview).toContainText('표면-126.png');
  await expect(preview.getByRole('button', { name: '100%', exact: true })).toBeEnabled();
  await preview.getByRole('button', { name: '100%', exact: true }).click();
  await page.keyboard.press('Escape');
  await expect(preview).toHaveCount(0);
  await expect(enlarge).toBeFocused();
  await expect(dialog.getByLabel('설명')).toHaveValue('확인 중입니다.');
  await expect(add).toBeEnabled();
  await search.fill('view-');
  await expect(dialog.getByText(/조건에 맞는 사진이 없습니다/)).toBeVisible();
  await expect(add).toBeDisabled();
  await search.clear();
  await pick.click();
  await tags.selectOption({ label: '태그 전체' });
  await expect(add).toBeDisabled();
  await expect(enlarge).toHaveCount(0);
  await search.fill('표면'.normalize('NFD'));
  await expect(pick).toBeEnabled();
  await pick.click();
  await expect(add).toBeInViewport({ ratio: 1 });
  await search.fill('');
  await expect(add).toBeDisabled();
  await expect(dialog.getByRole('listbox').getByRole('option')).toHaveCount(48);
  await expect(dialog).toContainText('1–48 / 126장');
  await expect(dialog.getByRole('listbox').getByRole('option').nth(7)).toBeInViewport({ ratio: 1 });
  await expect(add).toBeInViewport({ ratio: 1 });
  await page.setViewportSize({ width: 1920, height: 1080 });
  await expect(dialog.getByRole('listbox').getByRole('option').nth(15)).toBeInViewport({
    ratio: 1,
  });
  await expect(add).toBeInViewport({ ratio: 1 });
  await page.setViewportSize({ width: 1366, height: 768 });
  const next = dialog.getByRole('button', { name: '다음 사진 목록' });
  await next.click();
  await expect(dialog).toContainText('49–96 / 126장');
  await next.click();
  await expect(dialog).toContainText('97–126 / 126장');
  await expect(next).toBeDisabled();
  await expect(dialog.getByRole('listbox').getByRole('option')).toHaveCount(30);
  await dialog.getByRole('button', { name: '이전 사진 목록' }).click();
  await expect(dialog).toContainText('49–96 / 126장');
  await page.route('**/photos/*/thumbnail*', (route) => route.abort());
  await search.fill('표면-126');
  await expect(dialog.getByText('사진을 열지 못했습니다.')).toBeVisible();
  await expect(pick).toBeDisabled();
  await expect(add).toBeDisabled();
  await page.unroute('**/photos/*/thumbnail*');
  await dialog.getByRole('button', { name: '다시 시도' }).click();
  await pick.click();
  await add.click();
  await expect(page.getByText('제1판', { exact: true })).toBeVisible();
  const book = await api<{
    classes: { references: { sourceName: string; inputVerified: boolean }[] }[];
  }>(`/projects/${id}/defect-book`);
  expect(book.classes.flatMap((c) => c.references)).toMatchObject([
    { sourceName: '표면-126.png', inputVerified: true },
  ]);
});

test('사진 분류의 기준 사진과 일치 점수는 양불이나 박스 겹침으로 표시하지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '색상',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(id, [
    { name: 'a.png', path: '구리색/a.png', buffer: detectionImage(1, false).buffer },
    { name: 'b.png', path: '은색/b.png', buffer: detectionImage(2, true).buffer },
  ]);
  await page.goto(`/p/${id}/data`);
  await expect(page.locator('#main .eyebrow').first()).toHaveText(
    '양품/불량 분류 · 양품 이름표 지정 필요',
  );
  await page.locator('.project-settings-link').click();
  await page.getByRole('link', { name: '이름표 품질 열기' }).click();
  await expect(page.locator('.project-settings-link')).toHaveAttribute('aria-current', 'page');
  const card = page.locator('.db-class', { hasText: '구리색' });
  await expect(card).not.toContainText('불량 예');
  await card.getByRole('button', { name: '‘구리색’ 해당 예 추가' }).click();
  const drawer = page.getByRole('dialog');
  await drawer.getByRole('button', { name: 'a.png' }).click();
  await drawer.getByRole('button', { name: '추가', exact: true }).click();
  await expect(page.getByText('제1판', { exact: true })).toBeVisible();
  await card.getByRole('button', { name: '‘구리색’ 다른 예 추가' }).click();
  await drawer.getByRole('button', { name: 'a.png' }).click();
  await drawer.getByRole('button', { name: '추가', exact: true }).click();
  await expect(drawer.getByText(/반대 예로 등록/)).toBeVisible();
  await drawer.getByRole('button', { name: 'b.png' }).click();
  await expect(drawer.getByText(/반대 예로 등록/)).toHaveCount(0);
  await drawer.getByRole('button', { name: '추가', exact: true }).click();
  await expect(page.getByText('제2판', { exact: true })).toBeVisible();
  await page.getByText('일치 점수', { exact: true }).click();
  await expect(page.getByText(/이름표가 같으면 100%, 다르면 0%/)).toBeVisible();
  await expect(page.locator('#main')).not.toContainText('IoU');
  await expect(page.getByLabel('일치 기준')).not.toBeVisible();
  await page.getByText('평균 점수 막대의 기준선 설정').click();
  await expect(page.getByLabel('일치 기준')).toBeVisible();
  await page.getByText('사람별 작업량', { exact: true }).click();
  await expect(page.getByText(/가져온 사람의 기록이 없으면 제외/)).toBeVisible();
  await expect(page.getByText(/확인자별로 집계할 기록이 없습니다/)).toBeVisible();
});
