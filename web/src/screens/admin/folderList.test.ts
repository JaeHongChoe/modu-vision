import { describe, expect, it } from 'vitest';
import { admin } from '../../messages.admin';
import { folderList, checkReceipt } from './folderList';

const a = { id: '1', name: '검사', input: '/입력', output: null };
const b = {
  id: '2',
  name: '보관',
  input: null,
  output: '/out',
  outputName: '모음',
  issues: { output: '쓰기' },
};
const c = {
  id: '3',
  name: '상단',
  input: '/위',
  output: '/아래',
  issues: { input: '읽기', output: '쓰기' },
};
const d = { id: '4', name: '하단', input: '/다음', output: null };
const rows = [a, b, c, d];

describe('서버 폴더의 처리 안내', () => {
  it('식별자가 사라진 뒤 이름이 겹치면 동명 등록을 하나로 단정하지 않는다', () => {
    const request = { folder: a, removed: true, text: '해제' };
    const other = { ...d, name: a.name.normalize('NFD') };
    expect(checkReceipt(request, [b, c])).toEqual({
      target: undefined,
      matches: true,
      nameReused: false,
      copyReused: false,
    });
    expect(checkReceipt(request, [other])).toEqual({
      target: other,
      matches: false,
      nameReused: true,
      copyReused: false,
    });
    expect(checkReceipt(request, [{ ...b, name: a.name }, other])).toEqual({
      target: undefined,
      matches: false,
      nameReused: true,
      copyReused: false,
    });
    expect(checkReceipt({ ...request, removed: false }, [other])).toEqual({
      target: other,
      matches: false,
      nameReused: true,
      copyReused: false,
    });
    expect(
      checkReceipt({ ...request, removed: false }, [
        { ...a, outputName: null, issues: { input: '읽기' } },
      ]),
    ).toMatchObject({ matches: true });
    expect(checkReceipt({ ...request, removed: false }, [{ ...a, input: d.input }])).toMatchObject({
      matches: false,
    });
  });
  it('복사 표시 이름을 다시 쓴 경우도 찾되 다른 등록 이름과 섞지 않는다', () => {
    const request = { folder: b, removed: true, text: '해제' };
    const other = { ...c, outputName: b.outputName.normalize('NFD') };
    expect(checkReceipt(request, [a, other])).toEqual({
      target: other,
      matches: false,
      nameReused: false,
      copyReused: true,
    });
    const sameName = { ...d, name: b.name };
    expect(checkReceipt(request, [sameName, other])).toEqual({
      target: undefined,
      matches: false,
      nameReused: true,
      copyReused: true,
    });
    const both = { ...other, name: b.name };
    expect(checkReceipt(request, [both])).toEqual({
      target: both,
      matches: false,
      nameReused: true,
      copyReused: true,
    });
    expect(checkReceipt(request, [{ ...a, name: b.outputName }])).toMatchObject({ matches: true });
    const fallback = { ...request, folder: c };
    const manual = { ...b, outputName: c.name + ' · 판정별 복사 폴더' };
    expect(checkReceipt(fallback, [manual])).toMatchObject({
      target: manual,
      matches: false,
      copyReused: true,
    });
  });
  it('영문과 기호로 끝나는 이름도 조사 선택을 남기지 않는다', () => {
    const m = admin.folders;
    for (const name of ['Coil A', '입고#', '변경_']) {
      expect(m.added(name)).toBe(`'${name}' 폴더를 등록했습니다.`);
      expect(m.renamed(name)).toBe(`새 이름은 '${name}'입니다.`);
      expect(m.copyRenamed(name)).toBe(`판정별 복사 폴더의 새 표시 이름은 '${name}'입니다.`);
    }
    const label = '표면'.normalize('NFD');
    expect(m.added(label)).toBe(`'${label}'을 등록했습니다.`);
    expect(m.renamed('검사 1')).toBe("이름을 '검사 1'로 바꿨습니다.");
    expect(m.copyRenamed('보관')).toBe("판정별 복사 폴더 표시 이름을 '보관'으로 바꿨습니다.");
  });
  it('마지막 등록을 해제한 뒤에도 첫 등록을 요구하지 않는다', () => {
    expect(admin.folders.empty).not.toContain('첫 폴더');
    expect(admin.folders.empty).toContain('등록한 폴더가 없습니다');
    expect(admin.folders.unconfigured).not.toBe(admin.folders.empty);
  });
});

describe('서버 폴더 찾기', () => {
  it('끊긴 등록부터 한 번씩 보여 주고 원본은 바꾸지 않는다', () => {
    expect(folderList(rows, '  ')).toEqual({
      rows: [b, c, a, d],
      issueCount: 2,
      hiddenIssues: 0,
      filtered: false,
    });
    expect(rows).toEqual([a, b, c, d]);
  });
  it('경로와 표시 이름, 분리된 한글로도 찾고 검색 밖의 문제를 센다', () => {
    for (const q of [' /OUT ', '모음'.normalize('NFD'), '보관'])
      expect(folderList(rows, q)).toEqual({
        rows: [b],
        issueCount: 2,
        hiddenIssues: 1,
        filtered: true,
      });
    expect(folderList(rows, '다음').rows).toEqual([d]);
    expect(folderList(rows, '없음')).toMatchObject({ rows: [], hiddenIssues: 2 });
  });
  it('이름을 화면에 보이는 대로 찾되 경로는 실제 공백 수로 구별한다', () => {
    const damaged = { ...a, name: '장비  1', input: '/한  칸', issues: { name: '이름 변경' } };
    const clean = { ...d, name: '장비 1'.normalize('NFD'), input: '/한 칸' };
    const hidden = { ...b, name: '장\u200b비 1', outputName: '사본\u200b  1' };
    const labels = [damaged, clean, hidden];
    expect(folderList(labels, '장비 1').rows).toEqual([damaged, hidden, clean]);
    expect(folderList(labels, '사본 1').rows).toEqual([hidden]);
    expect(folderList(labels, '/한 칸').rows).toEqual([clean]);
    expect(folderList(labels, '/한  칸').rows).toEqual([damaged]);
    expect(folderList(labels, '장비 1 · 판정별 복사 폴더').rows).toEqual([]);
    expect(
      folderList([{ ...damaged, output: '/사본' }], '장비 1 · 판정별 복사 폴더').issueCount,
    ).toBe(1);
    expect(
      folderList([{ ...damaged, output: '/사본' }], '장비 1 · 판정별 복사 폴더').rows,
    ).toHaveLength(1);
  });
  it('변형 선택자만 다른 이전 등록도 입력·복사 이름으로 함께 찾는다', () => {
    const marks = ['', '\uFE01', '\uFE0F', '\u{e0100}', '\u180b', '\u180f'];
    const entries = marks.map((m, i) => ({
      ...a,
      id: String(i),
      name: '판재' + m + ' 1',
      output: '/보관' + i,
      outputName: '출하' + m + ' 1',
      issues: { name: '등록 이름이 겹칩니다.', outputName: '표시 이름이 겹칩니다.' },
    }));
    for (const query of ['판재 1', '출하\uFE01 1']) {
      expect(folderList(entries, query)).toEqual({
        rows: entries,
        issueCount: marks.length,
        hiddenIssues: 0,
        filtered: true,
      });
    }
  });
  it('편집 중 이름이 바뀌어도 그 행이 사라지지 않는다', () => {
    expect(folderList(rows, '검사', c.id)).toMatchObject({ rows: [c, a], hiddenIssues: 1 });
  });
});
