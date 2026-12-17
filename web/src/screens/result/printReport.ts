/**
 * 서버가 만든 보고서 HTML을 새 창에 띄우고 인쇄 창을 연다. 창은 누른 순간 먼저 열어 두어야
 * 내려받기를 기다리는 동안 팝업 차단에 걸리지 않는다. 보고서에는 스크립트가 없으므로 이 창에서 print()를 부른다.
 */
export function openBlankWindow(): Window | null {
  try {
    return window.open('', '_blank');
  } catch {
    return null;
  }
}

export function showForPrint(win: Window, blob: Blob, print = true): void {
  const html = blob.type.startsWith('text/html') ? blob : new Blob([blob], { type: 'text/html' });
  const url = URL.createObjectURL(html);
  win.location.replace(url);
  let tries = 0;
  const timer = window.setInterval(() => {
    tries += 1;
    let ready: boolean;
    try {
      ready = win.location.href === url && win.document.readyState === 'complete';
    } catch {
      ready = false;
    }
    if (!ready && tries < 100 && !win.closed) return;
    window.clearInterval(timer);
    if (ready && print) {
      try {
        // 저장 창과 인쇄 대기열에서도 같은 제목의 문서를 구별할 수 있게 한다.
        const number = win.document.querySelector('.doc-id dd')?.textContent;
        if (number && /^RPT-[A-F0-9]{10}$/.test(number)) win.document.title += ' · ' + number;
        win.focus();
        win.print();
      } catch {
        /* 인쇄 창을 열 수 없으면 사용자가 보고서 창에서 직접 인쇄한다 */
      }
    }
    // 창에 그려진 뒤에는 주소가 필요 없다. 다시 읽기를 위해 잠시 둔다.
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  }, 100);
}
