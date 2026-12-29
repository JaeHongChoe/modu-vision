/**
 * 모든 사진에 같은 답을 내는 모델: 그런 회차뿐이라 학습이 실패로 끝났을 때와, 모델 비교표에 그런 모델이 있을 때의 문장.
 * 용어는 messages.ts 첫머리의 용어집을 따른다.
 */
import { num } from './domain/num';

/** 없는 파일을 두고 읽는 사람이 할 일. 시작 전 안내와 배운 것이 없는 학습의 할 일이 같은 말을 쓴다 (S484). */
const askForFile = {
  member: '먼저 관리자에게 이 파일의 설치를 요청하십시오.',
  admin: '먼저 배포 안내서에 따라 이 파일을 설치하십시오.',
};

export const rounds = {
  /**
   * 사전 학습 파일 없이 시작하는 분류 학습. 학습 단계 수는 서버(backend/api/v2/scratch_recipe.py)가 정한다.
   * 근거: docs/rebuild/small-project-without-pretrained-2026-12-24.md 2~4절, 11절.
   */
  scratch: {
    title: '사전 학습 파일 없이 처음부터 학습합니다',
    /** 후보 시험에서 직접 지정한 후보 가운데 그런 후보가 있을 때 */
    candidates: '사전 학습 파일 없이 처음부터 학습하는 후보가 있습니다',
    cause: {
      file_missing: (model: string) => `이 서버에는 ‘${model}’ 모델의 사전 학습 파일이 없습니다.`,
      environment_missing: (model: string) =>
        `이 서버에는 ‘${model}’ 모델의 학습 환경이 설치되어 있지 않습니다.`,
      server_disabled: () => '이 서버는 사전 학습 가중치를 쓰지 않도록 설정되어 있습니다.',
      disabled: () => '사전 학습 가중치를 쓰지 않도록 선택했습니다.',
    },
    result:
      '이렇게 만든 모델은 사진을 늘려도 자동 합격이 열리지 않으며, 모델이 양품으로 본 사진은 모두 사람이 확인해야 합니다.',
    /** 파일을 설치해도 자동 합격은 열리지 않는 학습: 합격 기준은 빠른 분류에서만 정한다 (S478) */
    resultAnyway:
      '이 모델은 사전 학습 파일이 있어도 자동 합격이 열리지 않으며, 모델이 양품으로 본 사진은 모두 사람이 확인해야 합니다.',
    ask: {
      file_missing: askForFile,
      environment_missing: {
        member: '먼저 관리자에게 이 모델의 학습 환경 설치를 요청하십시오.',
        admin: '먼저 배포 안내서에 따라 이 모델의 학습 환경을 설치하십시오.',
      },
      server_disabled: {
        member: '먼저 관리자에게 서버의 사전 학습 설정 확인을 요청하십시오.',
        admin: '먼저 배포 안내서에 따라 서버의 사전 학습 설정을 확인하십시오.',
      },
      disabled: {
        member: '파일이 있는 서버에서는 사전 학습 가중치를 켜고 학습하십시오.',
        admin: '파일이 있는 서버에서는 사전 학습 가중치를 켜고 학습하십시오.',
      },
    },
    /** 학습 강도를 고르지 않는 까닭 */
    strength: (rounds: number) =>
      `이 학습은 짧으면 모델 없이 끝날 수 있으므로 학습 강도를 고르지 않습니다. 사진 수에 맞춰 최대 ${num(rounds)}회차까지 한 번 학습합니다.`,
    again: (rounds: number) =>
      `다시 학습 · 모델 1개를 최대 ${num(rounds)}회차까지 학습합니다. 이전 고급 학습 조건을 자동으로 불러오지 않습니다.`,
    start: '새 학습 시작',
    /** 고급 학습에서 직접 넣은 회차가 짧을 때 */
    shortTitle: '학습이 짧습니다',
    short: (epochs: number, needed: number) =>
      `사전 학습 파일 없이 ${num(epochs)}회차만 학습하면 모델 없이 끝날 수 있습니다. 최대 회차를 ${num(needed)} 이상으로 정하거나 비워 두십시오.`,
  },
  /**
   * 끝까지 돌았지만 배운 것이 없는 학습 (code nothing_learned). 서버(backend/engine/training_rounds.py)가 원인과
   * 할 일을 이어 한 줄로 보낸다. 원인은 여기와 같고, 할 일은 사전 학습 파일을 썼는지에 따라 서버가 고른다.
   */
  failure: {
    reason:
      '학습하지 못했습니다. 검증 사진에서 양품과 불량을 가려내지 못해 보관할 모델이 없습니다.',
    /** 서버가 할 일을 보내지 않았을 때 */
    next: '이름표를 확인하고 양품과 불량의 차이가 분명한 사진을 늘려 다시 학습하십시오.',
    /** 파일 없이 시작한 학습의 할 일 앞부분. 서버는 관리자가 아닌 사람의 문장을 보내고, 관리자에게는 화면이 바꾼다 */
    fromNothing: {
      member: `이 학습은 사전 학습 파일 없이 진행했습니다. ${askForFile.member} 관리자는 ‘고급 학습’의 모델 목록에서 설치 상태를 확인할 수 있습니다.`,
      admin: `이 학습은 사전 학습 파일 없이 진행했습니다. ${askForFile.admin} ‘고급 학습’의 모델 목록에서 설치 상태를 확인할 수 있습니다.`,
    },
    /** 할 일이 이 화면을 가리키면 첫 모델이 없어도 그 입구를 보인다 */
    place: '고급 학습',
  },
  /** 첫 모델이 없는 프로젝트에서 위의 실패 문장이 가리키는 곳으로 가는 입구 */
  installed: {
    title: '사전 학습 파일 설치 상태',
    lead: '‘고급’의 모델 목록에서 모델마다 서버에 필요한 파일이 있는지 확인할 수 있습니다.',
    /** 모델 목록의 한 줄 */
    file: {
      yes: '사전 학습 파일: 있음',
      no: '사전 학습 파일: 없음',
      unused: '사전 학습 파일을 쓰지 않는 모델',
    },
  },
  compare: {
    order: '놓친 불량이 적은 순서이고, 같으면 과검출, 재검이 적은 순서입니다.',
    criterionOrder:
      '저장한 판정 기준에서 놓친 불량이 적은 순서입니다. 같으면 과검출, 재검이 적은 순서입니다.',
    lastPlace: '양품을 모두 불량으로 본 모델은 놓친 불량이 적어도 맨 아래에 둡니다.',
    everyGood: (goods: number) =>
      goods === 1 ? '양품 1장을 불량으로 봄' : `양품 ${num(goods)}장을 모두 불량으로 봄`,
    fewestRejects: '동률 중 과검출 최소',
    reviewMostly: (name: string, review: number, total: number) =>
      `‘${name}’ 모델은 비교한 ${num(total)}장 중 ${num(review)}장을 재검으로 보냈습니다.`,
    reviewAdvice: '놓친 불량 수와 함께 사람이 확인해야 하는 장수도 살펴보십시오.',
  },
} as const;
