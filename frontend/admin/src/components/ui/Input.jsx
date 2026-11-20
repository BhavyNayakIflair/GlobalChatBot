import React from 'react';
import classNames from '../../utils/classNames';

/**
 * Input component with token‑based styling.
 * Props passed to the underlying <input> are spread via ...rest.
 */
export default function Input({
  className = '',
  error = false,
  ...rest
}) {
  return (
    <input
      className={classNames('input', className, { error })}
      {...rest}
    />
  );
}
