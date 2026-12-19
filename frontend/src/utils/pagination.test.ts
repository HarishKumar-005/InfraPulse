import { describe, expect, it, vi } from 'vitest'
import { fetchAllPaginated } from './pagination'

describe('fetchAllPaginated', () => {
  it('makes a single request when total <= pageSize (< 200 and = 200)', async () => {
    const fetchBelow = vi.fn(async () => ({
      items: ['a', 'b'],
      total: 2,
      limit: 200,
      offset: 0,
    }))
    const resBelow = await fetchAllPaginated(fetchBelow)
    expect(fetchBelow).toHaveBeenCalledTimes(1)
    expect(fetchBelow).toHaveBeenCalledWith({ limit: 200 })
    expect(resBelow.items).toEqual(['a', 'b'])
    expect(resBelow.total).toBe(2)
    expect(resBelow.isTruncated).toBe(false)

    const exact200 = Array.from({ length: 200 }, (_, idx) => `wp-${idx}`)
    const fetchExact = vi.fn(async () => ({
      items: exact200,
      total: 200,
      limit: 200,
      offset: 0,
    }))
    const resExact = await fetchAllPaginated(fetchExact)
    expect(fetchExact).toHaveBeenCalledTimes(1)
    expect(resExact.items).toHaveLength(200)
    expect(resExact.total).toBe(200)
    expect(resExact.isTruncated).toBe(false)
  })

  it('exhaustively fetches subsequent pages when total > pageSize (250 items across 2 pages)', async () => {
    const allItems = Array.from({ length: 250 }, (_, idx) => `wp-${idx}`)
    const fetchPage = vi.fn(async ({ limit, offset = 0 }: { limit: number; offset?: number }) => ({
      items: allItems.slice(offset, offset + limit),
      total: allItems.length,
      limit,
      offset,
    }))

    const res = await fetchAllPaginated(fetchPage)
    expect(fetchPage).toHaveBeenCalledTimes(2)
    expect(fetchPage).toHaveBeenNthCalledWith(1, { limit: 200 })
    expect(fetchPage).toHaveBeenNthCalledWith(2, { limit: 200, offset: 200 })
    expect(res.items).toHaveLength(250)
    expect(res.total).toBe(250)
    expect(res.isTruncated).toBe(false)
  })

  it('flags isTruncated truthfully if server still reports more items past maxPages', async () => {
    const fetchPage = vi.fn(async ({ limit, offset = 0 }: { limit: number; offset?: number }) => ({
      items: Array.from({ length: limit }, (_, idx) => offset + idx),
      total: 600,
      limit,
      offset,
    }))
    const res = await fetchAllPaginated(fetchPage, { pageSize: 200, maxPages: 2 })
    expect(fetchPage).toHaveBeenCalledTimes(2)
    expect(res.items).toHaveLength(400)
    expect(res.total).toBe(600)
    expect(res.isTruncated).toBe(true)
  })
})
