import React from 'react';
import classNames from '../../utils/classNames';

/**
 * Tabs component – renders a list of tab buttons and the active content.
 * Props:
 *   tabs: [{ label: string, key: any }]
 *   activeKey: any – currently selected tab key
 *   onChange: (key) => void – called when a tab is selected
 */
export default function Tabs({ tabs, activeKey, onChange, className = '' }) {
  return (
    <div className={classNames('tabs', className)} role="tablist">
      {tabs.map((t) => (
        <button
          key={t.key}
          type="button"
          className={classNames({ active: t.key === activeKey })}
          onClick={() => onChange(t.key)}
          role="tab"
          aria-selected={t.key === activeKey}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}
