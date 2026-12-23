import { setSiteZone } from './domain/siteTime';

// 화면은 서버의 응답에서 현장 시간대를 듣는다. 응답이 없는 단위 시험은 여기서 정한다.
setSiteZone('Asia/Seoul');
