import React from 'react';
import classNames from '../../utils/classNames';

/**
 * Button component adhering to the design‑token CSS.
 * Props:
 *  - variant: 'primary' | 'secondary' | 'danger' | 'link'
 *  - size: 'sm' | 'md' | 'lg' (maps to padding)
 *  - loading: boolean – shows spinner and disables
 *  - disabled: boolean
 *  - children: node
 *  - className: optional extra class names
 *  - onClick: handler
 */
export default function Button({
  variant = 'secondary',
  size = 'md',
  loading = false,
  disabled = false,
  children,
  className = '',
  onClick,
  ...rest
}) {
  const base = 'btn';
  const variants = {
    primary: 'btn-primary',
    secondary: '',
    danger: 'btn-danger',
    link: 'btn-link',
  };
  const sizes = {
    sm: 'py-1 px-3 text-sm',
    md: 'py-2 px-4',
    lg: 'py-3 px-6 text-lg',
  };
  const btnClass = classNames(
    base,
    variants[variant] || '',
    sizes[size] || '',
    { disabled: disabled || loading },
    className
  );

  return (
    <button
      type="button"
      className={btnClass}
      onClick={onClick}
      disabled={disabled || loading}
      {...rest}
    >
      {loading ? <span className="spinner" aria-label="loading" /> : children}
    </button>
  );
}
