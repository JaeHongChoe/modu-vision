import { expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { api } from './site-helpers';
import { line } from '../src/messages.line';

test('라인 호출 예는 새 학습을 운영 모델로 안내하지 않고 지정 및 조회 실패를 구별한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '검사 장비 설정',
    task: 'classification',
  });
  const pattern = /\/models(?:\?.*)?$/;
  let gate = 'empty';
  const latest = 'job_1700000000_121212',
    active = 'job_1700000000_454545';
  await page.route(pattern, (route) => {
    if (gate === 'blocked') return route.fulfill({ status: 507, body: '' });
    const items =
      gate === 'empty'
        ? []
        : [
            { id: latest, displayName: '마지막 학습', createdAt: '2026-12-13' },
            { id: active, displayName: '운영용 분류', createdAt: '2026-12-11' },
          ];
    return route.fulfill({
      json: {
        items,
        activeModelId: gate === 'assigned' ? active : gate === 'orphan' ? 'missing' : null,
      },
    });
  });
  await page.goto('/admin/line-keys?project=' + id);
  await page.getByLabel('라인 키 이름', { exact: true }).fill('검사 장비');
  await page.getByRole('button', { name: '키 발급', exact: true }).click();
  await page.getByRole('button', { name: '복사했습니다. 닫기' }).click();
  const example = page.getByLabel('라인 PC 호출 예 (Python)');
  // 예제는 접혀 있다. 모델 안내는 접힌 곳 밖에 있으므로 카드 전체를 본다.
  const card = page.locator('.card', { has: example });
  await card.locator('summary', { hasText: '예제 프로그램과 호출 규칙 보기' }).click();
  await expect(card).toContainText('학습을 마친 모델이 없');
  await expect(example).toContainText('MODEL = "operating"');
  await expect(example).toContainText('Idempotency-Key');
  await expect(example).toContainText('REQUEST_ID');
  await expect(example).toContainText('LINE_KEY');
  await expect.soft(card).toContainText('같은 부품을 여러 장 찍으면 PART_ID');
  await expect(card).toContainText('응답에서 부품 번호를 대조할 수 없으면 재검');
  await expect.soft(example).toContainText('params["partId"] = part');
  await expect.soft(example).toContainText('d.get("partId") == part');
  await expect(card).toContainText('영문 대소문자, 숫자와 ._:-');
  await expect(card).toContainText('같은 프로젝트의 다른 장비');
  await expect(card).toContainText('장비를 재시작해도');
  await expect(card).toContainText('앞뒤 공백 없이 1~128자');
  await expect(card).toContainText('라인 키 하나당 분당 120회');
  await expect(card).toContainText('HTTP 429');
  await expect(card).toContainText('HTTP 401·403 또는 연결 오류');
  await expect(card).toContainText('라인 키와 서버 주소·인증서를 확인');
  await expect(example).not.toContainText('기다릴 최대 시간');
  const retry = card.getByRole('link', { name: '라인 판정 재전송 (새 탭)' });
  await expect(retry).toHaveAttribute('target', '_blank');
  const opened = page.waitForEvent('popup');
  await retry.click();
  const popup = await opened;
  const title = popup.getByRole('heading', { name: '라인 판정 재전송', exact: true });
  await expect(title).toBeFocused();
  await expect(title).toBeInViewport();
  expect(decodeURIComponent(new URL(popup.url()).hash)).toBe('#라인-판정-재전송');
  await expect(popup.locator('article.help-doc')).toContainText('이미 사용한 요청 키');
  await expect(popup.locator('article.help-doc')).toContainText('라인 키가 달라도');
  await popup.close();
  await expect(example).not.toContainText('MODEL = ""');
  gate = 'trained';
  await page.reload();
  await expect(card).toContainText('운영 모델을 먼저 지정');
  await expect(example).not.toContainText(latest);
  await expect(example).toContainText('MODEL = "operating"');
  await expect(card.getByRole('link', { name: '운영 현황', exact: true })).toHaveAttribute(
    'href',
    '/p/' + id + '/operate',
  );
  gate = 'blocked';
  await page.reload();
  await expect(card).toContainText('운영 모델을 확인하지 못했습니다.');
  await expect(card).toContainText('공간 확보를 요청하십시오');
  await expect(example).not.toContainText(latest);
  await expect(card).not.toContainText('학습을 마친 모델이 없');
  await expect(page.getByText(/공간 확보를 요청하십시오/)).toHaveCount(1);
  gate = 'assigned';
  await card.getByRole('button', { name: /다시/ }).click();
  await expect(example).toContainText('MODEL = "' + active + '"');
  await expect(card).not.toContainText('공간 확보를 요청하십시오');
  await expect(example).not.toContainText(latest);
  await expect(card).toContainText('운영용 분류');
  await expect(card).toContainText('재검');
  gate = 'orphan';
  await page.reload();
  await expect(card).toContainText('운영 모델을 확인하지 못했습니다.');
  await expect(example).toContainText('MODEL = "operating"');
  await expect(example).not.toContainText(latest);
  await expect(card).not.toContainText('공간 확보를 요청하십시오');
});

test('호출 예는 요청 키를 유지하고 기한·사진·모델·응답을 검증한 경우에만 합격을 표시한다', () => {
  // Run the shipped example with in-memory photos and responses. Do not execute page content.
  const code = line.examples.python('https://', 'project', 'job_1700000000_454545');
  const driver = String.raw`
import contextlib, hashlib, io, json, os, sys
from types import SimpleNamespace
from unittest.mock import mock_open, patch

script = sys.stdin.read()
data = b"photo"
headers = []
parts = []
def post(url, **options):
    assert url.startswith("https://") and options["allow_redirects"] is False
    headers.append(options["headers"]["Idempotency-Key"])
    parts.append(options["params"].get("partId"))
    assert options["params"]["timeoutSeconds"] == 5
    if failure == "network":
        raise OSError()
    def read():
        if failure == "json":
            raise ValueError()
        return body
    return SimpleNamespace(status_code=status, json=read)

def call():
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream), patch("builtins.open", mock_open(read_data=data)), \
            patch("time.monotonic", side_effect=[1.0, finish]):
        exec(script, {})
    return stream.getvalue().strip()

sys.modules["requests"] = SimpleNamespace(post=post, RequestException=OSError)
os.environ.pop("PART_ID", None)
os.environ["REQUEST_ID"] = "request-1"
os.environ["LINE_KEY"] = "trial"
normal = dict(project="project", modelId="job_1700000000_454545", decisionId="d",
              verdict="합격", photoHash=hashlib.sha256(data).hexdigest(), source="api", name="photo.jpg")
results = []
for failure, status, finish, body in [
    ("", 200, 2.0, normal), ("", 200, 2.0, dict(normal, verdict="불합격")),
    ("", 200, 2.0, dict(normal, verdict="재검")), ("", 200, 2.0, dict(normal, verdict="unknown")),
    ("", 200, 6.0, normal), ("", 507, 2.0, normal), ("network", 200, 2.0, normal),
    ("json", 200, 2.0, normal), ("", 200, 2.0, []), ("", 200, 2.0, dict(normal, project="other")),
    ("", 200, 2.0, dict(normal, modelId="old")), ("", 200, 2.0, dict(normal, decisionId=None)),
    ("", 200, 2.0, dict(normal, photoHash="other")), ("", 200, 2.0, dict(normal, modelId="")),
    ("", 200, 2.0, dict(normal, source="other")), ("", 200, 2.0, dict(normal, name="other.jpg")),
    # No part number was sent: a pass that names one is not for this request, a reject still is.
    ("", 200, 2.0, dict(normal, partId="다른 부품")), ("", 200, 2.0, dict(normal, partId=None)),
    ("", 200, 2.0, dict(normal, partId="다른 부품", verdict="불합격")),
]:
    results.append(call())
assert headers == ["request-1"] * len(results)
del os.environ["REQUEST_ID"]
results.append(call())
assert len(headers) == len(results)-1
assert parts == [None] * len(headers)
os.environ["REQUEST_ID"] = "request-2"
part = "부품 " + "1" * 125
os.environ["PART_ID"] = part
# The server names the part it stored for the request key, with or without a sampling policy
# (fieldAssignment). A pass is used only when that is the part that was sent.
reported = dict(normal, approximatePart=False, partId=part, fieldAssignment=None)
changed = dict(firstVerdict="합격", firstReasons=["OK"], changedAt="2026-12-18T00:00:00+00:00")
part_results = []
for body in [
    reported, dict(reported, fieldAssignment=dict(group=part, approximate=False)),
    # A resend after a person rejected the part, after that reject was taken back, and after a pass by hand.
    dict(reported, verdict="불합격", reasons=["operator_decision"], changedAfterFirstReply=changed),
    dict(reported, verdict="재검", reasons=["REVIEW"], changedAfterFirstReply=changed),
    dict(reported, reasons=["operator_decision"], changedAfterFirstReply=changed),
    # A reject or a review is used even when the part cannot be compared; a pass never is.
    dict(normal, verdict="불합격"), dict(reported, verdict="불합격", partId="다른 부품"),
    dict(reported, verdict="재검", partId=None),
    normal, dict(reported, partId=None), dict(reported, partId="다른 부품"), dict(reported, partId=part + " "),
    dict(reported, partId=[part]), dict(reported, partId=True),
    dict(normal, approximatePart=False, fieldAssignment=dict(group=part, approximate=False)), [],
]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        part_results.append(call())
    if len(part_results) <= 2:
        assert not err.getvalue()
    else:
        assert "응답에서 부품 번호를 대조할 수 없습니다." in err.getvalue()
        assert "결정 기록" in err.getvalue() and "사진 해시" in err.getvalue()
        assert part not in err.getvalue() and "trial" not in err.getvalue()
assert parts[-len(part_results):] == [part] * len(part_results)
assert headers[-len(part_results):] == ["request-2"] * len(part_results)
requests_sent = len(parts)
body = reported
for invalid in ["", " ", part + "1", "번호 ", " 번호", "번호\n1", "번호\t1"]:
    os.environ["PART_ID"] = invalid
    part_results.append(call())
assert len(parts) == requests_sent
os.environ.pop("PART_ID")
body = normal
for invalid in ["", "사진", "bad key", "key ", "\tkey", "part\none", "9" * 129, "key/1"]:
    os.environ["REQUEST_ID"] = invalid
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert call() == "재검"
    assert "REQUEST_ID" in err.getvalue()
assert len(parts) == requests_sent
for valid in ["A", "Qz09._:-", "9" * 128]:
    os.environ["REQUEST_ID"] = valid
    assert call() == "합격"
    assert headers[-1] == valid
assert len(parts) == requests_sent + 3
for status, code, advice in [
    (409, "redesignation_confirmation_required", "새 요청 키"),
    (409, "model_not_designated", "운영 모델과 결정 기록"),
    (409, "idempotency_conflict", "이전 요청과 다릅니다"),
    (503, "decision_pending", "같은 요청 키"),
    (429, "rate_limit", "라인 키 하나당"),
]:
    body = dict(code=code)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert call() == "재검"
    assert advice in err.getvalue() and "trial" not in err.getvalue()
assert len(parts) == requests_sent + 8
for failure, status in [("json", 401), ("json", 403), ("network", 200)]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert call() == "재검"
    message = err.getvalue()
    assert "라인 키와 서버 주소·인증서를 확인하십시오." in message and "trial" not in message
    assert (str(status) in message and "회수" in message) if status != 200 else "결정 기록" in message
assert len(parts) == requests_sent + 11
del os.environ["LINE_KEY"]
err = io.StringIO()
with contextlib.redirect_stderr(err):
    assert call() == "재검"
assert "LINE_KEY" in err.getvalue() and len(parts) == requests_sent + 11
print(json.dumps([results, part_results]))
`;
  const result = execFileSync(
    (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
    ['-c', driver],
    {
      input: code,
      encoding: 'utf8',
    },
  );
  const [original, withPart] = JSON.parse(result);
  expect(original).toEqual([
    '합격',
    '불합격',
    ...Array(14).fill('재검'),
    '재검',
    '합격',
    '불합격',
    '재검',
  ]);
  expect(withPart).toEqual([
    '합격',
    '합격',
    '불합격',
    '재검',
    '합격',
    '불합격',
    '불합격',
    ...Array(16).fill('재검'),
  ]);
});

test('라인 키의 설정과 회수는 간격을 두고 호출 예 전체를 펼치거나 따로 선택할 수 있다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const { id } = await api<{ id: string }>('/projects', {
    name: '설비 연동 예',
    task: 'classification',
  });
  await page.goto('/admin/line-keys?project=' + id);
  await page.getByLabel('라인 키 이름', { exact: true }).fill('검사 설비');
  await page.getByRole('button', { name: '키 발급', exact: true }).click();
  await page.getByRole('button', { name: '복사했습니다. 닫기' }).click();
  const row = page.getByRole('row').filter({ hasText: '검사 설비' });
  const settings = row.getByRole('button', { name: '키 설정', exact: true });
  const revoke = row.getByRole('button', { name: '회수', exact: true });
  await expect(settings).toBeVisible();
  await expect(revoke).toBeVisible();
  const a = await settings.boundingBox();
  const b = await revoke.boundingBox();
  expect(a && b && Math.max(b.x - a.x - a.width, b.y - a.y - a.height)).toBeGreaterThanOrEqual(8);
  const code = page.getByLabel('라인 PC 호출 예 (Python)');
  const card = page.locator('.card', { has: code });
  await card.locator('summary', { hasText: '예제 프로그램과 호출 규칙 보기' }).click();
  await expect(card).toContainText('학습을 마친 모델이 없');
  const all = card.getByRole('button', { name: '전체 코드 보기' });
  await expect(all).toHaveAttribute('aria-expanded', 'false');
  await expect(all).toHaveAttribute('aria-controls', (await code.getAttribute('id')) as string);
  await expect.poll(() => code.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(true);
  await all.click();
  const fold = card.getByRole('button', { name: '코드 접기' });
  await expect(fold).toHaveAttribute('aria-expanded', 'true');
  await expect.poll(() => code.evaluate((el) => el.scrollHeight === el.clientHeight)).toBe(true);
  await fold.click();
  await expect(all).toHaveAttribute('aria-expanded', 'false');
  await card.getByRole('button', { name: '코드 전체 선택' }).click();
  const picked = await page.evaluate(() => window.getSelection()?.toString());
  expect(picked).toBe(await code.textContent());
  expect(picked).toMatch(/^import os\n[\s\S]+print\(verdict\)$/);
  expect(picked).not.toContain('검사 설비');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
