/** Multipart transfer only. Authentication, 401 refresh and error decoding stay in apiClient. */
export function uploadWithProgress(
  url: string, body: FormData, headers: Headers, report: (fraction: number | null) => void,
  signal?: AbortSignal | null,
): Promise<Response> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(signal.reason)
    const request = new XMLHttpRequest()
    const abort = () => request.abort()
    request.open('POST', url)
    request.withCredentials = true
    headers.forEach((value, key) => request.setRequestHeader(key, value))
    request.upload.onprogress = event => {
      report(event.lengthComputable && event.total > 0 ? event.loaded / event.total : null)
    }
    request.upload.onload = () => report(1)
    request.onerror = request.ontimeout = request.onabort = () => reject(new Error('Transfer interrupted'))
    request.onload = () => {
      if (request.status < 200 || request.status > 599) return reject(new Error('No response'))
      resolve(new Response(request.status === 204 || request.status === 205 || request.status === 304 ? null : request.responseText, {
        status: request.status,
        headers: { 'content-type': request.getResponseHeader('content-type') ?? '' },
      }))
    }
    request.onloadend = () => signal?.removeEventListener('abort', abort)
    signal?.addEventListener('abort', abort, { once: true })
    report(null)
    request.send(body)
  })
}
