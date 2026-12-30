import { expect, test, type Page } from '@playwright/test';
import { measure } from './measure';

/** 실제 브라우저에서 목록을 받은 직후 마지막 요소를 교체한다. 글꼴 질의와 응답은 그대로 둔다. */
function replaceAfterList(page: Page, times: number) {
  const context = page.context();
  const open = context.newCDPSession.bind(context);
  let lists = 0;
  context.newCDPSession = async (target) => {
    const session = await open(target);
    const send = session.send.bind(session);
    session.send = async (method, params) => {
      const result = await send(method, params);
      if (method === 'DOM.querySelectorAll' && ++lists <= times) {
        await page.evaluate(() => {
          const next = document.createElement('button');
          next.textContent = '새 단추';
          next.style.cssText = 'position:fixed;left:-50px';
          document.querySelector('button')!.replaceWith(next);
        });
      }
      return result;
    };
    return session;
  };
  return () => lists;
}

const content = '<h1>제목</h1><button>처음 단추</button>';

test('요소를 교체하면 글과 단추와 글꼴을 모두 다시 잰다', async ({ page }) => {
  await page.setContent(content);
  const lists = replaceAfterList(page, 1);
  const seen = await measure(page, '교체 시험', 'button');
  expect(lists()).toBe(2);
  expect(seen.texts.map((item) => item.key)).toEqual(['1#제목', '1#새 단추']);
  expect(seen.outside).toEqual(['새 단추']);
  expect(Object.keys(seen.fonts).length).toBeGreaterThan(0);
  expect(seen).toEqual(await measure(page, '대조', 'button'));
});

test('매번 요소를 교체하면 세 번 만에 화면 이름과 횟수를 알린다', async ({ page }) => {
  await page.setContent(content);
  const lists = replaceAfterList(page, Infinity);
  await expect(measure(page, '계속 교체', 'button')).rejects.toThrow('계속 교체 화면을 3회');
  expect(lists()).toBe(3);
});
