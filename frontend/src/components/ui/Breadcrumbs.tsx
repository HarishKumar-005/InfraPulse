import { Link } from 'react-router-dom'
import { Icon } from './Icon'

export interface BreadcrumbItem {
  label: string
  to?: string
}

export function Breadcrumbs({ items }: { items: BreadcrumbItem[] }) {
  if (items.length === 0) {
    return null
  }

  return (
    <nav
      aria-label="Breadcrumb"
      className="mb-2 text-[12px] leading-[18px] text-graphite-600"
    >
      <ol className="flex flex-wrap items-center gap-1.5">
        {items.map((item, idx) => {
          const isLast = idx === items.length - 1
          return (
            <li key={`${item.label}-${idx}`} className="inline-flex min-w-0 items-center gap-1.5">
              {idx > 0 && (
                <span aria-hidden="true" className="inline-flex shrink-0 text-graphite-500">
                  <Icon name="chevronRight" size={12} />
                </span>
              )}
              {item.to && !isLast ? (
                <Link
                  to={item.to}
                  className="inline-flex min-h-6 items-center py-0.5 font-medium text-survey-blue-700 hover:underline focus-visible:underline"
                >
                  {item.label}
                </Link>
              ) : (
                <span
                  aria-current={isLast ? 'page' : undefined}
                  className={
                    isLast
                      ? 'font-semibold text-graphite-900'
                      : 'font-medium text-graphite-700'
                  }
                >
                  {item.label}
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
