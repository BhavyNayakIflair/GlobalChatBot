import React from 'react';
import classNames from '../../utils/classNames';

/**
 * Textarea component with token‑based styling.
 */
export default function Textarea({
  className = '',
  error = false,
  rows = 4,
  ...rest
}) {
  return (
    <textarea
      className={classNames('input', className, { error })}
      rows={rows}
      {...rest}
    />
  );
}
