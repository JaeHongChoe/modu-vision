import { useId, useRef, useState } from 'react';
import { ApiError, useImportInfoCsv, type PhotoInfoCsvResult } from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { useToast } from '../../components/Toast';
import { organize as M } from '../../messages.organize';

/**
 * 촬영 정보 CSV: 고른 파일을 먼저 미리 보고(맞는 줄 수, 적용하지 않을 줄과 사유), 확인한 뒤 적용한다.
 * 사진 이름에서 정보를 읽지 않는다. 값은 CSV의 칸에서만 온다.
 */
export function InfoCsvPanel({ projectId, onDone }: { projectId: string; onDone: () => void }) {
  const id = useId();
  const toast = useToast();
  const csv = useImportInfoCsv(projectId);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<PhotoInfoCsvResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const generation = useRef(0);
  const run = (apply: boolean, changed?: string) => {
    if (!file) return;
    const request = ++generation.current;
    setError(changed ?? null);
    csv.mutate(
      { file, apply, previewToken: apply ? preview?.previewToken : undefined },
      {
        onSuccess: (r) => {
          if (request !== generation.current) return;
          if (!apply) return setPreview(r);
          toast(M.csv.applied(r.matchedPhotos));
          onDone();
        },
        onError: (e) => {
          if (request !== generation.current) return;
          setPreview(null);
          if (apply && e instanceof ApiError && e.code === 'csv_preview_changed')
            return run(false, e.message);
          setError(e instanceof ApiError ? e.message : M.csv.failed);
        },
      },
    );
  };

  return (
    <div className="organize-form">
      <p className="small muted">{M.csv.lead}</p>
      <div className="organize-group">
        <p className="organize-cap">{M.csv.columnsTitle}</p>
        <table className="data-table compact">
          <tbody>
            {M.csv.columns.map(([name, what]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td className="small">{what}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="small muted">{M.csv.rules}</p>
      </div>
      <div className="organize-inline">
        <label className="btn sm" htmlFor={`${id}-file`}>
          {M.csv.pick}
        </label>
        <input
          id={`${id}-file`}
          className="sr"
          type="file"
          accept=".csv,text/csv"
          disabled={csv.isPending && csv.variables?.apply}
          onChange={(e) => {
            generation.current++;
            setFile(e.target.files?.[0] ?? null);
            setPreview(null);
            setError(null);
          }}
        />
        {file && <span className="small">{M.csv.picked(file.name)}</span>}
        <span className="sp" />
        <Button size="sm" disabled={!file || csv.isPending} onClick={() => run(false)}>
          {csv.isPending && !preview ? M.csv.previewing : M.csv.preview}
        </Button>
      </div>
      {error && <FormError>{error}</FormError>}
      {preview && (
        <div className="organize-group" role="status">
          <p>
            <b>{M.csv.summary(preview.rows, preview.matched)}</b>{' '}
            {M.csv.photos(preview.matchedPhotos)}
          </p>
          <p>이미 다른 값이 있는 사진 {preview.overwritten ?? 0}장</p>
          <p className="small muted">
            {M.csv.columnsFound(preview.columns.map((c) => M.csv.columnName[c] ?? c))}
          </p>
          {preview.problemCount > 0 && (
            <>
              <p className="small">{M.csv.problemsTitle(preview.problemCount)}</p>
              <div className="table-wrap">
                <table className="data-table compact">
                  <thead>
                    <tr>
                      <th scope="col" className="num">
                        {M.csv.problemHead.line}
                      </th>
                      <th scope="col">{M.csv.problemHead.name}</th>
                      <th scope="col">{M.csv.problemHead.reason}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.problems.map((p) => (
                      <tr key={`${p.line}-${p.name}`}>
                        <td className="num">{p.line}</td>
                        <td>{p.name}</td>
                        <td>{M.csv.reasons[p.reason] ?? p.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {preview.problemCount > preview.problems.length && (
                <p className="small muted">
                  {M.csv.problemsMore(preview.problems.length, preview.problemCount)}
                </p>
              )}
            </>
          )}
          {preview.matched === 0 ? (
            <p className="small">{M.csv.nothingMatched}</p>
          ) : (
            <div className="row acts">
              <Button variant="primary" disabled={csv.isPending} onClick={() => run(true)}>
                {M.csv.apply(preview.matchedPhotos)}
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
