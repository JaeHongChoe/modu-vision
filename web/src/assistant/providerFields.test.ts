import { describe, expect, it } from 'vitest';
import { createFakeAssistant } from './fake';
import { providerProblem, toolsLine, keyProblem } from './ProviderFields';
import { assistantLocal as L } from '../messages.assistantLocal';

const base = { provider: 'local' as const, local_ca: null };

describe('사내 설치 모델 입력 검사', () => {
  it('외부 공급자에서는 사내 설치 모델의 칸을 검사하지 않는다', () => {
    expect(providerProblem({ ...base, provider: 'openai', local_url: 'x', local_model: '' })).toBe(
      null,
    );
  });
  it('주소와 모델 이름이 모두 있어야 한다', () => {
    expect(providerProblem({ ...base, local_url: '', local_model: 'm' })).toBe(L.required);
    expect(providerProblem({ ...base, local_url: 'http://a:8000/v1', local_model: ' ' })).toBe(
      L.required,
    );
  });
  it('http·https 주소만, 사용자 정보·물음표·#은 받지 않는다', () => {
    for (const url of [
      'ftp://a/v1',
      'a:8000/v1',
      'http://u:p@a/v1',
      'http://a/v1?x=1',
      'http://a/v1#x',
      'http://a /v1',
    ])
      expect(providerProblem({ ...base, local_url: url, local_model: 'm' })).toBe(L.urlInvalid);
    for (const url of ['http://model-server:8000/v1', 'https://[::1]:8443/v1', 'HTTP://a'])
      expect(providerProblem({ ...base, local_url: url, local_model: 'qwen2.5:7b' })).toBe(null);
  });
  it('포트의 양 끝과 보이지 않는 문자, 주소 길이와 경로를 구분한다', async () => {
    const saved = await createFakeAssistant({ provider: 'local' }).getSettings();
    const address = new URL(saved.local_url!);
    const root = address.protocol + '//' + address.hostname;
    const reason = (suffix: string) =>
      providerProblem({ ...base, local_url: root + suffix, local_model: 'm' });
    for (const part of [':0', ':000', ':65536', ':', ':vv'])
      expect(reason(part + '/v1')).toContain('포트');
    for (const part of [':1', ':65535']) expect(reason(part + '/현장')).toBeNull();
    for (const part of ['\x07', '\u200b', '\u202e', '\u007f'])
      expect(reason('/v' + part + '1')).toContain('보이지 않는');
    expect(reason('/./a')).toContain('경로');
    expect(reason('/a/..')).toContain('경로');
    expect(reason('/.well-known')).toBeNull();
    expect(reason('/' + '가'.repeat(299 - root.length))).toBeNull();
    expect(reason('/' + '가'.repeat(300 - root.length))).toContain('300자');
  });
  it('도우미의 응답을 읽지 못하면 답변과 형식 두 가지를 확인하게 한다', () => {
    expect(L.errors.assistant_local_format).toContain('답변');
    expect(L.errors.assistant_local_format).toContain('형식');
  });
  it('모델 이름은 서버와 같은 글자만 받는다', () => {
    expect(
      providerProblem({
        ...base,
        local_url: 'http://a/v1',
        local_model: 'Qwen/Qwen2.5-7B-Instruct',
      }),
    ).toBe(null);
    expect(providerProblem({ ...base, local_url: 'http://a/v1', local_model: '모델 이름' })).toBe(
      L.modelInvalid,
    );
  });
  it('도우미 키에 앞뒤 공백이나 전송할 수 없는 문자가 있으면 저장하지 않는다', () => {
    for (const local of [true, false]) {
      for (const value of [
        ' ',
        ' x',
        'x ',
        'a\rb',
        'a\nb',
        'a\tb',
        'a\u0000b',
        'a\u007fb',
        'a\u200bb',
        '일',
      ]) {
        expect(keyProblem(value, local)).toContain('앞뒤 공백');
      }
      for (const value of ['', 'x', 'A9_-.+/=', 'a'.repeat(4096)])
        expect(keyProblem(value, local)).toBeNull();
    }
    expect(keyProblem('a'.repeat(4097), true)).toContain('4,096자');
  });
  it('인증서는 https 주소에서만 쓴다', () => {
    const ca = '-----BEGIN CERTIFICATE-----\nMII\n-----END CERTIFICATE-----';
    expect(
      providerProblem({ ...base, local_url: 'http://a/v1', local_model: 'm', local_ca: ca }),
    ).toBe(L.caHttp);
    expect(
      providerProblem({ ...base, local_url: 'https://a/v1', local_model: 'm', local_ca: ca }),
    ).toBe(null);
  });
  it('인증서가 너무 길거나 PEM이 아닌 경우 입력을 확인하게 한다', async () => {
    const data = await createFakeAssistant({ provider: 'local' }).getSettings();
    const reason = (local_ca: string) =>
      providerProblem({ ...data, local_url: data.local_url!.replace('http:', 'https:'), local_ca });
    const sample = '-----BEGIN CERTIFICATE-----\nMII\n-----END CERTIFICATE-----';
    expect(reason(sample)).toBeNull();
    expect(reason(sample + '\n' + sample)).toBeNull();
    expect(reason(sample.replace('MII', '한글'))).toContain('PEM');
    expect(reason(sample.replace('MII', 'a\u200b'))).toContain('PEM');
    expect(reason(sample.replace('MII', 'a\x00'))).toContain('PEM');
    expect(reason(sample + '\n-----BEGIN PRIVATE KEY-----')).toContain('개인 키');
    const long = '#' + 'x'.repeat(65534 - sample.length) + '\n' + sample;
    expect(reason(long)).toBeNull();
    expect(reason('#' + long)).toContain('65,536');
  });
  it('도구 호출 상태 문장', () => {
    expect(toolsLine(true)).toBe(L.toolsYes);
    expect(toolsLine(false)).toBe(L.toolsNo);
    expect(toolsLine(null)).toBe(L.toolsUnknown);
  });
});
