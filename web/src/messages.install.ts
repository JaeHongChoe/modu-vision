/**
 * 설치·실행 환경 안내: 검사 판정 장치, 선택 실행 프로그램(TensorRT·OpenVINO) 설치 방법, 사전학습 파일의 출처와 받는 절차.
 * 어조는 합니다체. 명령은 서버 관리자가 서버에서 그대로 실행하는 문장이며 번역하지 않는다.
 */

export const install = {
  device: {
    title: '검사 판정 장치',
    gpu: 'GPU',
    cpu: 'CPU',
    checked: (when: string) => `서버 시작 시 확인 ${when}`,
    fixLabel: '조치',
  },

  runtimes: {
    title: '가속 실행 프로그램 설치',
    lead: '가속 실행 프로그램은 제품에 포함되어 있지 않습니다. 서버 관리자가 아래 명령으로 공식 배포처에서 받아 설치하며, 설치 도구가 사용 조건을 먼저 보여 줍니다.',
    installed: '설치됨',
    missing: '설치되지 않음',
    licence: '사용 조건',
    acceptance:
      '설치 도구가 사용 조건을 보여 주고 동의를 받습니다. 동의한 사람과 시각은 데이터 폴더의 설치 기록에 남습니다.',
    commandsLabel: (name: string) => `${name} 설치 명령`,
    commandsNote:
      '서버에서 제품을 설치한 계정으로 실행하십시오. 설치가 끝나면 서비스를 다시 시작해야 이 화면에 나타납니다. 인터넷이 없는 서버는 다른 컴퓨터에서 받은 파일 폴더를 --wheels 폴더로 지정합니다.',
    manageOnly: '설치 명령은 프로젝트 담당자에게 표시됩니다.',
    blocked: {
      gpu_inspection_required:
        '검사 판정이 GPU에서 실행되고 있지 않아 TensorRT를 쓸 수 없습니다. 사용하려면 서버 관리자가 서버 설정에서 검사 전용 GPU를 지정하고 서비스를 다시 시작해야 합니다.',
      gpu_inspection_active:
        'GPU 판정과 OpenVINO를 같은 환경에서 사용할 수 없습니다. GPU 판정을 유지하려면 TensorRT를 검토하십시오.',
      gpu_runtime_installed:
        '현재 판정은 CPU에서 실행하지만 서버에는 GPU 실행 환경이 설치되어 있습니다. OpenVINO를 쓰려면 서버 관리자가 검사 장치를 CPU로 고정하고 먼저 CPU 실행 환경으로 바꿔야 합니다.',
    } as Record<string, string>,
  },

  pretrained: {
    source: '공식 배포처',
    sourcePage: '배포 안내',
    licence: '사용 조건',
    stepsTitle: '파일을 받아 등록하는 방법',
    steps: [
      '아래 명령으로 공식 배포처에서 파일을 받습니다. 제품은 파일을 자동으로 받지 않습니다.',
      'SHA-256 값이 이 화면의 값과 같은지 확인합니다. 다르면 등록하지 마십시오.',
      '배포 안내와 사용 조건을 읽고, 이 화면에서 파일을 올린 뒤 확인 내용을 적어 승인합니다.',
    ],
    commandsLabel: (name: string) => `${name} 받기와 확인 명령`,
    received: '파일을 모두 받았습니다. 확인 내용을 적어 승인하면 등록이 끝납니다.',
  },
};
