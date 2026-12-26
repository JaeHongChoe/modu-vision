import type { LabelImportOptions, LabelPreview } from '../../api';
import { Button } from '../../components/Button';
import { chooseKind, kindChoice, visibleSpelling, type MappingRow } from '../../domain/exchange';
import { exchange as M } from '../../messages.site';
import { labelIo as O } from '../../messages.labelio';
import { FileRows } from './FileRows';

/** 이름표 가져오기 미리보기의 부분들. 상태와 요청은 LabelExchange가 갖는다. */

type Policy = NonNullable<LabelImportOptions['duplicatePolicy']>;

function Files({ text, files }: { text: string; files: string[] }) {
  if (!files.length) return null;
  return (
    <details className="exchange-warn" open={files.length <= 5}>
      <summary>{text}</summary>
      <FileRows key={files.length} files={files} />
    </details>
  );
}

/** 이 프로그램에서 내보낸 이름표: 어떻게 짝을 찾았고 무엇이 빠지는지 */
export function PairingNote({ preview: p }: { preview: LabelPreview }) {
  const paired = Object.values(p.pairedBy ?? {}).some(Boolean);
  const changed = p.changedPhotos ?? [];
  const ambiguous = p.ambiguousPhotos ?? [];
  if (!paired && !changed.length && !ambiguous.length) return null;
  return (
    <div className="exchange-paired">
      {paired && <p>{O.paired(p.pairedBy ?? {})}</p>}
      <Files text={O.changedPhotos(changed.length)} files={changed} />
      <Files text={O.ambiguousPhotos(ambiguous.length)} files={ambiguous} />
    </div>
  );
}

/** 읽을 수 없는 YOLO 줄: 파일과 줄을 모두 보이고, 빼고 계속할지 그만둘지 사람이 고른다. */
export function FaultyLines({
  preview: p,
  leftOut,
  busy,
  onLeaveOut,
  onStop,
}: {
  preview: LabelPreview;
  leftOut: boolean;
  busy: boolean;
  onLeaveOut: () => void;
  onStop: () => void;
}) {
  const lines = p.faultyLines ?? [];
  const total = p.faultyTotal ?? 0;
  if (!total) return null;
  const files = p.faultyFiles ?? 0;
  const list = (
    <>
      <ul className="exchange-faulty-lines small">
        {lines.map((row, i) => (
          <li key={i}>
            {O.faultyLine(row.file, row.line, O.faultyReason[row.reason] ?? row.reason)}
          </li>
        ))}
      </ul>
      {total > lines.length && <p className="small">{O.faultyFirst(lines.length, total)}</p>}
    </>
  );
  if (leftOut)
    return (
      <details className="exchange-warn">
        <summary>{O.faultyLeft(files)}</summary>
        {list}
      </details>
    );
  return (
    <div role="alert" className="exchange-nomatch">
      <p>
        <b>{O.faultyTitle(total, files)}</b>
      </p>
      {list}
      <div className="row">
        <Button variant="primary" disabled={busy} onClick={onLeaveOut}>
          {O.leaveOut(files)}
        </Button>
        <Button disabled={busy} onClick={onStop}>
          {O.stop}
        </Button>
      </div>
    </div>
  );
}

/** 프로젝트에 이미 있는 사진: 몇 장이고 무엇이 바뀌는지, 어떻게 할지 */
export function ExistingPhotos({
  preview: p,
  policy,
  replace,
  replaceConfirmed,
  changed,
  busy,
  onPolicy,
  onReplace,
  onReplaceConfirmed,
}: {
  preview: LabelPreview;
  policy: Policy;
  replace: boolean;
  replaceConfirmed: boolean;
  /** 설정이 미리보기와 다르다: 지금 수를 말하지 않는다 */
  changed: boolean;
  busy: boolean;
  onPolicy: (policy: Policy) => void;
  onReplace: (on: boolean) => void;
  onReplaceConfirmed: (on: boolean) => void;
}) {
  const existing = p.existingPhotos ?? 0;
  const repeated = p.repeatedPhotos ?? [];
  if (!existing && !p.duplicatePhotos.length) return null;
  const confirmed = p.keptConfirmed ?? [];
  const unconfirmed = p.keptUnconfirmed ?? [];
  const replaced = p.replacedPhotos ?? [];
  const cleared = p.clearedPhotos ?? [];
  const closed = Object.entries(p.protectedPhotos ?? {});
  const labels = { attach: O.attach, skip: O.skip, add: O.add };
  const attach = policy === 'attach';
  return (
    <fieldset className="exchange-empty">
      <legend className="flabel">{O.existingTitle}</legend>
      <p>
        <strong>{O.existing(existing)}</strong>
      </p>
      <p className="small">{O.sameRule}</p>
      {(['attach', 'skip', 'add'] as const).map((choice) => (
        <label className="radio-line" key={choice}>
          <input
            type="radio"
            name="label-duplicates"
            checked={policy === choice}
            disabled={busy}
            onChange={() => onPolicy(choice)}
          />{' '}
          {labels[choice]}
        </label>
      ))}
      {policy === 'add' && <p className="small">{M.duplicateRisk}</p>}
      {!changed && policy === 'skip' && (
        <p>
          <strong>
            {p.eligiblePhotos
              ? M.duplicatePlan(p.eligiblePhotos, p.duplicatePhotos.length)
              : M.duplicateNone}
          </strong>
        </p>
      )}
      {!changed && attach && (
        <p>
          <strong>
            {p.eligiblePhotos ? O.plan(p.attachedPhotos ?? 0, p.newPhotos ?? 0) : O.nothing}
          </strong>
        </p>
      )}
      {!changed && attach && confirmed.length + unconfirmed.length > 0 && (
        <>
          <p>{O.kept(confirmed.length, unconfirmed.length)}</p>
          <Kept text={O.keptConfirmed(confirmed.length)} files={confirmed} />
          <Kept text={O.keptUnconfirmed(unconfirmed.length)} files={unconfirmed} />
        </>
      )}
      {!changed && attach && replaced.length > 0 && (
        <Files text={O.replaced(replaced.length, p.replacedConfirmed ?? 0)} files={replaced} />
      )}
      {!changed && attach && <Files text={O.cleared(cleared.length)} files={cleared} />}
      {attach && (replace || confirmed.length + unconfirmed.length > 0) && (
        <>
          <label className="check">
            <input
              type="checkbox"
              checked={replace}
              disabled={busy}
              onChange={(e) => onReplace(e.target.checked)}
            />
            {O.replace}
          </label>
          {replace && (
            <>
              <p className="small">{O.replaceHelp}</p>
              <label className="check">
                <input
                  type="checkbox"
                  checked={replaceConfirmed}
                  disabled={busy}
                  onChange={(e) => onReplaceConfirmed(e.target.checked)}
                />
                {O.replaceConfirmed}
              </label>
            </>
          )}
        </>
      )}
      {!changed && attach && (
        <Files
          text={O.protectedPhotos(closed.length)}
          files={closed.map(([name, why]) => `${name} — ${O.protectedReason[why] ?? why}`)}
        />
      )}
      {!changed && policy !== 'add' && <Kept text={O.repeated(repeated.length)} files={repeated} />}
    </fieldset>
  );
}

function Kept({ text, files }: { text: string; files: string[] }) {
  if (!files.length) return null;
  return (
    <details className="exchange-warn">
      <summary>{text}</summary>
      <FileRows key={files.length} files={files} />
    </details>
  );
}

/** 표시가 없는 사진이 몇 장이고 어떻게 되는지. 다른 도구의 빈 기록은 아래 확인란이 다룬다. */
export function PhotosWithoutMarks({
  preview: p,
  reviewed,
}: {
  preview: LabelPreview;
  reviewed: boolean;
}) {
  const total = p.photosWithoutMarks ?? 0;
  const restored = p.confirmedEmpty?.length ?? 0;
  const pending = p.emptyRecords?.length ?? 0;
  const unopened = p.unconfirmedEmpty?.length ?? 0;
  const waiting = p.sourceUnconfirmed?.length ?? 0;
  if (!total && !waiting) return null;
  const rest = total - restored - pending - unopened;
  return (
    <div className="exchange-without">
      {total > 0 && <p>{O.withoutMarks(total)}</p>}
      {restored > 0 && (
        <p>{reviewed ? O.confirmedEmptyKept(restored) : O.confirmedEmptyDropped(restored)}</p>
      )}
      {unopened > 0 && <p>{O.unconfirmedEmpty(unopened)}</p>}
      {rest > 0 && <p>{O.otherEmpty(rest)}</p>}
      {waiting > 0 && <p>{O.sourceUnconfirmed(waiting)}</p>}
    </div>
  );
}

/** 프로젝트에 없는 이름 하나: 새 종류인지, 있는 종류와 같은지 */
export function KindChoice({
  name,
  row,
  kinds,
  busy,
  onChange,
}: {
  /** 파일에 적힌 그대로의 이름. 빈칸을 바꿔 보이는 철자가 아니다 */
  name: string;
  row: MappingRow;
  kinds: string[];
  busy: boolean;
  onChange: (row: MappingRow) => void;
}) {
  return (
    <select
      className="select"
      aria-label={O.kindOf(visibleSpelling(name))}
      value={kindChoice(row, kinds)}
      disabled={row.skip || busy}
      onChange={(e) => onChange(chooseKind(row, name, e.target.value))}
    >
      <option value="">{O.choose}</option>
      <option value="new">{O.newKind}</option>
      {kinds.map((kind) => (
        <option key={kind} value={`same:${kind}`}>
          {O.sameAs(kind)}
        </option>
      ))}
    </select>
  );
}
