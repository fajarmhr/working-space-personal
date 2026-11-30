import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { DownloadSimple, FileArrowUp, WarningCircle } from '@phosphor-icons/react'
import { api } from '../lib/api'
import type { HuaweiBatchPingInspection, HuaweiBatchPingOptions } from '../lib/huawei-batch-ping'
import { downloadHuaweiBlob } from '../lib/huawei-lld'
import { Button } from './ui/button'

type Service = HuaweiBatchPingOptions['service']
type Format = HuaweiBatchPingOptions['format']
type Settings = { address: string; vpn: string }

const services = ['s1u', 'gn', 'om'] as const
const emptySettings = { address: '', vpn: '' }
const maxFileBytes = 10 * 1024 * 1024

function BatchPingFileField({
  label,
  accept,
  description,
  file,
  disabled,
  onChange,
}: {
  label: string
  accept: string
  description: string
  file: File | null
  disabled: boolean
  onChange: (file: File) => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const descriptionId = useId()

  return (
    <div className="min-w-0 rounded-2xl border border-dashed border-border bg-background p-4">
      <p className="field-label">{label}</p>
      {file && <p className="mt-2 break-all text-xs">{file.name}</p>}
      <p id={descriptionId} className="mt-1 text-xs leading-6 text-muted-foreground">
        {description}
      </p>
      <input
        ref={input}
        type="file"
        accept={accept}
        aria-label={label}
        disabled={disabled}
        hidden
        onChange={(event) => {
          const selected = event.target.files?.[0]
          if (selected) onChange(selected)
          event.target.value = ''
        }}
      />
      <Button
        type="button"
        variant="secondary"
        size="sm"
        aria-describedby={descriptionId}
        className="mt-3"
        disabled={disabled}
        onClick={() => input.current?.click()}
      >
        <FileArrowUp size={16} aria-hidden />
        {file ? `Ganti ${label}` : `Pilih ${label}`}
      </Button>
    </div>
  )
}

function BatchPingTextField({
  label,
  value,
  suggestions,
  onChange,
  help,
  required,
}: {
  label: string
  value: string
  suggestions: string[]
  onChange: (value: string) => void
  help?: string
  required?: boolean
}) {
  const id = useId()
  const list = `${id}-suggestions`
  const helpId = `${id}-help`

  return (
    <div className="grid min-w-0 gap-2">
      <label htmlFor={id} className="field-label">
        {label}
      </label>
      <input
        id={id}
        type="text"
        value={value}
        list={suggestions.length ? list : undefined}
        aria-describedby={help ? helpId : undefined}
        required={required}
        pattern={required ? '.*\\S.*' : undefined}
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        className="field font-mono"
        onChange={(event) => onChange(event.target.value)}
      />
      {!!suggestions.length && (
        <datalist id={list}>
          {suggestions.map((suggestion) => (
            <option key={suggestion} value={suggestion} />
          ))}
        </datalist>
      )}
      {help && (
        <p id={helpId} className="break-words text-xs leading-5 text-muted-foreground">
          {help}
        </p>
      )}
    </div>
  )
}

export default function HuaweiBatchPing({
  onActivity,
}: {
  onActivity: (action: string) => void
}) {
  const [tdf, setTdf] = useState<File | null>(null)
  const [ran, setRan] = useState<File | null>(null)
  const [inspection, setInspection] = useState<HuaweiBatchPingInspection | null>(null)
  const [settings, setSettings] = useState<Record<Service, Settings>>({
    s1u: emptySettings,
    gn: emptySettings,
    om: emptySettings,
  })
  const [working, setWorking] = useState<'inspect' | Service | null>(null)
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const revision = useRef(0)
  const uploadId = useId()
  const resultsId = useId()

  useEffect(
    () => () => {
      revision.current += 1
    },
    [],
  )

  function changeFile(kind: 'tdf' | 'ran', file: File) {
    const extensions = kind === 'tdf' ? /\.xlsx$/i : /\.(?:xlsx|csv|txt)$/i
    setStatus('')
    if (file.size === 0 || !extensions.test(file.name)) {
      setError(
        kind === 'tdf'
          ? 'Pilih TDF .xlsx yang berisi data.'
          : 'Pilih daftar IP RAN .txt, .csv, atau .xlsx yang berisi data.',
      )
      return
    }
    if (file.size > maxFileBytes) {
      setError(kind === 'tdf' ? 'Ukuran TDF maksimal 10 MB.' : 'Ukuran daftar IP RAN maksimal 10 MB.')
      return
    }
    if (kind === 'tdf') setTdf(file)
    else setRan(file)
    setInspection(null)
    setError('')
  }

  async function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!tdf || working) return

    const request = ++revision.current
    setInspection(null)
    setError('')
    setStatus('Membaca berkas…')
    setWorking('inspect')
    try {
      const report = await api.huaweiBatchPingInspect(tdf, ran)
      if (request !== revision.current) return

      function detected(service: Service): Settings {
        return { address: '', vpn: report.services[service].vpn }
      }

      setInspection(report)
      setSettings({ s1u: detected('s1u'), gn: detected('gn'), om: detected('om') })
      setStatus('Berkas siap. Periksa pengaturan tiap layanan.')
    } catch (caught) {
      if (request !== revision.current) return
      setStatus('')
      setError(caught instanceof Error ? caught.message : 'Berkas belum dapat dibaca.')
    } finally {
      if (request === revision.current) setWorking(null)
    }
  }

  function update(service: Service, values: Partial<Settings>) {
    setSettings((previous) => ({
      ...previous,
      [service]: { ...previous[service], ...values },
    }))
    setError('')
    setStatus('')
  }

  async function download(event: FormEvent<HTMLFormElement>, service: Service) {
    event.preventDefault()
    if (!tdf || !inspection || working) return

    const submitter = (event.nativeEvent as SubmitEvent).submitter
    const format: Format =
      submitter instanceof HTMLButtonElement && submitter.value === 'txt' ? 'txt' : 'xlsx'
    const isOm = service === 'om'
    const address = settings[service].address.trim()
    const vpn = isOm ? '' : settings[service].vpn.trim()
    const { source_ips, destination_count } = inspection.services[service]
    const hasTdfAddresses = isOm ? destination_count > 0 : source_ips.length > 0
    if (!address && !hasTdfAddresses) {
      setError(isOm ? 'Isi IP tujuan OM.' : `Isi IP sumber ${service.toUpperCase()}.`)
      return
    }

    const request = ++revision.current
    setWorking(service)
    setError('')
    setStatus(`Menyiapkan berkas ${service.toUpperCase()}…`)
    try {
      const output = await api.huaweiBatchPingDownload(tdf, ran, {
        service,
        // The existing API field carries the destination override for OM.
        source_ip: address,
        vpn,
        format,
      })
      if (request !== revision.current) return
      downloadHuaweiBlob(output.blob, output.name)
      setStatus(`Unduhan ${output.name} dimulai.`)
      onActivity(`Membuat batch ping ${service.toUpperCase()}`)
    } catch (caught) {
      if (request !== revision.current) return
      setStatus('')
      setError(caught instanceof Error ? caught.message : 'Berkas belum dapat dibuat.')
    } finally {
      if (request === revision.current) setWorking(null)
    }
  }

  return (
    <div className="space-y-6">
      <form
        aria-labelledby={uploadId}
        onSubmit={(event) => void inspect(event)}
        className="space-y-4 rounded-[28px] border border-border bg-surface p-6 sm:p-7"
      >
        <h2 id={uploadId} className="text-sm font-medium">
          Berkas sumber
        </h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <BatchPingFileField
            label="TDF"
            accept=".xlsx"
            description="Excel (.xlsx), wajib. Maksimal 10 MB."
            file={tdf}
            disabled={working !== null}
            onChange={(file) => changeFile('tdf', file)}
          />
          <BatchPingFileField
            label="daftar IP RAN"
            accept=".txt,.csv,.xlsx"
            description="TXT, CSV, atau XLSX, diperlukan untuk S1U. Maksimal 10 MB."
            file={ran}
            disabled={working !== null}
            onChange={(file) => changeFile('ran', file)}
          />
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={!tdf || working !== null}>
            {working === 'inspect' ? 'Membaca berkas…' : 'Baca berkas'}
          </Button>
          {ran && (
            <Button
              type="button"
              variant="ghost"
              disabled={working !== null}
              onClick={() => {
                setRan(null)
                setInspection(null)
                setError('')
                setStatus('')
              }}
            >
              Hapus daftar IP RAN
            </Button>
          )}
        </div>
      </form>

      <p role="status" className={status ? 'break-words text-xs text-primary' : 'sr-only'}>
        {status}
      </p>
      {error && (
        <p
          role="alert"
          className="flex items-start gap-2 rounded-xl bg-danger/5 p-4 text-xs leading-6 text-danger"
        >
          <WarningCircle size={17} aria-hidden className="mt-0.5 shrink-0" />
          {error}
        </p>
      )}

      {inspection && (
        <section aria-labelledby={resultsId} className="space-y-4">
          <div className="space-y-2">
            <h2 id={resultsId} className="break-words text-sm font-medium">
              {inspection.node || 'Layanan batch ping'}
            </h2>
            <p className="text-xs leading-6 text-muted-foreground">
              Masukkan hasil ping di kolom Result pada Excel untuk melihat status OK/NOK dan
              persentase hasil.
            </p>
            {inspection.ran_vpns.length > 0 && (
              <p className="text-xs leading-6 text-muted-foreground">
                S1U memakai VPN pada setiap baris daftar IP RAN. Baris tanpa VPN memakai isian VPN
                di bawah.
              </p>
            )}
          </div>
          <div className="grid min-w-0 items-start gap-4 md:grid-cols-2 xl:grid-cols-3">
            {services.map((service) => {
              const label = service.toUpperCase()
              const isOm = service === 'om'
              const { source_ips, vpn_suggestions, destination_count } =
                inspection.services[service]
              const hasTdfAddresses = isOm ? destination_count > 0 : source_ips.length > 0
              const canExport = isOm || destination_count > 0
              const addressRole = isOm ? 'tujuan' : 'sumber'
              const addressHelp = !hasTdfAddresses
                ? `Masukkan satu IP ${addressRole} IPv4.`
                : isOm
                  ? 'Kosongkan untuk memakai semua host dari CIDR dan IP di Local Service IP. Isi satu IP untuk membatasi hasil.'
                  : `Kosongkan untuk memakai semua IP sumber dari kolom Local Service IP (${source_ips.length} IP). Pilih atau ketik satu IP untuk membatasi hasil.`
              const suggestions =
                service === 's1u'
                  ? [...new Set([...vpn_suggestions, ...inspection.ran_vpns])]
                  : vpn_suggestions
              return (
                <form
                  key={service}
                  aria-label={label}
                  onSubmit={(event) => void download(event, service)}
                  className="min-w-0 rounded-[28px] border border-border bg-surface p-5"
                >
                  <fieldset
                    disabled={working !== null || !canExport}
                    className="space-y-4"
                  >
                    <legend className="text-sm font-medium">{label}</legend>
                    <p className="text-xs text-muted-foreground">
                      {destination_count
                        ? `${destination_count.toLocaleString('id-ID')} IP tujuan${isOm ? ' dari TDF' : ''}`
                        : isOm
                          ? 'Isi satu IP tujuan OM secara manual.'
                          : service === 's1u' && !ran
                            ? 'Tambahkan daftar IP RAN untuk S1U.'
                            : 'IP tujuan belum tersedia.'}
                    </p>
                    {canExport && (
                      <>
                        {isOm && (
                          <p className="text-xs leading-5 text-muted-foreground">
                            Hubungkan PC ke VPN, lalu jalankan perintah <code>ping</code> dari
                            berkas di CMD atau PowerShell. Isi <code>NA</code> di kolom Result untuk
                            IP yang belum terpakai agar dikecualikan dari persentase OK/NOK.
                          </p>
                        )}
                        <BatchPingTextField
                          label={`IP ${addressRole} (IPv4)`}
                          value={settings[service].address}
                          suggestions={source_ips}
                          required={!hasTdfAddresses}
                          help={addressHelp}
                          onChange={(address) => update(service, { address })}
                        />
                        {!isOm && (
                          <BatchPingTextField
                            label="VPN"
                            value={settings[service].vpn}
                            suggestions={suggestions}
                            help="VPN bawaan mengikuti Datacom VRF Name di kolom I TDF. Isi atau ubah jika perlu."
                            onChange={(vpn) => update(service, { vpn })}
                          />
                        )}
                        <div className="flex flex-wrap gap-2">
                          <Button
                            type="submit"
                            size="sm"
                            value="xlsx"
                            aria-label={`Unduh Excel ${label}`}
                          >
                            <DownloadSimple size={16} aria-hidden />
                            Unduh Excel
                          </Button>
                          {isOm && (
                            <Button
                              type="submit"
                              size="sm"
                              value="txt"
                              variant="secondary"
                              aria-label="Unduh TXT OM"
                            >
                              Unduh TXT
                            </Button>
                          )}
                        </div>
                      </>
                    )}
                  </fieldset>
                </form>
              )
            })}
          </div>
        </section>
      )}
    </div>
  )
}
