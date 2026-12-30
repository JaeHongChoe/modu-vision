import type { ServerCertificate } from './api/generated';

/** 관리 요약: 서버 인증서가 곧 만료되거나 만료되었을 때의 안내. 알림의 문장(server_certificate.py)과 같게 둔다. */
export const certificate = {
  title: ({ state, daysLeft, endsOn }: ServerCertificate): string | null => {
    if (state === 'unreadable') return '서버 인증서의 만료일을 읽을 수 없습니다.';
    if (state === 'ended') return `서버 인증서가 만료되었습니다(${endsOn}).`;
    if (state !== 'ending') return null;
    return `서버 인증서가 ${daysLeft ? `${daysLeft}일 뒤` : '오늘'} 만료됩니다(${endsOn}).`;
  },
  body: (state: ServerCertificate['state']) =>
    state === 'unreadable'
      ? '서버에서 인증서 파일을 확인하십시오. 만료가 가까워져도 알리지 못합니다.'
      : '서버에서 새 인증서로 바꾸고 서비스를 다시 시작하십시오. 자체 서명 인증서를 쓰면 PC마다 새 인증서를 신뢰하도록 다시 설치해야 합니다.',
  failed: '서버 인증서의 만료일을 확인하지 못했습니다.',
  help: '바꾸는 순서 보기',
};
