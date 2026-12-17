import { expect, type Page } from '@playwright/test';
import { rawIdentifiersIn } from '../src/domain/rawIds';

/**
 * 화면에 보이는 글자에 내부 모델·학습 엔진 식별자가 없는지 본다. 닫힌 접힘(관리자의 지원 문의용 정보)은
 * 화면 글자가 아니라 들어가지 않는다. 라인 연동 호출 예처럼 주소에 모델 번호가 들어가야 하는 코드 블록은 뺀다.
 */
export async function expectNoRawIds(page: Page, where: string) {
  const text = await page.evaluate(() => {
    let all = document.body.innerText;
    for (const block of document.querySelectorAll<HTMLElement>('pre')) {
      all = all.replace(block.innerText, '');
    }
    return all;
  });
  expect(rawIdentifiersIn(text), where).toEqual([]);
}
