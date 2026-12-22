import { describe, expect, it } from 'vitest';
import { emptyTimeline, foldEvents, type FilesItem } from './timeline';
import { announcements } from './announce';
import { attachmentIssue, planAttachment, singlePhoto } from './attachmentPlan';
import { uploadForm } from './http';
import { MAX_FILE_BYTES } from '../domain/uploadPlan';
import type { ServerEvent, UploadInput } from './types';

const file = (name: string, size = 18) => {
  const f = new File(['표본'], name.split('/').at(-1)!);
  Object.defineProperties(f, { webkitRelativePath: { value: name }, size: { value: size } });
  return f;
};
const a = file('자료/원본/한 장.png'),
  b = file('자료/둘.jpg');
const labels = [
  '자료/이름표/한 장.txt',
  '자료/classes.txt',
  '자료/사진.json',
  '자료/둘.xml',
  '자료/data.yaml',
  '자료/data.yml',
].map((v) => file(v));
const make = (purpose: UploadInput['purpose'], files: File[]) => {
  const plan = planAttachment(files, purpose, 'goodbad');
  return { plan, form: uploadForm({ purpose, files: plan.batches.flat() }) };
};

describe('도우미 작업 도중의 파일 용도', () => {
  it('사진 판정과 축 정렬은 한 장을 file로 보내며 두 장이면 전송하지 않는다', () => {
    for (const purpose of ['predict', 'crop'] as const) {
      expect(singlePhoto(purpose)).toBe(true);
      const { plan, form } = make(purpose, [a]);
      expect(attachmentIssue(plan, purpose)).toBeNull();
      expect(Array.from(form.keys())).toEqual(['file']);
      expect((form.get('file') as File).name).toBe('한 장.png');
      expect(attachmentIssue(planAttachment([a, b], purpose, 'location'), purpose)).toContain(
        '한 장',
      );
      expect(() => make(purpose, [a, b])).toThrow();
    }
  });
  it('묶음 검사는 파일 이름만 보내며 빠진 사진이 있거나 두 번에 걸쳐야 하면 시작하지 않는다', () => {
    const { plan, form } = make('inspect_uploaded', [a, b]);
    expect(attachmentIssue(plan, 'inspect_uploaded')).toBeNull();
    expect(Array.from(form.keys())).toEqual(['files', 'files']);
    expect(form.getAll('files').map((f) => (f as File).name)).toEqual(['한 장.png', '둘.jpg']);
    for (const files of [
      [a, file('큰사진.png', MAX_FILE_BYTES + 1)],
      [a, file('.지난번/둘.jpg')],
      [a, file('추가.raw')],
      Array.from({ length: 501 }, (_, i) => file(i + '.jpg')),
    ]) {
      expect(
        attachmentIssue(planAttachment(files, 'inspect_uploaded', 'goodbad'), 'inspect_uploaded'),
      ).toBeTruthy();
    }
  });
  it('이름표를 가져올 때 파일 순서와 상대경로를 그대로 보존하고 숨김·지원하지 않는 파일은 따로 알린다', () => {
    const files = [labels[0]!, a, b, ...labels.slice(1)];
    const { plan, form } = make('import_labels', [
      ...files,
      file('자료/.숨김/하나.xml'),
      file('자료/기타.yaml'),
      file('자료/기타.pdf'),
    ]);
    expect(plan).toMatchObject({ photos: 2, files: 8 });
    expect(plan.skipped).toHaveLength(3);
    expect(form.getAll('relativePaths')).toEqual(files.map((f) => f.webkitRelativePath));
    expect(form.getAll('files').map((f) => (f as File).name)).toEqual(files.map((f) => f.name));
    expect(
      attachmentIssue(planAttachment(labels, 'import_labels', 'location'), 'import_labels'),
    ).toContain('사진');
    expect(
      attachmentIssue(planAttachment([a, ...labels], 'import_labels', 'location'), 'import_labels'),
    ).toBeNull();
  });
  it('이름표 묶음의 일부만 보내거나 중복 경로를 덮어쓰지 않는다', () => {
    for (const files of [
      [a, a],
      [a, file('클래스.json', MAX_FILE_BYTES + 1)],
      Array.from({ length: 501 }, (_, i) => file(i + '.png')),
      Array.from({ length: 5 }, (_, i) => file(i + '.png', MAX_FILE_BYTES)),
    ]) {
      expect(
        attachmentIssue(planAttachment(files, 'import_labels', 'location'), 'import_labels'),
      ).toBeTruthy();
    }
  });
  it('알 수 없는 요청이나 식별자 누락 시 학습 사진으로 간주하지 않는다', () => {
    for (const fields of [
      { purpose: 'unknown', requestId: 'i' },
      { requestId: 'i' },
      { purpose: 'predict' },
    ]) {
      const t = foldEvents(emptyTimeline(), [
        { type: 'files', text: '', ...fields } as ServerEvent,
      ]);
      expect((t.items[0] as FilesItem).purpose).toBeNull();
      expect(announcements({}, t).messages.join(' ')).toContain('도우미 멈추기');
    }
  });
  it('요청 알림에서도 용도와 첨부 결과를 구별한다', () => {
    for (const [purpose, word] of [
      ['import_photos', '프로젝트에 넣을'],
      ['inspect_uploaded', '묶음 검사'],
      ['predict', '판정할 사진'],
      ['crop', '축 정렬'],
      ['import_labels', '이름표'],
    ] as const) {
      const t = foldEvents(emptyTimeline(), [{ type: 'files', text: '', requestId: 'i', purpose }]);
      const initial = announcements({}, t);
      expect(initial.messages.join(' ')).toContain(word);
      const done = foldEvents(t, [{ type: 'attached', text: '', count: 1 }]);
      expect(announcements(initial.next, done).messages.join(' ')).toContain(
        purpose === 'import_labels' ? '이름표' : '사진',
      );
    }
  });
});
