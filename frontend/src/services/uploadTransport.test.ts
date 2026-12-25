import { afterEach, expect, it, vi } from 'vitest'
import { uploadWithProgress } from './uploadTransport'

function transfer(signal?: AbortSignal) {
  const request = {
    upload: { onprogress: vi.fn(), onload: vi.fn() },
    open: vi.fn(), send: vi.fn(), setRequestHeader: vi.fn(),
    getResponseHeader: () => 'application/json',
    status: 409, responseText: '{"detail":"Conflict"}',
    abort: vi.fn(() => request.onabort()), onabort: vi.fn(), onload: vi.fn(),
  }
  vi.stubGlobal('XMLHttpRequest', class { constructor() { return request } })
  const report = vi.fn()
  const result = uploadWithProgress('/upload', new FormData(), new Headers(), report, signal)
  return { request, report, result }
}

afterEach(() => vi.unstubAllGlobals())

it('distinguishes unknown length, progress and complete transfer from server acceptance', async () => {
  const { request, report, result } = transfer()
  request.upload.onprogress?.(new ProgressEvent('progress'))
  request.upload.onprogress?.(new ProgressEvent('progress', { loaded: 2, total: 4, lengthComputable: true }))
  request.upload.onload?.(new ProgressEvent('load'))
  expect(report.mock.calls).toEqual([[null], [null], [0.5], [1]])
  request.onload()
  const response = await result
  expect(response.status).toBe(409)
  expect(await response.json()).toEqual({ detail: 'Conflict' })
})

it('stops an interrupted transfer without resending it', async () => {
  const controller = new AbortController()
  const { request, result } = transfer(controller.signal)
  controller.abort()
  await expect(result).rejects.toThrow('Transfer interrupted')
  expect(request.send).toHaveBeenCalledTimes(1)
})
