export function Skeleton({ className = '' }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`rounded-control bg-survey-50 ${className}`}
    />
  )
}

export function TableSkeleton({ rows = 5, columns = 5 }: { rows?: number; columns?: number }) {
  return (
    <div
      className="overflow-hidden rounded-record border border-line-300 bg-drafting-0"
      aria-hidden="true"
    >
      <div className="border-b border-line-300 bg-survey-50 px-4 py-3">
        <div
          className="grid gap-4"
          style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
        >
          {Array.from({ length: columns }).map((_, c) => (
            <Skeleton key={c} className="h-3.5 w-24 bg-line-200" />
          ))}
        </div>
      </div>
      <div className="divide-y divide-line-200">
        {Array.from({ length: rows }).map((_, r) => (
          <div
            key={r}
            className="grid items-center gap-4 px-4 py-4"
            style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
          >
            {Array.from({ length: columns }).map((__, c) => (
              <Skeleton key={c} className={`h-4 ${c === 0 ? 'w-4/5' : 'w-3/5'}`} />
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

export function CardListSkeleton({ cards = 3 }: { cards?: number }) {
  return (
    <div className="space-y-4" aria-hidden="true">
      {Array.from({ length: cards }).map((_, idx) => (
        <div key={idx} className="rounded-record border border-line-300 bg-drafting-0 p-5">
          <div className="flex items-center justify-between gap-4">
            <Skeleton className="h-5 w-48" />
            <Skeleton className="h-5 w-24" />
          </div>
          <Skeleton className="mt-3 h-4 w-full" />
          <Skeleton className="mt-2 h-4 w-2/3" />
        </div>
      ))}
    </div>
  )
}
