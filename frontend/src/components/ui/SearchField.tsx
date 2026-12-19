import { useId, useRef, type ComponentProps } from 'react'
import { Icon } from './Icon'
import { Input } from './Primitives'

export interface SearchFieldProps
  extends Omit<ComponentProps<'input'>, 'type' | 'value' | 'onChange'> {
  value: string
  onChange: (value: string) => void
  label?: string
  labelHidden?: boolean
  clearLabel?: string
  wrapperClassName?: string
  inputClassName?: string
}

export function SearchField({
  id,
  value,
  onChange,
  label,
  labelHidden = false,
  clearLabel = 'Clear search',
  placeholder = 'Search...',
  className = '',
  wrapperClassName = '',
  inputClassName = '',
  onKeyDown,
  'aria-label': ariaLabel,
  ...rest
}: SearchFieldProps) {
  const generatedId = useId()
  const inputId = id ?? generatedId
  const inputRef = useRef<HTMLInputElement | null>(null)
  const hasValue = value.length > 0

  return (
    <div className={className}>
      {label && (
        <label
          htmlFor={inputId}
          className={
            labelHidden
              ? 'visually-hidden'
              : 'mb-1 block text-[12px] font-semibold text-graphite-700'
          }
        >
          {label}
        </label>
      )}
      <div className={`relative flex w-full items-center ${wrapperClassName}`}>
        <span
          aria-hidden="true"
          className="pointer-events-none absolute left-3 inline-flex items-center text-graphite-500"
        >
          <Icon name="search" size={14} />
        </span>
        <Input
          ref={inputRef}
          id={inputId}
          type="search"
          aria-label={!label ? ariaLabel : undefined}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Escape' && hasValue) {
              e.preventDefault()
              e.stopPropagation()
              onChange('')
            }
            onKeyDown?.(e)
          }}
          placeholder={placeholder}
          className={`w-full pl-9 ${hasValue ? 'pr-9' : 'pr-3'} [&::-webkit-search-cancel-button]:hidden ${inputClassName}`}
          {...rest}
        />
        {hasValue && (
          <button
            type="button"
            aria-label={clearLabel}
            onClick={() => {
              onChange('')
              inputRef.current?.focus()
            }}
            className="absolute right-1.5 inline-flex h-7 w-7 items-center justify-center rounded-control text-graphite-500 transition-colors hover:bg-survey-50 hover:text-graphite-900 focus-visible:outline-2 focus-visible:outline-survey-blue-700"
          >
            <Icon name="x" size={14} />
          </button>
        )}
      </div>
    </div>
  )
}
