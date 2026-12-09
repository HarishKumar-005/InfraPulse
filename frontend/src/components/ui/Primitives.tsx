import type { ComponentProps } from 'react'

/** Native element contracts, including React 19 refs, remain owned by callers. */
type ButtonVariant = 'primary' | 'secondary' | 'danger' | 'danger-outline' | 'outline' | 'quiet'
type ButtonProps = ComponentProps<'button'> & { variant?: ButtonVariant }

export function Button({ className = '', type = 'button', variant, ...props }: ButtonProps) {
  return (
    <button
      type={type}
      className={`ui-button ${variant ? `ui-button--${variant}` : ''} ${className}`}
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
  return <select className={`ui-field ${className}`} {...props} />
}

export function Textarea({ className = '', ...props }: ComponentProps<'textarea'>) {
  return <textarea className={`ui-field ${className}`} {...props} />
}

export function Dialog({ className = '', ...props }: ComponentProps<'dialog'>) {
  return <dialog className={`ui-dialog ${className}`} {...props} />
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
