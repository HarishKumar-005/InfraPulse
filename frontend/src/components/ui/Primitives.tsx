import { Fragment, type ComponentProps } from 'react'

/** Native element contracts, including React 19 refs, remain owned by callers. */
type ButtonVariant = 'primary' | 'secondary' | 'danger' | 'danger-outline' | 'outline' | 'quiet'
type ButtonSize = 'default' | 'compact'
type ButtonProps = ComponentProps<'button'> & {
  variant?: ButtonVariant
  size?: ButtonSize
}

export function Button({
  className = '',
  type = 'button',
  variant,
  size = 'default',
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={`ui-button ${size === 'compact' ? 'ui-button--compact' : ''} ${variant ? `ui-button--${variant}` : ''} ${className}`.trim()}
      {...props}
    />
  )
}

export function Input({ className = '', type = 'text', ...props }: ComponentProps<'input'>) {
  const compact = type === 'checkbox' || type === 'radio'
  return (
    <input
      type={type}
      className={`${compact ? 'ui-check' : 'ui-field'} ${className}`}
      {...props}
    />
  )
}

export function Select({ className = '', ...props }: ComponentProps<'select'>) {
  return <select className={`ui-field ui-select pr-9 ${className}`.trim()} {...props} />
}

/**
 * Formats an email address with invisible word-break opportunities after `@` and `.`
 * so long addresses wrap at natural domain boundaries instead of mid-character.
 */
export function FormattedEmail({
  email,
  className = '',
}: {
  email: string
  className?: string
}) {
  const parts = email.split(/([@.])/)
  return (
    <span className={`[overflow-wrap:break-word] [word-break:normal] ${className}`.trim()}>
      {parts.map((part, idx) =>
        part === '@' || part === '.' ? (
          <Fragment key={`${idx}-${part}`}>
            {part}
            <wbr />
          </Fragment>
        ) : (
          <Fragment key={`${idx}-${part}`}>{part}</Fragment>
        ),
      )}
    </span>
  )
}

export function Textarea({ className = '', ...props }: ComponentProps<'textarea'>) {
  return <textarea className={`ui-field ${className}`} {...props} />
}

export interface DialogProps extends ComponentProps<'dialog'> {
  size?: 'sm' | 'md' | 'lg' | 'xl'
  closeOnBackdropClick?: boolean
}

const DIALOG_SIZE_CLASS: Record<NonNullable<DialogProps['size']>, string> = {
  sm: 'max-w-md',
  md: 'max-w-lg',
  lg: 'max-w-xl',
  xl: 'max-w-3xl',
}

export function Dialog({
  className = '',
  size,
  closeOnBackdropClick = false,
  onClick,
  onCancel,
  ...props
}: DialogProps) {
  const sizeClass = size ? DIALOG_SIZE_CLASS[size] : ''
  return (
    <dialog
      className={`ui-dialog ${sizeClass} ${className}`.trim()}
      onClick={(e) => {
        if (closeOnBackdropClick && e.target === e.currentTarget) {
          e.currentTarget.close()
        }
        onClick?.(e)
      }}
      onCancel={onCancel}
      {...props}
    />
  )
}

export function Card({ className = '', ...props }: ComponentProps<'div'>) {
  return <div className={`ui-card ${className}`} {...props} />
}

export function Badge({ className = '', ...props }: ComponentProps<'span'>) {
  return <span className={`ui-badge ${className}`} {...props} />
}

export function Alert({ className = '', ...props }: ComponentProps<'div'>) {
  return <div className={`ui-notice ${className}`} {...props} />
}

export function Table({ className = '', ...props }: ComponentProps<'table'>) {
  return <table className={`ui-table ${className}`} {...props} />
}
