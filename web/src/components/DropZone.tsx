import { useState, type DragEvent, type ReactNode } from 'react';
import { collectDropped } from './files';

interface DropZoneProps {
  /** 파일(폴더)을 끌어다 놓았을 때 */
  onFiles: (files: File[]) => void;
  compact?: boolean;
  id?: string;
  className?: string;
  children: ReactNode;
}

const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer.types).includes('Files');

/** 파일을 끌어다 놓는 곳. 칸 사이로 사진을 옮기는 끌기와 섞이지 않게 파일 끌기만 받는다. */
export function DropZone({ onFiles, compact, id, className, children }: DropZoneProps) {
  const [over, setOver] = useState(false);
  return (
    <div
      id={id}
      className={['drop', compact && 'compact', over && 'over', className]
        .filter(Boolean)
        .join(' ')}
      onDragOver={(e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        setOver(false);
        // 폴더를 놓았다면 안쪽 파일을 상대경로와 함께 읽는다.
        void collectDropped(e.dataTransfer).then((files) => {
          if (files.length) onFiles(files);
        });
      }}
    >
      {children}
    </div>
  );
}
