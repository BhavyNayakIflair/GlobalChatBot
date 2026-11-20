import React from 'react';
import classNames from '../../utils/classNames';

/**
 * Select component styled with design tokens.
 * Props are spread onto the underlying <select> element.
 */
export default function Select({
  className = '',
  error = false,
  children,
  ...rest
}) {
  return (
    <select
      className={classNames('input', className, { error })}
      {...rest}
    >
      {children}
    </select>
  );
}
