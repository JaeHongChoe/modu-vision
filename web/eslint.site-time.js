import { readFileSync } from 'node:fs';
import { URL } from 'node:url';

/**
 * 현장 시간대의 지킴이 (design-time-basis 5.3). 사람이 읽는 시각은 src/domain/siteTime.ts만 만든다.
 * 다른 곳에서 브라우저의 시계로 날짜와 시각을 읽거나 쓰면 알린다. 기간(초), 숫자, UTC 계산은 알리지 않는다.
 * 아직 고치지 않은 곳은 docs/rebuild/site-time-exceptions.json에 파일, 함수, 까닭을 하나씩 적는다.
 * 서버 쪽은 backend/tests/test_site_time_guard.py가 같은 목록으로 본다. 목록에 남은 옛 항목은
 * src/domain/siteTimeGuard.test.ts가 알린다.
 */
export const exceptions = JSON.parse(
  readFileSync(new URL('../docs/rebuild/site-time-exceptions.json', import.meta.url), 'utf8'),
).exceptions.filter((entry) => entry.file.startsWith('web/src/'));

/** 시계를 다루는 두 파일 */
export const shared = ['src/domain/clock.ts', 'src/domain/siteTime.ts'];

const LOCAL_CLOCK = new Set([
  ...['Hours', 'Minutes', 'Seconds', 'Date', 'Month', 'FullYear'].flatMap((part) => [
    'get' + part,
    'set' + part,
  ]),
  'getDay',
  'getTimezoneOffset',
  'toDateString',
  'toTimeString',
  'toLocaleDateString',
  'toLocaleTimeString',
]);
const DATE_OPTIONS = new Set([
  ...['timeZone', 'timeStyle', 'dateStyle', 'hour', 'minute', 'second'],
  ...['weekday', 'day', 'month', 'year', 'hour12', 'hourCycle'],
]);

const isNewDate = (node) =>
  node?.type === 'NewExpression' &&
  node.callee.type === 'Identifier' &&
  node.callee.name === 'Date';
const nameOf = (key) => (key?.type === 'Identifier' ? key.name : key?.value);

/** 이 자리를 감싸는 이름 있는 함수와 클래스: "RunView.fileName", "Http.timeZone". 없으면 "<module>" */
function functionAt(node) {
  const names = [];
  for (let at = node; at.parent; at = at.parent) {
    const parent = at.parent;
    const isFunction = /^(ArrowFunction|Function)Expression$/.test(at.type);
    if (at.type === 'FunctionDeclaration' || at.type === 'ClassDeclaration')
      names.unshift(at.id?.name ?? 'default');
    else if (at.type === 'ObjectExpression' && parent.type === 'VariableDeclarator')
      names.unshift(nameOf(parent.id));
    else if (isFunction && parent.type === 'VariableDeclarator') names.unshift(nameOf(parent.id));
    else if (isFunction && /^(MethodDefinition|Property)$/.test(parent.type))
      names.unshift(String(nameOf(parent.key)));
    else if (at.type === 'PropertyDefinition') names.unshift(String(nameOf(at.key)));
  }
  return names.join('.') || '<module>';
}

export const rule = {
  meta: {
    type: 'problem',
    schema: [{ type: 'array', items: { type: 'object' } }],
    messages: {
      clock:
        '{{what}}: 브라우저의 시계를 읽습니다. domain/format이나 domain/siteTime의 함수를 쓰십시오. ({{where}})',
    },
  },
  create(context) {
    const file = 'web/' + context.filename.replaceAll('\\', '/').replace(/^.*?\/?(?=src\/)/, '');
    const allowed = new Set(
      (context.options[0] ?? exceptions)
        .filter((entry) => entry.file === file && !('code' in entry))
        .map((entry) => entry.function),
    );
    const report = (node, what) => {
      const where = functionAt(node);
      if (!allowed.has(where)) context.report({ node, messageId: 'clock', data: { what, where } });
    };
    return {
      CallExpression(node) {
        if (node.callee.type !== 'MemberExpression') return;
        const name = nameOf(node.callee.property);
        if (LOCAL_CLOCK.has(name)) report(node, name);
        else if (
          name === 'toLocaleString' &&
          (isNewDate(node.callee.object) ||
            node.arguments.some(
              (arg) =>
                arg.type === 'ObjectExpression' &&
                arg.properties.some((p) => DATE_OPTIONS.has(nameOf(p.key))),
            ))
        )
          report(node, 'toLocaleString');
      },
      MemberExpression(node) {
        if (nameOf(node.object) === 'Intl' && nameOf(node.property) === 'DateTimeFormat')
          report(node, 'Intl.DateTimeFormat');
      },
      NewExpression(node) {
        if (!isNewDate(node)) return;
        if (node.arguments.length > 1) report(node, 'new Date(y, m, …)');
        const [only] = node.arguments;
        // new Date(day + 'T08:00:00'): 오프셋이 없는 글자는 브라우저의 시각으로 읽힌다.
        const tail = only?.type === 'BinaryExpression' ? only.right : only;
        const text =
          tail?.type === 'TemplateLiteral' ? tail.quasis.at(-1).value.cooked : tail?.value;
        if (typeof text === 'string' && /T\d\d:\d\d(:\d\d(\.\d+)?)?$/.test(text))
          report(node, "new Date('…T00:00')");
      },
    };
  },
};

export default {
  files: ['src/**/*.{ts,tsx}'],
  ignores: ['src/**/*.test.{ts,tsx}', 'src/**/*.test-d.ts', ...shared],
  plugins: { 'site-time': { rules: { clock: rule } } },
  rules: { 'site-time/clock': 'error' },
};
