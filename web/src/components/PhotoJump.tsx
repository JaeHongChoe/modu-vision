import { useId, useState } from 'react';
import { limited } from '../messages.access';
import { strip } from '../messages.editor';
import { photoNumber } from '../domain/num';
import { Button } from './Button';

/** 사진 번호는 1부터 표시하고, 목록에는 0부터 시작하는 위치를 넘깁니다. */
export function PhotoJump({
  total,
  pending,
  onOpen,
}: {
  total: number;
  pending: boolean;
  onOpen: (index: number) => void;
}) {
  const id = useId();
  const [jump, setJump] = useState('');
  const [invalid, setInvalid] = useState(false);
  return (
    <form
      className="pager gallery-jump"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (pending) return;
        const n = photoNumber(jump, total);
        if (n !== null) {
          setJump('');
          setInvalid(false);
          onOpen(n - 1);
        } else setInvalid(true);
      }}
    >
      <label htmlFor={id}>{limited.photos.jump}</label>
      <input
        id={id}
        className="input"
        type="text"
        inputMode="numeric"
        aria-invalid={invalid}
        aria-describedby={invalid ? id + '-range' : undefined}
        placeholder={strip.jumpHint(total)}
        value={jump}
        onChange={(e) => {
          setJump(e.target.value);
          setInvalid(false);
        }}
      />
      <Button type="submit" size="sm" disabled={pending || !jump}>
        {limited.photos.show}
      </Button>
      {invalid && (
        <span id={id + '-range'} role="alert" className="form-error">
          {strip.jumpInvalid(total)}
        </span>
      )}
    </form>
  );
}
