export interface PaginatedPage<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface PaginatedCollection<T> extends PaginatedPage<T> {
  /** True only when total exceeds maxPages * pageSize and further records exist server-side. */
  isTruncated: boolean
}

export interface FetchAllOptions {
  pageSize?: number
  maxPages?: number
}

/**
 * Exhaustively collect paginated API results when `total` exceeds a single page.
 * Sends no `offset` on page 0 so single-page calls remain identical to `{ limit }`.
 */
export async function fetchAllPaginated<T>(
  fetchPage: (params: { limit: number; offset?: number }) => Promise<PaginatedPage<T>>,
  options: FetchAllOptions = {},
): Promise<PaginatedCollection<T>> {
  const pageSize = options.pageSize ?? 200
  const maxPages = options.maxPages ?? 25

  const firstPage = await fetchPage({ limit: pageSize })
  const collected: T[] = [...firstPage.items]
  const total = firstPage.total

  if (collected.length >= total || firstPage.items.length === 0) {
    return {
      items: collected,
      total,
      limit: firstPage.limit,
      offset: 0,
      isTruncated: total > collected.length,
    }
  }

  let pageIndex = 1
  while (collected.length < total && pageIndex < maxPages) {
    const nextOffset = collected.length
    const nextPage = await fetchPage({ limit: pageSize, offset: nextOffset })
    if (nextPage.items.length === 0) {
      break
    }
    collected.push(...nextPage.items)
    pageIndex += 1
  }

  return {
    items: collected,
    total,
    limit: pageSize,
    offset: 0,
    isTruncated: total > collected.length,
  }
}
