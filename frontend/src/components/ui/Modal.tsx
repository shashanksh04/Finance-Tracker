import { ReactNode, useEffect, useRef } from 'react';
import { X } from 'lucide-react';

interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  size?: 'sm' | 'md' | 'lg';
}

export function Modal({ isOpen, onClose, title, children, size = 'md' }: ModalProps) {
  const dialog = useRef<HTMLDivElement>(null);
  // Callers pass a new function on every render, which must not move the focus.
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    if (!isOpen) return;
    document.body.style.overflow = 'hidden';
    const prevActive = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close.current(); };
    document.addEventListener('keydown', onKey);
    if (!dialog.current?.contains(prevActive)) dialog.current?.focus();
    return () => { document.body.style.overflow = ''; document.removeEventListener('keydown', onKey); prevActive?.focus(); };
  }, [isOpen]);

  if (!isOpen) return null;

  const sizes = { sm: 'max-w-sm', md: 'max-w-lg', lg: 'max-w-2xl' };

  return (
    <div className="modal-overlay" onClick={onClose} role="presentation">
      <div ref={dialog} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="modal-title" className={`modal-content outline-none ${sizes[size]}`} onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-6 py-4 border-b border-surface-200 dark:border-surface-700">
          <h2 id="modal-title" className="text-lg font-semibold text-surface-900 dark:text-surface-100">{title}</h2>
          <button onClick={onClose} aria-label="Close dialog" className="-mr-2.5 inline-flex items-center justify-center w-11 h-11 hover:bg-surface-100 dark:hover:bg-surface-800 rounded-full transition-colors">
            <X className="w-5 h-5 text-surface-500 dark:text-surface-400" />
          </button>
        </div>
        <div className="p-6">{children}</div>
      </div>
    </div>
  );
}
