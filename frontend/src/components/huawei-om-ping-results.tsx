import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { DownloadSimple, FileArrowUp, WarningCircle } from '@phosphor-icons/react'
import { api } from '../lib/api'
import type { HuaweiOmPingResult } from '../lib/huawei-batch-ping'
import { downloadHuaweiBlob } from '../lib/huawei-lld'
import { Button } from './ui/button'

type PingStatus = 'OK' | 'NOK' | 'NA'
type StatusFilter = PingStatus | 'all'

const pageSizes = [25, 50, 75]
const maxLogBytes = 10 * 1024 * 1024
const integerFormat = new Intl.NumberFormat('id-ID')
const percentFormat = new Intl.NumberFormat('id-ID', { style: 'percent', maximumFractionDigits: 2 })
const statusStyles: Record<PingStatus, string> = {
  OK: 'bg-primary/10 text-primary',
  NOK: 'bg-danger/10 text-danger',
  NA: 'bg-muted text-muted-foreground',
}

function pingStatus(row: HuaweiOmPingResult, naIps: ReadonlySet<string>): PingStatus {
  if (row.loss_percent < 100) return 'OK'
  return naIps.has(row.destination_ip) ? 'NA' : 'NOK'
}

function packetCount(value: number | null) {
  return value === null ? '—' : integerFormat.format(value)
}

export function HuaweiOmPingResults({ onActivity }: { onActivity: (action: string) => void }) {
  const id = useId()
  const controller = useRef<AbortController | null>(null)
  const logInput = useRef<HTMLInputElement>(null)
  const [log, setLog] = useState<File | null>(null)
  const [rows, setRows] = useState<HuaweiOmPingResult[]>([])
  const [naIps, setNaIps] = useState<Set<string>>(() => new Set())
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)
  const [working, setWorking] = useState<'read' | 'download' | null>(null)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  useEffect(() => () => controller.current?.abort(), [])

  function resetLog(file: File | null) {
    setLog(file)
    setRows([])
    setNaIps(new Set())
    setQuery('')
    setStatusFilter('all')
    setPage(1)
    setNotice('')
    setError('')
  }

  async function readLog(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!log || controller.current) return
    if (!log.size || log.size > maxLogBytes) {
      setNotice('')
      setError('Pilih log yang berisi data dengan ukuran maksimal 10 MB.')
      logInput.current?.focus()
      return
    }

    const request = new AbortController()
    controller.current = request
    setWorking('read')
    setError('')
    setNotice('Membaca log Ping OM…')
    try {
      const result = await api.huaweiOmPingResults(log, request.signal)
      if (request.signal.aborted) return
      setRows(result.rows)
      setNaIps(new Set())
      setPage(1)
      setNotice(`${integerFormat.format(result.rows.length)} hasil Ping OM dibaca.`)
    } catch (caught) {
      if (request.signal.aborted) return
      setError(caught instanceof Error ? caught.message : 'Log Ping OM belum dapat dibaca.')
      setNotice('')
    } finally {
      if (!request.signal.aborted) {
        controller.current = null
        setWorking(null)
      }
    }
  }

  async function download() {
    if (!log || !rows.length || controller.current) return
    const request = new AbortController()
    controller.current = request
    setWorking('download')
    setError('')
    setNotice('Menyiapkan XLSX hasil Ping OM…')
    try {
      const output = await api.huaweiOmPingDownload(log, Array.from(naIps), request.signal)
      if (request.signal.aborted) return
      downloadHuaweiBlob(output.blob, output.name)
      setNotice(`Unduhan ${output.name} dimulai.`)
      onActivity('Mengunduh hasil Ping OM')
    } catch (caught) {
      if (request.signal.aborted) return
      setError(caught instanceof Error ? caught.message : 'XLSX hasil Ping OM belum dapat dibuat.')
      setNotice('')
    } finally {
      if (!request.signal.aborted) {
        controller.current = null
        setWorking(null)
      }
    }
  }

  function markNa(ips: string[], checked: boolean) {
    setNaIps((current) => {
      const next = new Set(current)
      for (const ip of ips) {
        if (checked) next.add(ip)
        else next.delete(ip)
      }
      return next
    })
  }

  const counts = rows.reduce(
    (totals, row) => {
      totals[pingStatus(row, naIps)] += 1
      return totals
    },
    { OK: 0, NOK: 0, NA: 0 },
  )
  const needle = query.trim()
  const filtered = rows.filter(
    (row) =>
      row.destination_ip.includes(needle) &&
      (statusFilter === 'all' || pingStatus(row, naIps) === statusFilter),
  )
  const assessed = counts.OK + counts.NOK
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  const visiblePage = Math.min(page, pageCount)
  const firstRow = (visiblePage - 1) * pageSize
  const visible = filtered.slice(firstRow, firstRow + pageSize)
  const eligibleIps = visible
    .filter((row) => row.loss_percent === 100)
    .map((row) => row.destination_ip)
  const markedCount = eligibleIps.filter((ip) => naIps.has(ip)).length

  return (
    <section
      aria-labelledby={`${id}-title`}
      className="min-w-0 space-y-5 rounded-[28px] border border-border bg-surface p-5 sm:p-6"
    >
      <h2 id={`${id}-title`} className="text-sm font-medium">
        Hasil Ping OM
      </h2>
      <form
        aria-labelledby={`${id}-title`}
        onSubmit={(event) => void readLog(event)}
        className="space-y-3"
      >
        <div className="grid max-w-lg gap-2">
          <label htmlFor={`${id}-log`} className="field-label">
            Log ping
          </label>
          <input
            ref={logInput}
            id={`${id}-log`}
            type="file"
            name="log"
            aria-describedby={`${id}-format`}
            required
            disabled={working !== null}
            onChange={(event) => resetLog(event.currentTarget.files?.[0] ?? null)}
            className="field min-w-0 file:mr-3 file:rounded-md file:border-0 file:bg-muted file:px-2 file:py-1 file:text-foreground"
          />
          <p id={`${id}-format`} className="text-xs leading-5 text-muted-foreground">
            Unggah log teks yang berisi alamat IP dan ringkasan packet loss. Maksimal 10 MB.
          </p>
        </div>
        <Button type="submit" size="sm" disabled={!log || working !== null}>
          <FileArrowUp size={16} aria-hidden />
          {working === 'read' ? 'Membaca log…' : 'Baca log ping'}
        </Button>
      </form>
      <p role="status" className={notice ? 'break-words text-xs text-primary' : 'sr-only'}>
        {notice}
      </p>
      {error && (
        <p
          role="alert"
          className="flex items-start gap-2 rounded-xl bg-danger/5 p-3 text-xs text-danger"
        >
          <WarningCircle size={16} className="shrink-0" aria-hidden />
          {error}
        </p>
      )}
      {!!rows.length && (
        <>
          <dl className="grid grid-cols-2 gap-3 rounded-xl border border-border bg-background p-4 sm:grid-cols-4">
            {(['Total', 'OK', 'NOK', 'NA'] as const).map((label) => (
              <div key={label}>
                <dt className="text-xs text-muted-foreground">{label}</dt>
                <dd className="mt-1 flex flex-wrap items-baseline gap-x-2 text-sm font-medium tabular-nums">
                  {integerFormat.format(label === 'Total' ? rows.length : counts[label])}
                  {!!assessed && (label === 'OK' || label === 'NOK') && (
                    <span className="text-xs font-normal text-muted-foreground">
                      {percentFormat.format(counts[label] / assessed)}
                    </span>
                  )}
                </dd>
              </div>
            ))}
          </dl>
          <p id={`${id}-na-help`} className="text-xs leading-5 text-muted-foreground">
            Loss di bawah 100% berstatus OK. Untuk loss 100%, status awalnya NOK. Centang NA jika
            IP belum terpakai untuk mengecualikannya dari persentase OK/NOK. Centang kolom NA
            untuk menandai sekaligus semua IP dengan loss 100% di halaman ini.
          </p>
          <div className="flex flex-wrap items-end gap-3">
            <div className="grid min-w-36 flex-1 gap-2 sm:max-w-xs">
              <label htmlFor={`${id}-ip`} className="field-label">
                Filter IP tujuan
              </label>
              <input
                id={`${id}-ip`}
                type="search"
                value={query}
                className="field font-mono"
                onChange={(event) => {
                  setQuery(event.currentTarget.value)
                  setPage(1)
                }}
              />
            </div>
            <div className="grid gap-2">
              <label htmlFor={`${id}-page-size`} className="field-label">
                Baris per halaman
              </label>
              <select
                id={`${id}-page-size`}
                value={pageSize}
                className="field"
                onChange={(event) => {
                  setPageSize(Number(event.currentTarget.value))
                  setPage(1)
                }}
              >
                {pageSizes.map((size) => (
                  <option key={size} value={size}>{size}</option>
                ))}
              </select>
            </div>
            <div className="grid gap-2">
              <label htmlFor={`${id}-status`} className="field-label">
                Status
              </label>
              <select
                id={`${id}-status`}
                value={statusFilter}
                className="field"
                onChange={(event) => {
                  setStatusFilter(event.currentTarget.value as StatusFilter)
                  setPage(1)
                }}
              >
                <option value="all">Semua status</option>
                <option>OK</option>
                <option>NOK</option>
                <option>NA</option>
              </select>
            </div>
            <Button
              onClick={() => void download()}
              disabled={working !== null}
              variant="secondary"
              className="sm:ml-auto"
            >
              <DownloadSimple size={16} aria-hidden />
              {working === 'download' ? 'Menyiapkan XLSX…' : 'Unduh semua hasil XLSX'}
            </Button>
          </div>
          <p role="status" className="text-xs text-muted-foreground">
            {`Menampilkan ${integerFormat.format(visible.length ? firstRow + 1 : 0)}–${integerFormat.format(firstRow + visible.length)} dari ${integerFormat.format(filtered.length)} hasil`}
          </p>
          {visible.length ? (
            <div
              role="region"
              aria-labelledby={`${id}-caption`}
              tabIndex={0}
              className="max-h-[28rem] min-w-0 overflow-auto rounded-xl border border-border"
            >
              <table className="w-full whitespace-nowrap text-left text-xs tabular-nums">
                <caption id={`${id}-caption`} className="sr-only">
                  Hasil ping per IP tujuan
                </caption>
                <thead className="sticky top-0 bg-muted text-foreground">
                  <tr>
                    {[
                      'IP tujuan',
                      'Packet loss',
                      'Terkirim',
                      'Diterima',
                      'Hilang',
                      'Status',
                    ].map((label, index) => (
                      <th
                        key={label}
                        scope="col"
                        className={`px-3 py-3 font-medium ${index > 0 && index < 5 ? 'text-right' : ''}`}
                      >
                        {label}
                      </th>
                    ))}
                    <th scope="col" className="px-3 py-3 font-medium">
                      <label className="inline-flex items-center gap-2">
                        <input
                          type="checkbox"
                          checked={eligibleIps.length > 0 && markedCount === eligibleIps.length}
                          ref={(input) => {
                            if (input) {
                              input.indeterminate = markedCount > 0 && markedCount < eligibleIps.length
                            }
                          }}
                          disabled={working !== null || !eligibleIps.length}
                          aria-describedby={`${id}-na-help`}
                          onChange={(event) => markNa(eligibleIps, event.currentTarget.checked)}
                          className="size-4 accent-primary"
                        />
                        NA halaman ini
                      </label>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border bg-background">
                  {visible.map((row) => {
                    const status = pingStatus(row, naIps)
                    return (
                      <tr key={row.destination_ip}>
                        <th scope="row" className="px-3 py-2 font-mono font-medium">
                          {row.destination_ip}
                        </th>
                        <td className="px-3 py-2 text-right">
                          {String(row.loss_percent).replace('.', ',')}%
                        </td>
                        <td className="px-3 py-2 text-right">{packetCount(row.sent)}</td>
                        <td className="px-3 py-2 text-right">{packetCount(row.received)}</td>
                        <td className="px-3 py-2 text-right">{packetCount(row.lost)}</td>
                        <td className="px-3 py-2">
                          <span className={`inline-flex rounded-md px-2 py-1 font-medium ${statusStyles[status]}`}>
                            {status}
                          </span>
                        </td>
                        <td className="px-3 py-2">
                          {row.loss_percent === 100 && (
                            <input
                              type="checkbox"
                              checked={status === 'NA'}
                              disabled={working !== null}
                              aria-label={`Tandai ${row.destination_ip} sebagai NA`}
                              aria-describedby={`${id}-na-help`}
                              onChange={(event) =>
                                markNa([row.destination_ip], event.currentTarget.checked)
                              }
                              className="size-4 accent-primary"
                            />
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="rounded-xl border border-border bg-background p-4 text-sm text-muted-foreground">
              Tidak ada hasil yang cocok dengan filter.
            </p>
          )}
          {pageCount > 1 && (
            <nav aria-label="Halaman hasil Ping OM" className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={visiblePage === 1}
                onClick={() => setPage(visiblePage - 1)}
              >
                Sebelumnya
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={visiblePage === pageCount}
                onClick={() => setPage(visiblePage + 1)}
              >
                Berikutnya
              </Button>
            </nav>
          )}
        </>
      )}
    </section>
  )
}
