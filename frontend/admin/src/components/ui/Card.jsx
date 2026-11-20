import React from 'react';
import classNames from '../../utils/classNames';

/**
 * Card component – uses the existing .card class which already respects design tokens.
 */
export default function Card({ children, className = '' }) {
  return <div className={classNames('card', className)}>{children}</div>;
}
