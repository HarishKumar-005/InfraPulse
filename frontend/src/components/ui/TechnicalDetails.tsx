import type { ReactNode } from 'react'

export interface TechnicalDetailsProps {
  label?: string
  children: ReactNode
  className?: string
}

export function TechnicalDetails({
  label = 'Technical details',
  children,
  className = '',
}: TechnicalDetailsProps) {
  return (
    <details
      className={`rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px] text-graphite-700 ${className}`.trim()}
    >
      <summary className="cursor-pointer select-none font-semibold text-graphite-700 hover:text-graphite-900">
        {label}
      </summary>
      <div className="mt-2 border-t border-line-200 pt-2">{children}</div>
    </details>
  )
}
