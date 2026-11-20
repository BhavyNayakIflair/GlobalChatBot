import React from 'react';
import classNames from '../../utils/classNames';

/**
 * Modal component – renders children inside a centered dialog.
 * Props:
 *   open: boolean – controls visibility
 *   onClose: () => void – called when overlay is clicked or ESC pressed
 *   title: string – optional header title
 *   children: node – modal body content
 */
export default function Modal({ open, onClose, title, children, className = '' }) {
  if (!open) return null;

  const handleOverlayClick = (e) => {
    if (e.target === e.currentTarget) onClose();
  };

  return (
    <div className="modal-overlay" onClick={handleOverlayClick} role="dialog" aria-modal="true">
      <div className={classNames('modal', className)}>
        {title && <h2 className="modal-title">{title}</h2>}
        <div className="modal-body">{children}</div>
        <button className="modal-close btn-icon" onClick={onClose} aria-label="Close">
          &#x2715;
        </button>
      </div>
    </div>
  );
}
