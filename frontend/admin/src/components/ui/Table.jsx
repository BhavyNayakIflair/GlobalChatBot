import React from 'react';
import classNames from 'classnames';

/** Simple table wrapper – applies existing .table-wrap class. */
export default function Table({ children, className = '' }) {
  return <div className={classNames('table-wrap', className)}>{children}</div>;
}
