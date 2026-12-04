/**
 * The pressable control of these components: pressed within a frame of the touch
 * (`data-pressed` from pointerdown), pending while its work runs (`data-pending`,
 * `aria-busy`, repeat presses ignored, never `disabled`), and an icon-only button always
 * carries a name (its `aria-label` and tooltip).
 */
import { forwardRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react';

export interface ButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'onClick'> {
  /** The work; return its promise and the button stays pending until it settles. */
  onClick?: () => unknown;
  /** Icon-only: `label` becomes the accessible name and tooltip. */
  icon?: ReactNode;
  label: string;
  /** Show the label beside the icon. */
  showLabel?: boolean;
  variant?: 'default' | 'primary' | 'quiet' | 'danger';
  pending?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { onClick, icon, label, showLabel = !icon, variant = 'default', pending: pendingProp, className, children, ...rest },
  ref,
) {
  const [pressed, setPressed] = useState(false);
  const [working, setWorking] = useState(false);
  const pending = pendingProp || working;
  const off = () => setPressed(false);
  return (
    <button
      ref={ref}
      type="button"
      {...rest}
      className={`bcn-btn bcn-btn--${variant}${icon && !showLabel ? ' bcn-btn--icon' : ''}${className ? ` ${className}` : ''}`}
      aria-label={icon && !showLabel ? label : rest['aria-label']}
      title={icon && !showLabel ? label : rest.title}
      data-pressed={pressed || undefined}
      data-pending={pending || undefined}
      aria-busy={pending || undefined}
      aria-disabled={pending || rest['aria-disabled'] || undefined}
      onPointerDown={() => setPressed(true)}
      onPointerUp={off}
      onPointerCancel={off}
      onPointerLeave={off}
      onClick={() => {
        if (pending || rest['aria-disabled']) return;
        const r = onClick?.();
        if (r && typeof (r as Promise<unknown>).then === 'function') {
          setWorking(true);
          (r as Promise<unknown>).finally(() => setWorking(false));
        }
      }}
    >
      {icon}
      {showLabel ? <span>{children ?? label}</span> : null}
    </button>
  );
});
