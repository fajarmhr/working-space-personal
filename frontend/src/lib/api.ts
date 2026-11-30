import type {
  Activity,
  CaptureSession,
  CaptureStatus,
  Bootstrap,
  CreateSnippet,
  CreateTask,
  DailyTask,
  Note,
  PdfJob,
  PdfOcrMode,
  PdfOcrLanguage,
  Preferences,
  SearchResults,
  Snippet,
  ToolId,
  UpdateTask,
} from './types'
import type { HuaweiInspection, HuaweiOptions, HuaweiPackage } from './huawei-lld'
import type {
  HuaweiBatchPingInspection,
  HuaweiBatchPingOptions,
  HuaweiOmPingResult,
  HuaweiOmPingScript,
} from './huawei-batch-ping'
import {
  huaweiTdfMime,
  type HuaweiInitialInspection,
  type HuaweiInitialOptions,
  type HuaweiInitialResult,
  type HuaweiTdfInspection,
  type HuaweiTdfOptions,
} from './huawei-upf'
import type { ReportingConfig, ReportingDraftResponse } from './huawei-reporting'
import type { PdfImageAsset, PdfImageJob, PdfImageExportOptions } from './pdf-images'

let csrfToken = ''

async function requestResponse(path: string, options: RequestInit = {}): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      ...options,
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json',
        ...(options.body && !(options.body instanceof FormData)
          ? { 'Content-Type': 'application/json' }
          : {}),
        ...(options.method && options.method !== 'GET' ? { 'X-CSRFToken': csrfToken } : {}),
        ...options.headers,
      },
    })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error(
      'Server lokal belum tersambung. Pastikan Ruang sedang berjalan, lalu coba lagi.',
    )
  }
  if (!response.ok) {
    let message = `Permintaan gagal (${response.status}). Coba lagi.`
    try {
      const error = (await response.json()) as { detail?: unknown; message?: string }
      if (typeof error.detail === 'string') message = error.detail
      else if (typeof error.message === 'string') message = error.message
      else if (response.status === 422)
        message = 'Ada isian yang belum sesuai. Periksa kembali nilainya.'
    } catch {
      if (response.status === 403) message = 'Sesi lokal perlu diperbarui. Muat ulang halaman ini.'
    }
    throw new Error(message)
  }
  return response
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await requestResponse(path, options)
  return response.json() as Promise<T>
}

function uploadLld(file: File, options?: object): RequestInit {
  const body = new FormData()
  body.append('file', file)
  if (options !== undefined) body.append('options', JSON.stringify(options))
  return { method: 'POST', body }
}

function uploadBatchPing(
  tdf: File,
  ran: File | null,
  options?: HuaweiBatchPingOptions | Pick<HuaweiBatchPingOptions, 'source_ip'>,
): RequestInit {
  const body = new FormData()
  body.append('tdf', tdf)
  if (ran) body.append('ran', ran)
  if (options) body.append('options', JSON.stringify(options))
  return { method: 'POST', body }
}

function uploadOmPingLog(log: File, signal: AbortSignal, naIps?: string[]): RequestInit {
  const body = new FormData()
  body.append('log', log)
  if (naIps) body.append('options', JSON.stringify({ na_ips: naIps }))
  return { method: 'POST', body, signal }
}

async function downloadHuaweiFile(path: string, upload: RequestInit, mime: string) {
  const response = await requestResponse(path, { ...upload, headers: { Accept: mime } })
  const blob = await response.blob()
  const filename = response.headers.get('X-Ruang-Filename')
  if (blob.size === 0 || blob.type.split(';', 1)[0] !== mime || !filename)
    throw new Error('Server belum mengirim berkas yang valid. Coba unduh lagi.')
  return { name: decodeURIComponent(filename), blob }
}

export const api = {
  pdfImagesImport: (file: File, dpi: number) => {
    const data = new FormData()
    data.append('file', file)
    data.append('dpi', String(dpi))
    return request<PdfImageJob>('/pdf-images/import', { method: 'POST', body: data })
  },
  pdfImagesJob: (id: string, signal?: AbortSignal) =>
    request<PdfImageJob>(`/pdf-images/jobs/${encodeURIComponent(id)}`, { signal }),
  pdfImagesAsset: (file: File, dpi: number) => {
    const data = new FormData()
    data.append('file', file)
    data.append('dpi', String(dpi))
    return request<PdfImageAsset>('/pdf-images/assets', { method: 'POST', body: data })
  },
  pdfImagesExport: (options: PdfImageExportOptions) =>
    request<PdfImageJob>('/pdf-images/export', { method: 'POST', body: JSON.stringify(options) }),
  search: (query: string, signal?: AbortSignal) =>
    request<SearchResults>(`/search?q=${encodeURIComponent(query)}`, { signal }),
  reportDraft: () => request<ReportingDraftResponse>('/huawei/reporting/draft'),
  saveReportDraft: (config: ReportingConfig, revision: number) =>
    request<ReportingDraftResponse>('/huawei/reporting/draft', {
      method: 'PUT',
      body: JSON.stringify({ config, revision }),
    }),
  huaweiInspect: (file: File) => request<HuaweiInspection>('/huawei/inspect', uploadLld(file)),
  huaweiGenerate: (file: File, options: HuaweiOptions) =>
    request<HuaweiPackage>('/huawei/generate', uploadLld(file, options)),
  huaweiTdfInspect: (file: File) =>
    request<HuaweiTdfInspection>('/huawei/tdf/inspect', uploadLld(file)),
  huaweiTdfDownload: (file: File, options: HuaweiTdfOptions) =>
    downloadHuaweiFile('/huawei/tdf/download', uploadLld(file, options), huaweiTdfMime),
  huaweiInitialConfigInspect: (file: File) =>
    request<HuaweiInitialInspection>('/huawei/initial-config/inspect', uploadLld(file)),
  huaweiInitialConfigGenerate: (file: File, options: HuaweiInitialOptions) =>
    request<HuaweiInitialResult>('/huawei/initial-config/generate', uploadLld(file, options)),
  huaweiBatchPingInspect: (tdf: File, ran: File | null) =>
    request<HuaweiBatchPingInspection>('/huawei/batch-ping/inspect', uploadBatchPing(tdf, ran)),
  huaweiBatchPingDownload: (tdf: File, ran: File | null, options: HuaweiBatchPingOptions) =>
    downloadHuaweiFile(
      '/huawei/batch-ping/download',
      uploadBatchPing(tdf, ran, options),
      options.format === 'xlsx' ? huaweiTdfMime : 'text/plain',
    ),
  huaweiOmPingScript: (tdf: File, destinationIp: string) =>
    request<HuaweiOmPingScript>(
      '/huawei/batch-ping/om/script',
      uploadBatchPing(tdf, null, { source_ip: destinationIp }),
    ),
  huaweiOmPingResults: (log: File, signal: AbortSignal) =>
    request<{ rows: HuaweiOmPingResult[] }>(
      '/huawei/batch-ping/om/results',
      uploadOmPingLog(log, signal),
    ),
  huaweiOmPingDownload: (log: File, naIps: string[], signal: AbortSignal) =>
    downloadHuaweiFile(
      '/huawei/batch-ping/om/results/download',
      uploadOmPingLog(log, signal, naIps),
      huaweiTdfMime,
    ),
  huaweiDownload: async (file: File, options: HuaweiOptions): Promise<Blob> => {
    const data = new FormData()
    data.append('file', file)
    data.append('options', JSON.stringify(options))
    let response: Response
    try {
      response = await fetch('/api/huawei/download', {
        method: 'POST',
        body: data,
        credentials: 'same-origin',
        headers: { 'X-CSRFToken': csrfToken },
      })
    } catch {
      throw new Error('Server lokal belum tersambung. Pastikan Ruang sedang berjalan.')
    }
    if (!response.ok) {
      let message = `Unduhan gagal (${response.status}). Coba lagi.`
      try {
        const error = (await response.json()) as { detail?: string }
        if (typeof error.detail === 'string') message = error.detail
      } catch {
        /* Keep the HTTP error when a response has no JSON body. */
      }
      throw new Error(message)
    }
    const blob = await response.blob()
    if (blob.size === 0 || !response.headers.get('content-type')?.includes('application/zip'))
      throw new Error('Server belum mengirim paket ZIP yang valid. Coba unduh lagi.')
    return blob
  },
  async bootstrap() {
    const data = await request<Bootstrap>('/bootstrap')
    csrfToken = data.csrf_token
    return data
  },
  favorite: (id: ToolId, favorite: boolean) =>
    request<{ tool_id: ToolId; favorite: boolean }>(`/tools/${id}/favorite`, {
      method: 'PUT',
      body: JSON.stringify({ favorite }),
    }),
  note: (content: string) =>
    request<Note>('/note', { method: 'PUT', body: JSON.stringify({ content }) }),
  preferences: (values: Partial<Preferences>) =>
    request<Preferences>('/preferences', { method: 'PATCH', body: JSON.stringify(values) }),
  activity: (tool_id: ToolId, action: string) =>
    request<Activity>('/activity', { method: 'POST', body: JSON.stringify({ tool_id, action }) }),
  clearActivity: () => request<{ deleted: number }>('/activity', { method: 'DELETE' }),
  pdfConvert: (
    file: File,
    ocrMode: PdfOcrMode = 'auto',
    ocrLanguage: PdfOcrLanguage = 'eng+ind',
  ) => {
    const data = new FormData()
    data.append('file', file)
    data.append('mode', 'editable')
    data.append('ocr_mode', ocrMode)
    data.append('ocr_language', ocrLanguage)
    return request<PdfJob>('/pdf/convert', { method: 'POST', body: data })
  },
  pdfJob: (id: string) => request<PdfJob>(`/pdf/jobs/${encodeURIComponent(id)}`),
  captureStatus: () => request<CaptureStatus>('/capture/status'),
  captureStart: (hotkey: 'ctrl+shift+s' | 'ctrl+alt+s') =>
    request<CaptureStatus>('/capture/start', { method: 'POST', body: JSON.stringify({ hotkey }) }),
  captureTake: () => request<CaptureStatus>('/capture/take', { method: 'POST' }),
  captureStop: () => request<CaptureStatus>('/capture/stop', { method: 'POST' }),
  captureSessions: () => request<{ items: CaptureSession[] }>('/capture/sessions'),
  tasks: (signal?: AbortSignal) => request<{ items: DailyTask[] }>('/tasks', { signal }),
  createTask: (values: CreateTask) =>
    request<DailyTask>('/tasks', { method: 'POST', body: JSON.stringify(values) }),
  updateTask: (id: number, values: UpdateTask) =>
    request<DailyTask>(`/tasks/${id}`, { method: 'PATCH', body: JSON.stringify(values) }),
  deleteTask: (id: number) => request<{ deleted: number }>(`/tasks/${id}`, { method: 'DELETE' }),
  snippets: (signal?: AbortSignal) => request<{ items: Snippet[] }>('/snippets', { signal }),
  createSnippet: (values: CreateSnippet) =>
    request<Snippet>('/snippets', { method: 'POST', body: JSON.stringify(values) }),
  updateSnippet: (id: number, values: Partial<CreateSnippet>) =>
    request<Snippet>(`/snippets/${id}`, { method: 'PATCH', body: JSON.stringify(values) }),
  deleteSnippet: (id: number) =>
    request<{ deleted: number }>(`/snippets/${id}`, { method: 'DELETE' }),
}
