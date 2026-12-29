import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { AccelerationView } from '../../api/acceleration';
import { install as I } from '../../messages.install';
import { AccelerationInstall } from './AccelerationInstall';

const base = {
  modelId: 'm1',
  task: 'classification',
  operating: true,
  supported: true,
  evaluationPhotos: 10,
  referenceRuntime: 'cpu',
  referenceDevice: { kind: 'cpu' },
  runtimes: [],
} as unknown as AccelerationView;

const cpuView: AccelerationView = {
  ...base,
  inspection: {
    device: 'cpu',
    reason: 'runtime_missing',
    message: 'GPU용 ONNX Runtime이 설치되지 않아 검사 판정은 CPU에서 실행합니다.',
    fix: '설치 폴더에서 deploy/install-runtime gpu를 실행하십시오.',
  },
  install: [
    {
      id: 'tensorrt',
      installed: false,
      licence: 'NVIDIA TensorRT 소프트웨어 사용권 계약',
      licenceUrl: 'https://docs.nvidia.com/deeplearning/tensorrt/latest/reference/sla.html',
      acceptanceRequired: true,
      commands: [],
      blockedReason: 'gpu_inspection_required',
    },
    {
      id: 'openvino',
      installed: false,
      licence: 'ONNX Runtime MIT, Intel OpenVINO Apache-2.0',
      licenceUrl: 'https://github.com/intel/onnxruntime/blob/main/LICENSE',
      acceptanceRequired: false,
      commands: [
        'cd /opt/modu-vision',
        'deploy/install-runtime openvino',
        'deploy/teamctl restart',
      ],
    },
  ],
};

describe('가속 실행 프로그램 설치 안내', () => {
  it('실행 중 CPU로 바뀐 시각과 운영 화면의 안내를 보입니다', () => {
    const message = 'GPU 대신 CPU에서 판정하여 검사가 느려질 수 있습니다.';
    const view = {
      ...base,
      inspection: { device: 'cpu', since: '2026-12-29T13:14:00+09:00', message },
    };
    const html = renderToStaticMarkup(<AccelerationInstall view={view} canManage />);
    expect(html).toContain('검사 판정 장치 · CPU');
    expect(html).toContain('부터 ' + message);
    expect(html).not.toContain('서버 시작 시 확인');
  });

  it('CPU로 판정하는 까닭과 조치, 빠진 프로그램의 사용 조건과 설치 명령을 보여 줍니다', () => {
    const html = renderToStaticMarkup(<AccelerationInstall view={cpuView} canManage />);
    expect(html).toContain('검사 판정 장치 · CPU');
    expect(html).toContain('GPU용 ONNX Runtime이 설치되지 않아');
    expect(html).toContain('deploy/install-runtime gpu');
    expect(html).toContain('href="https://github.com/intel/onnxruntime/blob/main/LICENSE"');
    expect(html).toContain('deploy/install-runtime openvino\ndeploy/teamctl restart');
    // GPU 판정이 아니면 TensorRT 설치 명령 대신 먼저 할 일을 알린다.
    expect(html).toContain(I.runtimes.blocked.gpu_inspection_required);
    expect(html).not.toContain('deploy/install-runtime tensorrt');
  });

  it('동의가 필요한 프로그램은 동의 절차를 알리고, 담당자가 아니면 명령을 숨깁니다', () => {
    const view: AccelerationView = {
      ...cpuView,
      inspection: { device: 'cuda:0', reason: 'gpu', message: '검사 판정은 GPU 0에서 실행합니다.' },
      install: [
        {
          ...cpuView.install![0]!,
          blockedReason: null,
          commands: [
            'cd /opt/modu-vision',
            'deploy/install-runtime tensorrt',
            'deploy/teamctl restart',
          ],
        },
      ],
    };
    const manager = renderToStaticMarkup(<AccelerationInstall view={view} canManage />);
    expect(manager).toContain('검사 판정 장치 · GPU');
    expect(manager).toContain(I.runtimes.acceptance);
    expect(manager).toContain('deploy/install-runtime tensorrt');
    const viewer = renderToStaticMarkup(<AccelerationInstall view={view} canManage={false} />);
    expect(viewer).not.toContain('deploy/install-runtime tensorrt');
    expect(viewer).toContain(I.runtimes.manageOnly);
  });

  it('설치된 프로그램은 명령 없이 설치됨으로 표시합니다', () => {
    const view: AccelerationView = {
      ...cpuView,
      install: [{ ...cpuView.install![1]!, installed: true, commands: [] }],
    };
    const html = renderToStaticMarkup(<AccelerationInstall view={view} canManage />);
    expect(html).toContain(I.runtimes.installed);
    expect(html).not.toContain('code-block');
  });
});
