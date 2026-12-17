import type {
  AlertMailState,
  FailedMail,
  FailedMailList,
  MailAttempt,
  MailServer,
} from './generated';

/**
 * 메일 알림: 운영 알림(검사 입력 중지, 백업, 저장 공간, 운영 모델 지정 해제, 변화 감지)을 메일로도 받는다.
 * 메일 중계 서버는 설치 관리자가 서비스 환경에 정하고, 프로젝트마다 받을 주소만 화면에서 정한다.
 * 서버 계약: backend/api/v2/alert_mail.py. 재시도와 다시 넣기 규칙은 웹훅의 운영 알림과 같다.
 */

/** 서버 선언 타입(생성). 중계 서버 요약에는 계정 이름·암호·파일 경로가 없다. */
export type { AlertMailState, FailedMail, FailedMailList, MailAttempt, MailServer };
export type MailSecurity = NonNullable<MailServer['security']>;
export type MailAlertType = FailedMail['type'];

type DeliveryState = AlertMailState & { queueRevision?: string };
export interface AlertMailApi {
  /** 담당자 이상. 중계 서버 요약, 받을 주소, 대기 건수, 최근 시도(최대 20건), 10회 실패한 알림 */
  getAlertMail(projectId: string): Promise<DeliveryState>;
  /** 담당자 이상. 빈 목록이면 메일 알림을 끈다. 주소 형식이 틀리면 ApiError('invalid_recipient') */
  setAlertMail(
    projectId: string,
    recipients: string[],
    revision?: string,
    queueRevision?: string,
  ): Promise<DeliveryState>;
  /** 담당자 이상. 시험 메일 한 통을 한 번만 보낸다. 받을 주소가 없으면 ApiError('mail_disabled') */
  testAlertMail(projectId: string, revision?: string): Promise<{ deliveryId: number }>;
  /** 읽기 권한. 운영 현황의 메일 전송 실패·재전송 대기·중계 설정 상태 */
  failedAlertMail(projectId: string): Promise<FailedMailList>;
  /** 서버 관리자. 같은 전송 번호로 다시 보낸다 */
  retryAlertMail(projectId: string, deliveryId: number): Promise<void>;
}
