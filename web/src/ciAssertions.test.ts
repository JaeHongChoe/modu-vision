import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import ts from 'typescript';
import { expect, it } from 'vitest';

// 실패 문장에는 비교한 두 값이 이름 없이 나온다. 쿠키는 이름이나 만료 시각만,
// 비밀번호와 키는 비교 결과만 단언한다. 줄을 나눈 expect도 한 식으로 읽는다.
function exposed(text: string) {
  const source = ts.createSourceFile('spec.ts', text, ts.ScriptTarget.Latest, true);
  const lines: number[] = [];
  const field = /password|비밀번호|API 키|키 \(선택\)|\bpass\b|\bkey\(/i;
  const secret = /(?:password|token|secret|csrf|cookie|cookies|apiKey|temporary)\b/i;
  const fields = new Set<string>();
  const values = new Set<string>();
  function isField(target: ts.Expression) {
    return fields.has(target.getText()) || field.test(target.getText());
  }
  function sensitive(expr: ts.Expression): boolean {
    const arg = expr.getText(source);
    if (
      ts.isAwaitExpression(expr) ||
      ts.isParenthesizedExpression(expr) ||
      ts.isNonNullExpression(expr)
    )
      return sensitive(expr.expression);
    if (ts.isIdentifier(expr)) return values.has(arg) || secret.test(arg);
    if (ts.isPropertyAccessExpression(expr)) {
      if (['name', 'expires', 'length'].includes(expr.name.text)) return false;
      if (expr.name.text === 'value') return sensitive(expr.expression);
      return secret.test(expr.name.text);
    }
    if (ts.isElementAccessExpression(expr)) return sensitive(expr.expression);
    if (ts.isArrayLiteralExpression(expr)) return expr.elements.some(sensitive);
    if (!ts.isCallExpression(expr)) return false;
    if (ts.isIdentifier(expr.expression))
      return /^(token|password|secret)$/.test(expr.expression.text);
    if (ts.isPropertyAccessExpression(expr.expression)) {
      const target = expr.expression.expression;
      const method = expr.expression.name.text;
      if (method === 'cookies' || method === 'token') return true;
      if (method === 'map' && sensitive(target)) {
        const fn = expr.arguments[0];
        if (!fn || !ts.isArrowFunction(fn) || !ts.isPropertyAccessExpression(fn.body)) return true;
        return !['name', 'expires'].includes(fn.body.name.text);
      }
      if (method === 'inputValue') return isField(target);
      if (['find', 'filter', 'at', 'slice'].includes(method)) return sensitive(target);
      if (method === 'stringify') return expr.arguments.some(sensitive);
    }
    return false;
  }
  function visit(node: ts.Node) {
    if (ts.isVariableDeclaration(node) && node.initializer && ts.isIdentifier(node.name)) {
      const init = node.initializer;
      if (field.test(init.getText()) && /getByLabel|getByRole|locator/.test(init.getText()))
        fields.add(node.name.text);
      if (sensitive(init)) values.add(node.name.text);
    }
    if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
      const receiver = node.expression.expression;
      const method = node.expression.name.text;
      if (method === 'push' && node.arguments.some(sensitive)) values.add(receiver.getText());
      const call =
        ts.isPropertyAccessExpression(receiver) && receiver.name.text === 'not'
          ? receiver.expression
          : receiver;
      if (ts.isCallExpression(call) && call.expression.getText() === 'expect') {
        const arg = call.arguments[0];
        if (arg) {
          const locator =
            ts.isIdentifier(arg) &&
            fields.has(arg.text) &&
            /^(toBeVisible|toBeFocused|toHaveAttribute|toBeEmpty|toHaveCount)$/.test(method);
          if (
            (!locator && sensitive(arg)) ||
            (method === 'toHaveValue' && isField(arg)) ||
            node.arguments.some(sensitive)
          )
            lines.push(source.getLineAndCharacterOfPosition(call.getStart()).line + 1);
        }
      }
    }
    ts.forEachChild(node, visit);
  }
  visit(source);
  return lines;
}

it('공개 브라우저 시험에서 쿠키와 로그인 비밀을 단언 결과에 내보내지 않는다', () => {
  const sample = [
    'const kept = await context.cookies();',
    'expect(kept).toHaveLength(2);',
    'expect((await context.cookies())[0].value).toBeDefined();',
    'expect(reply.csrf_token).toBeTruthy();',
    'expect(page.getByLabel("새 비밀번호")).not.toHaveValue("");',
    'expect(content).not.toContain(password);',
    'expect(cookie.name).toBe("session");',
    'expect(password === other).toBe(false);',
    'expect(kept.map(c => c.name)).toEqual([]);',
    'expect(kept.map(c => c.value)).toEqual([]);',
    'expect(content.includes(token())).toBe(false);',
  ].join('\n');
  expect(exposed(sample)).toEqual([2, 3, 4, 5, 6, 10]);
  const found: string[] = [];
  for (const folder of ['e2e', 'e2e-http', 'e2e-team', 'e2e-assistant', 'e2e-windows']) {
    const root = resolve(import.meta.dirname, '..', folder);
    for (const file of readdirSync(root, { recursive: true, encoding: 'utf8' })) {
      if (!file.endsWith('.ts')) continue;
      for (const line of exposed(readFileSync(join(root, file), 'utf8')))
        found.push(folder + '/' + file + ':' + line);
    }
  }
  expect(found).toEqual([]);
}, 30000);
