/**
 * A sheet (filters, a silence form) and a confirmation, both on the native `<dialog>`:
 * modal, over every sticky bar, closed by Escape and by a tap on the backdrop, and
 * scrolling inside itself. A bottom sheet on a phone, a side panel on a wide screen.
 */
import { X } from 'lucide-react';
import { useEffect, useRef, type ReactNode } from 'react';
import { Button } from './Button';

export interface SheetProps {
  open: boolean;
  onClose: () => void;
  /** Names what opened it ("Filter notices"). */
  title: string;
  children: ReactNode;
  footer?: ReactNode;
}

export function Sheet({ open, onClose, title, children, footer }: SheetProps) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal?.();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className="bcn-sheet"
      aria-label={title}
      onClose={onClose}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose(); // the backdrop
      }}
    >
      {open ? (
        <div className="bcn-sheet__panel">
          <header className="bcn-sheet__head">
            <h2>{title}</h2>
            <Button icon={<X size={18} aria-hidden />} label="Close" variant="quiet" onClick={onClose} />
          </header>
          <div className="bcn-sheet__body">{children}</div>
          {footer ? <footer className="bcn-sheet__foot">{footer}</footer> : null}
        </div>
      ) : null}
    </dialog>
  );
}

export interface ConfirmProps {
  open: boolean;
  title: string;
  children?: ReactNode;
  /** The verb on the button ("Acknowledge"), never "OK". */
  confirmLabel: string;
  onConfirm: () => unknown;
  onClose: () => void;
}

export function Confirm({ open, title, children, confirmLabel, onConfirm, onClose }: ConfirmProps) {
  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button label="Cancel" onClick={onClose} />
          <Button
            label={confirmLabel}
            variant="primary"
            onClick={async () => {
              await onConfirm();
              onClose();
            }}
          />
        </>
      }
    >
      {children}
    </Sheet>
  );
}
