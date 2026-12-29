import {
  Children,
  cloneElement,
  isValidElement,
  useId,
  type ComponentPropsWithoutRef,
  type ReactElement,
} from 'react';
import { folderChoice } from '../messages.folders';
import { serverFolders as M } from '../messages.inspect';

type Props = ComponentPropsWithoutRef<'select'> & { value: string; displayName?: string };
type Placeholder = ReactElement<ComponentPropsWithoutRef<'option'>>;

/** 고를 수 없는 빈 항목은 "아직 고르지 않았고, 골라야 한다"는 뜻이다. "복사하지 않음"처럼 고를 수 있는 빈 항목과 다르다. */
const isPlaceholder = (child: unknown): child is Placeholder =>
  isValidElement<ComponentPropsWithoutRef<'option'>>(child) &&
  child.type === 'option' &&
  child.props.value === '' &&
  Boolean(child.props.disabled);

/** 기본 선택 상자는 긴 이름의 끝을 자릅니다. 같은 앞부분을 가진 폴더를 실행 전에 구별합니다. */
export function FolderSelect({ displayName, value, children, ...props }: Props) {
  const label = displayName ?? value;
  const hint = useId();
  const options = Children.toArray(children);
  const required = value === '' && options.some(isPlaceholder);
  return (
    <>
      <select
        {...props}
        value={value}
        title={label || undefined}
        {...(required ? { 'aria-describedby': hint } : {})}
      >
        {options.map((child) =>
          isPlaceholder(child) ? cloneElement(child, {}, folderChoice.none) : child,
        )}
      </select>
      {required && (
        <span id={hint} className="folder-required small">
          {folderChoice.required}
        </span>
      )}
      {Array.from(label).length > 20 && (
        <span aria-hidden="true" className="folder-selected small">
          {M.selected} <bdi>{label}</bdi>
        </span>
      )}
    </>
  );
}
