// Runs a command and passes on what it prints without what identifies a session. The logs of the hosted lanes are
// public, and Playwright writes the request headers into the message of a failed request and the typed text into the
// message of a failed fill.
//
//   node scripts/ci/redact.mjs [--file junit.xml ...] npx playwright test ...
//
// --file names a report the command writes, which holds the same messages and is uploaded: it is rewritten the same way
// when the command has ended.
// Blanked, whatever the command prints them for: the rest of a line after cookie, set-cookie, authorization,
// x-vision-token or a csrf token (x-csrf-token, csrf_token, csrfToken); any cookie of the product (__Host-mv-...);
// bearer tokens; the quoted text of a field named value (a cookie printed as an object, on one line or on several); the
// rest of a line from value="..." (an input printed with its attributes); the rest of a line from the text of fill(...),
// type(...) or pressSequentially(...); and the value of every variable named in SECRETS, wherever it stands.
// The exit code is the command's own, or 1 when a report could not be rewritten.
import { spawn } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { StringDecoder } from "node:string_decoder";
import { pathToFileURL } from "node:url";

const SECRETS = [
  "MV_TEAM_TEST_PASSWORD",
  "MV_E2E_PASSWORD",
  "MV_ADMIN_PASSWORD",
];
const GONE = "[removed]";
const HEADERS =
  /\b((?:set-)?cookie|(?:proxy-)?authorization|(?:x-)?csrf[-_]?token|x-vision-token)((?:\\*["'`])?\s*[:=,]\s*)\S.*?(?=\]\]>|$)/i;
// The closing quote carries as many backslashes as the opening one; a quote inside the text carries more. Without a
// closing quote (a line cut short) the rest of the line goes.
const FIELD =
  /\bvalue(\\*["'`])?(\s*:\s*)(\\*)(["'`])(?:(?!(?<!\\)\3\4|\]\]>).)*(?:\3\4)?/g;
// Playwright writes an attribute with the quotes inside it as they are and cuts a long element: its end is not certain.
const ATTRIBUTE = /\bvalue=\\*["'`].*?(?=\]\]>|$)/;
// A line of a JUnit report that has to stay whole. Quotes inside the text are &quot; there.
const PROPERTY = /^(\s*<property\b.*?\bvalue=")[^"]*/;
const TYPED = /\b(fill|type|pressSequentially)\((?=.*["'`]).*?(?=\]\]>|$)/;

export function redact(line, secrets = []) {
  let out = line;
  for (const secret of secrets) out = out.replaceAll(secret, GONE);
  return out
    .replace(HEADERS, `$1$2${GONE}`)
    .replace(/(__Host-mv-[\w-]*)=[^;\s"']+/g, `$1=${GONE}`)
    .replace(/\b(Bearer\s+)[\w.~+/=-]+/gi, `$1${GONE}`)
    .replace(FIELD, `value$1$2$3$4${GONE}$3$4`)
    .replace(...(PROPERTY.test(out) ? [PROPERTY, `$1${GONE}`] : [ATTRIBUTE, `value=${GONE}`]))
    .replace(TYPED, `$1(${GONE})`);
}

/** Whole lines only: a value cut in two by the pipe would pass unseen. */
function through(source, target, secrets) {
  const decoder = new StringDecoder("utf8");
  let rest = "";
  source.on("data", (chunk) => {
    const lines = (rest + decoder.write(chunk)).split("\n");
    rest = lines.pop();
    for (const line of lines) target.write(redact(line, secrets) + "\n");
  });
  source.on("end", () => {
    rest += decoder.end();
    if (rest) target.write(redact(rest, secrets) + "\n");
  });
}

if (
  process.argv[1] &&
  import.meta.url === pathToFileURL(process.argv[1]).href
) {
  const words = process.argv.slice(2);
  const reports = [];
  while (words[0] === "--file") reports.push(words.splice(0, 2)[1]);
  const [command, ...args] = words;
  if (!command) {
    console.error(
      "usage: node redact.mjs [--file REPORT ...] COMMAND [ARGUMENT...]",
    );
    process.exit(2);
  }
  const secrets = SECRETS.map((name) => process.env[name]).filter(
    (value) => value,
  );
  const stdio = ['inherit', 'pipe', 'pipe'];
  // npx is a .cmd file on Windows, which only a shell starts. wsl.exe takes an option in quotes for a command.
  const quoted = (part) => (/^[\w./:\\=-]+$/.test(part) ? part : `"${part}"`);
  const child =
    process.platform === 'win32'
      ? spawn([command, ...args.map(quoted)].join(' '), { shell: true, stdio })
      : spawn(command, args, { stdio });
  through(child.stdout, process.stdout, secrets);
  through(child.stderr, process.stderr, secrets);
  child.on("error", (error) => {
    console.error(redact(String(error), secrets));
    process.exitCode = 127;
  });
  child.on("close", (code) => {
    process.exitCode = code ?? 1;
    for (const report of reports)
      try {
        if (!existsSync(report)) continue;
        const lines = readFileSync(report, "utf8").split("\n");
        writeFileSync(
          report,
          lines.map((line) => redact(line, secrets)).join("\n"),
        );
      } catch (error) {
        console.error(
          redact(`the report ${report} was not rewritten: ${error}`, secrets),
        );
        process.exitCode ||= 1;
      }
  });
}
