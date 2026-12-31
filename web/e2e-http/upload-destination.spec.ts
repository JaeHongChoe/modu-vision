import { expect, test, type Page } from '@playwright/test';
import { api, detectionImage, upload } from './site-helpers';

async function drop(page: Page, label: string) {
  await page.locator(`[id="bin-l:${label}"]`).evaluate(
    (el, images) => {
      const dt = new DataTransfer();
      images.forEach((data, i) => {
        const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
        dt.items.add(new File([bytes], i + '.png', { type: 'image/png', lastModified: 1 }));
      });
      el.dispatchEvent(
        new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }),
      );
    },
    Array.from({ length: 27 }, (_, i) => detectionImage(10 + i, true).buffer.toString('base64')),
  );
}

for (const keep of [true, false]) {
  test(`연결이 끊긴 뒤 다른 이름표에 놓으면 남은 사진은 ${keep ? '앞선' : '새'} 이름표를 골라야 보낸다`, async ({
    page,
  }) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: '이름표 확인 ' + Date.now(),
      task: 'classification',
      variant: 'goodbad',
    });
    await upload(id, [
      { name: 'a.png', path: '양품/a.png', buffer: detectionImage(1, false).buffer },
      { name: 'b.png', path: '불량/b.png', buffer: detectionImage(2, true).buffer },
    ]);
    const read = async () => {
      const photos = await api<{ items: { name: string; label: string }[] }>(
        '/projects/' + id + '/photos?limit=100',
      );
      return photos.items.filter((p) => /^\d+\.png$/.test(p.name));
    };
    await page.goto('/p/' + id + '/data');
    let offline = false;
    let sent = 0;
    await page.route(new RegExp('/projects/' + id + '/(imports|jobs)'), async (route) => {
      if (offline) return route.abort('connectionreset');
      if (!route.request().url().includes('/imports?') || ++sent > 1) return route.continue();
      await route.fetch();
      offline = true;
      await route.abort('connectionreset');
    });
    await drop(page, '양품');
    await expect(page.getByText('저장 여부를 확인할 파일 27개')).toBeVisible();
    await expect.poll(async () => (await read()).length).toBe(25);
    offline = false;
    await drop(page, '불량');
    const panel = page.locator('.upload.warn');
    await expect(panel).toContainText('‘양품’으로 이미 저장한 25장은 그대로 남습니다.');
    await expect(panel).toContainText('‘양품’으로 올리던 사진 2장이 남아 있습니다.');
    expect(sent).toBe(1);
    if (keep && process.env.MV_CAPTURE_DIR)
      for (const [width, height] of [
        [1366, 768],
        [1920, 1080],
      ] as const) {
        await page.setViewportSize({ width, height });
        await page.screenshot({
          path: `${process.env.MV_CAPTURE_DIR}/photos-interrupted-upload-question-${width}-light.png`,
          animations: 'disabled',
        });
      }
    const name = keep ? '‘양품’으로 이어서 보내기' : '앞선 전송을 그만두고 ‘불량’으로 2장 보내기';
    await panel.getByRole('button', { name }).click();
    await expect.poll(async () => (await read()).length).toBe(27);
    await expect(panel).toHaveCount(0);
    const stored = await read();
    expect(stored).toHaveLength(27);
    for (const p of stored) expect(p.label).toBe(keep || parseInt(p.name) < 25 ? '양품' : '불량');
  });
}
