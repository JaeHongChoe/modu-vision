import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { keys, useApi, type Dataset } from '../../api';

/** A tab switch fires visibilitychange and focus together. Keep the current screen in
 * place while reading and postpone replacing a drawing until it has been saved. */
export function usePhotoRefresh(project: string, held: boolean, revision?: string) {
  const read = useApi().getPhotoRevision;
  const qc = useQueryClient();
  const [changed, setChanged] = useState(false);
  const tabs = useRef<BroadcastChannel>();
  const last = useRef(revision);
  useEffect(() => {
    // Two windows can both stay visible. Share only the version, never any photo details.
    if (revision && last.current && revision !== last.current) tabs.current?.postMessage(revision);
    last.current = revision;
  }, [revision]);
  useEffect(() => {
    if (!read) return;
    let live = true;
    let checking = false;
    let away = document.hidden || !document.hasFocus();
    const leave = () => {
      away = true;
    };
    const enter = async () => {
      if (document.hidden) return leave();
      if (!away || checking) return;
      away = false;
      const key = keys.dataset(project);
      const before = qc.getQueryData<Dataset>(key)?.photoRevision;
      if (!before) return;
      checking = true;
      try {
        const now = await read(project);
        if (
          live &&
          now &&
          now !== before &&
          qc.getQueryData<Dataset>(key)?.photoRevision === before
        )
          setChanged(true);
      } catch {
        // A failed probe is not a reason to unmount the last good list.
      } finally {
        checking = false;
      }
    };
    if (typeof BroadcastChannel !== 'undefined') {
      const channel = new BroadcastChannel('mv-photos/' + project);
      tabs.current = channel;
      channel.onmessage = ({ data }) => {
        const current = qc.getQueryData<Dataset>(keys.dataset(project))?.photoRevision;
        if (current && Number(data) > Number(current)) {
          leave();
          void enter();
        }
      };
    }
    window.addEventListener('blur', leave);
    window.addEventListener('focus', enter);
    document.addEventListener('visibilitychange', enter);
    return () => {
      live = false;
      tabs.current?.close();
      tabs.current = undefined;
      window.removeEventListener('blur', leave);
      window.removeEventListener('focus', enter);
      document.removeEventListener('visibilitychange', enter);
    };
  }, [read, qc, project]);
  useEffect(() => {
    if (held || !changed) return;
    setChanged(false);
    void qc.invalidateQueries({ queryKey: keys.dataset(project) });
    void qc.invalidateQueries({ queryKey: ['organize', project] });
  }, [held, changed, qc, project]);
}
