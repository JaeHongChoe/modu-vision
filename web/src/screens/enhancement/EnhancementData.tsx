import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  enhancementKeys,
  useCapabilities,
  useEnhancementPhotos,
  useMarkStep,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { DropZone } from '../../components/DropZone';
import { pickFiles } from '../../components/files';
import { PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { board as B, data as D } from '../../messages';
import { enhancement as M } from '../../messages.enhancement';
import { usePageTitle } from '../../usePageTitle';
import { UploadPanel } from '../data/UploadPanel';
import { useUpload } from '../data/useUpload';

/** 2. 사진과 이름표 (사진 복원): 사진을 올린다. 이름표는 없고 쌍은 만들기에서 짓는다. */
export function EnhancementData({ project }: { project: Project }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const caps = useCapabilities();
  usePageTitle(M.dataTitle, project.name);
  const photos = useEnhancementPhotos(project.id);
  const uploader = useUpload(project.id, { list: enhancementKeys.photos(project.id) });
  const markStep = useMarkStep(project.id);
  const marked = useRef(false);
  useEffect(() => {
    if (!marked.current) {
      marked.current = true;
      if (!project.reached.includes('data')) markStep.mutate('data');
    }
  }, [project.reached, markStep]);
  const { state } = uploader;
  useEffect(() => {
    if (state.phase === 'finished')
      void qc.invalidateQueries({ queryKey: enhancementKeys.photos(project.id) });
  }, [state, qc, project.id]);
  const list = photos.data ?? [];
  const pick = () => {
    if (uploader.busy) return;
    if (!caps.readFiles) return uploader.start(undefined);
    void pickFiles({ directory: true }).then((files) => {
      if (files.length) uploader.start(files);
    });
  };
  return (
    <section className="screen s2">
      <div>
        <p className="eyebrow">{project.name}</p>
        <PageHeading>{M.dataTitle}</PageHeading>
        <p className="lead">{M.dataLead}</p>
      </div>
      <UploadPanel uploader={uploader} />
      <DropZone id="dropzone" compact={list.length > 0} onFiles={(f) => uploader.start(f)}>
        <div className="stack">
          <b>{B.addMoreTitle}</b>
          <span className="small muted">{B.addMoreHint}</span>
        </div>
        <div className="row">
          <Button size="sm" onClick={pick} disabled={uploader.busy}>
            {D.pickFolder}
          </Button>
        </div>
      </DropZone>
      <Card pad role="region" className="stack" aria-labelledby="enh-data-photos">
        <h2 id="enh-data-photos" className="h3">
          {photos.data ? M.dataCount(list.length) : M.dataTitle}
        </h2>
        {photos.isError ? (
          <ErrorBlock message={M.dataFailed} onRetry={() => void photos.refetch()} />
        ) : photos.isLoading ? (
          <LoadingBlock text={M.dataLoading} />
        ) : list.length === 0 ? (
          <p role="status">{M.dataEmpty}</p>
        ) : (
          <div className="enh-photo-pick" role="list">
            {list.map((p) => (
              <div className="enh-photo" role="listitem" key={p.id}>
                <img src={p.thumbnailUrl} alt={p.name} />
                <span className="n">{p.name}</span>
              </div>
            ))}
          </div>
        )}
        <p className="small muted">{M.dataPairsAt}</p>
        <p className="small muted">{M.originalNote}</p>
      </Card>
      <div className="row acts">
        <Button
          variant="primary"
          disabled={list.length === 0}
          onClick={() => navigate(`/p/${project.id}/train`)}
        >
          {M.dataNext}
        </Button>
      </div>
    </section>
  );
}
