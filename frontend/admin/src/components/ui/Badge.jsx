import React from 'react';
import classNames from '../../utils/classNames';

/** Badge component – displays a small label. */
export default function Badge({ children, variant = 'default', className = '' }) {
  const variants = {
    default: 'badge',
    success: 'badge badge-green',
    warning: 'badge badge-amber',
    danger: 'badge badge-danger',
  };
  return <span className={classNames(variants[variant] || variants.default, className)}>{children}</span>;
}
