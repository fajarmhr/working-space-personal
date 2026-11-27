import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import {
  ArrowRight,
  DownloadSimple,
  FileArrowUp,
  FileXls,
  WarningCircle,
} from '@phosphor-icons/react'
import { api } from '../lib/api'
import { downloadHuaweiBlob, validateHuaweiFile } from '../lib/huawei-lld'
import type {
  HuaweiInitialExtension,
  HuaweiInitialInspection,
  HuaweiInitialResult,
  HuaweiTdfInspection,
} from '../lib/huawei-upf'
import { Button } from './ui/button'

type Mode = 'tdf' | 'initial-config'
type Inspection =
  | { mode: 'tdf'; data: HuaweiTdfInspection }
  | { mode: 'initial-config'; data: HuaweiInitialInspection }

const emptyTextFields = { local_ne: '', location: '', local_operator: '', hostname: '' }
type TextField = keyof typeof emptyTextFields

const emptyAdvancedFields = {
  ipv4_mtu: '',
  ipv6_mtu: '',
  slice_enabled: false,
  license_id: '',
  license_enabled: false,
}

function DefaultField({
  label,
  value,
  defaultValue,
  onChange,
  helpId,
}: {
  label: string
  value: string
  defaultValue: string
  onChange: (value: string, changed: boolean) => void
  helpId: string
}) {
  const id = useId()
  const defaultId = `${id}-default`

  return (
    <div className="grid min-w-0 gap-2">
      <label htmlFor={id} className="field-label">
        {label}
      </label>
      <input
        id={id}
        type="text"
        className="field"
        autoComplete="off"
        aria-describedby={`${helpId} ${defaultId}`}
        placeholder={defaultValue}
        value={value}
        onChange={(event) => {
          const next = event.target.value
          onChange(next, (next.trim() || defaultValue) !== (value.trim() || defaultValue))
        }}
        onKeyDown={(event) => {
          if (event.key === 'Tab' && !event.shiftKey && !value.trim() && defaultValue)
            onChange(defaultValue, false)
        }}
      />
      <span id={defaultId} className="sr-only">
        {defaultValue ? `Nilai default ${defaultValue}.` : ''}
      </span>
    </div>
  )
}

function CheckField({
  label,
  checked,
  onChange,
  controls,
}: {
  label: string
  checked: boolean
  onChange: (value: boolean) => void
  controls?: string
}) {
  return (
    <label className="flex w-fit cursor-pointer items-center gap-2 text-xs font-medium">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        aria-controls={controls}
        className="size-4 shrink-0 accent-primary"
      />
      {label}
    </label>
  )
}

function LldSource({
  file,
  busy,
  reading,
  onFile,
}: {
  file: File | null
  busy: boolean
  reading: boolean
  onFile: (file: File) => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const headingId = useId()

  return (
    <section
      aria-labelledby={headingId}
      className="min-w-0 rounded-[28px] border border-border bg-surface p-6 sm:p-7"
    >
      <FileXls size={23} aria-hidden className="mb-3 text-primary" />
      <h2 id={headingId} className="mb-4 text-sm font-medium">
        LLD sumber
      </h2>
      <input
        ref={input}
        type="file"
        accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        aria-label="Berkas LLD Excel"
        disabled={busy}
        hidden
        onChange={(event) => {
          const candidate = event.target.files?.[0]
          if (candidate) onFile(candidate)
          event.target.value = ''
        }}
      />
      <div
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault()
          const candidate = event.dataTransfer.files[0]
          if (candidate && !busy) onFile(candidate)
        }}
        className="rounded-2xl border border-dashed border-border bg-background p-5"
      >
        <p className="break-all text-xs font-medium">
          {file?.name ?? 'Tarik LLD ke sini atau pilih berkas.'}
        </p>
        <p className="mt-1 text-[11px] leading-6 text-muted-foreground">.xlsx, maksimal 10 MB.</p>
        <Button
          type="button"
          variant="secondary"
          className="mt-3"
          disabled={busy}
          onClick={() => input.current?.click()}
        >
          <FileArrowUp size={17} aria-hidden />
          {reading ? 'Membaca LLD…' : file ? 'Ganti LLD' : 'Pilih LLD'}
        </Button>
      </div>
    </section>
  )
}

export default function HuaweiUpf({
  mode,
  onActivity,
}: {
  mode: Mode
  onActivity: (action: string) => void
}) {
  const [file, setFile] = useState<File | null>(null)
  const [inspection, setInspection] = useState<Inspection | null>(null)
  const [node, setNode] = useState('')
  const [text, setText] = useState(emptyTextFields)
  const [includePhif, setIncludePhif] = useState(true)
  const [includeGlif, setIncludeGlif] = useState(false)
  const [extension, setExtension] = useState<HuaweiInitialExtension>('conf')
  const [editAdvanced, setEditAdvanced] = useState(false)
  const [advanced, setAdvanced] = useState(emptyAdvancedFields)
  const [working, setWorking] = useState<'inspect' | 'generate' | null>(null)
  const [preview, setPreview] = useState<HuaweiInitialResult | null>(null)
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const revision = useRef(0)
  useEffect(
    () => () => {
      revision.current += 1
    },
    [],
  )
  const titleId = useId()
  const nodeId = useId()
  const defaultHelpId = useId()
  const advancedId = useId()
  const extensionId = useId()
  const tdf = mode === 'tdf'
  const tdfInspection = inspection?.mode === 'tdf' ? inspection.data : null
  const initialInspection = inspection?.mode === 'initial-config' ? inspection.data : null
  const initialNode = initialInspection?.node_summaries.find((item) => item.node === node)
  const localNeDefault =
    tdfInspection && tdfInspection.nodes.length > 1 ? node : tdfInspection?.defaults.local_ne || node

  function invalidate() {
    setPreview(null)
    setStatus('')
    setError('')
  }

  async function inspect(candidate: File) {
    if (working) return
    const problem = validateHuaweiFile(candidate)
    if (problem) {
      setError(problem)
      return
    }
    const request = ++revision.current
    invalidate()
    setInspection(null)
    setFile(candidate)
    setNode('')
    setText(emptyTextFields)
    setEditAdvanced(false)
    setWorking('inspect')
    try {
      const next: Inspection = tdf
        ? { mode, data: await api.huaweiTdfInspect(candidate) }
        : { mode, data: await api.huaweiInitialConfigInspect(candidate) }
      if (request !== revision.current) return

      setInspection(next)
      setNode(next.data.nodes[0] ?? '')
      setIncludePhif(next.data.defaults.include_phif)
      setIncludeGlif(next.data.defaults.include_glif)
      if (next.mode === 'initial-config') {
        const { defaults, extensions } = next.data
        setExtension(extensions.includes('conf') ? 'conf' : (extensions[0] ?? 'conf'))
        setAdvanced({
          ipv4_mtu: String(defaults.ipv4_mtu),
          ipv6_mtu: String(defaults.ipv6_mtu),
          slice_enabled: defaults.slice_enabled,
          license_id: defaults.license_id,
          license_enabled: defaults.license_enabled,
        })
      }
      if (next.data.nodes.length) setStatus(`${next.data.nodes.length} NE ditemukan.`)
      else setError('Tidak ada NE yang dapat diproses dari LLD.')
    } catch (caught) {
      if (request === revision.current)
        setError(caught instanceof Error ? caught.message : 'LLD belum dapat dibaca.')
    } finally {
      if (request === revision.current) setWorking(null)
    }
  }

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || !inspection || !node || working) return
    const request = ++revision.current
    invalidate()
    setWorking('generate')
    const features = { include_phif: includePhif, include_glif: includeGlif }
    try {
      if (tdf) {
        const output = await api.huaweiTdfDownload(file, {
          source_node: node,
          local_ne: text.local_ne.trim(),
          location: text.location.trim(),
          local_operator: text.local_operator.trim(),
          ...features,
        })
        if (request !== revision.current) return
        downloadHuaweiBlob(output.blob, output.name)
        setStatus(`Unduhan ${output.name} dimulai.`)
        onActivity('Membuat TDF UPF dari LLD')
      } else {
        const result = await api.huaweiInitialConfigGenerate(file, {
          node,
          hostname: text.hostname.trim(),
          extension,
          ...features,
          ...(editAdvanced
            ? {
                advanced: {
                  ipv4_mtu: Number(advanced.ipv4_mtu),
                  ipv6_mtu: Number(advanced.ipv6_mtu),
                  slice_enabled: advanced.slice_enabled,
                  license_id: advanced.license_id.trim(),
                  license_enabled: advanced.license_enabled,
                },
              }
            : {}),
        })
        if (request !== revision.current) return
        setPreview(result)
        setStatus('Preview initial config siap.')
        onActivity('Membuat initial config UPF dari LLD')
      }
    } catch (caught) {
      if (request === revision.current)
        setError(caught instanceof Error ? caught.message : 'Berkas belum dapat dibuat.')
    } finally {
      if (request === revision.current) setWorking(null)
    }
  }

  function textField(field: TextField, label: string, fallback: string) {
    return (
      <DefaultField
        label={label}
        value={text[field]}
        defaultValue={fallback}
        helpId={defaultHelpId}
        onChange={(value, changed) => {
          setText((previous) => ({ ...previous, [field]: value }))
          if (changed) invalidate()
        }}
      />
    )
  }

  function changeAdvanced<K extends keyof typeof emptyAdvancedFields>(
    field: K,
    value: (typeof emptyAdvancedFields)[K],
  ) {
    setAdvanced((previous) => ({ ...previous, [field]: value }))
    invalidate()
  }

  return (
    <div className="space-y-6">
      <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[0.85fr_1.15fr]">
        <LldSource
          file={file}
          busy={working !== null}
          reading={working === 'inspect'}
          onFile={(candidate) => void inspect(candidate)}
        />

        <form
          aria-labelledby={titleId}
          onSubmit={(event) => void generate(event)}
          className="min-w-0 rounded-[28px] border border-border bg-surface p-6 sm:p-7"
        >
          <h2 id={titleId} className="mb-5 text-sm font-medium">
            {tdf ? 'Parameter TDF' : 'Parameter initial config'}
          </h2>
          <fieldset disabled={!node || working !== null} className="space-y-5 disabled:opacity-55">
            <div className="grid gap-2">
              <label htmlFor={nodeId} className="field-label">
                NE dari LLD
              </label>
              <select
                id={nodeId}
                value={node}
                onChange={(event) => {
                  setNode(event.target.value)
                  setText((previous) => ({ ...previous, local_ne: '', hostname: '' }))
                  invalidate()
                }}
                className="field"
              >
                {!node && <option value="">Pilih LLD terlebih dahulu</option>}
                {inspection?.data.nodes.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-3">
              <p id={defaultHelpId} className="text-xs leading-6 text-muted-foreground">
                Kolom kosong memakai nilai default yang ditampilkan. Tekan Tab untuk mengisinya
                dan lanjut ke kolom berikutnya.
              </p>
              {tdf ? (
                <div className="grid gap-3 sm:grid-cols-2">
                  {textField('local_ne', 'Local NE', localNeDefault)}
                  {textField('location', 'Location', tdfInspection?.defaults.location ?? '')}
                  {textField(
                    'local_operator',
                    'Local Operator',
                    tdfInspection?.defaults.local_operator ?? '',
                  )}
                </div>
              ) : (
                textField('hostname', 'Hostname', initialNode?.hostname ?? node)
              )}
            </div>
            <div className="flex flex-wrap gap-x-6 gap-y-3">
              <CheckField
                label="Sertakan PHIF IPv6"
                checked={includePhif}
                onChange={(value) => {
                  setIncludePhif(value)
                  invalidate()
                }}
              />
              <CheckField
                label="Sertakan GLIF"
                checked={includeGlif}
                onChange={(value) => {
                  setIncludeGlif(value)
                  invalidate()
                }}
              />
            </div>
            {!tdf && (
              <>
                <CheckField
                  label="Ubah parameter lanjutan"
                  checked={editAdvanced}
                  controls={advancedId}
                  onChange={(value) => {
                    setEditAdvanced(value)
                    invalidate()
                  }}
                />
                <div id={advancedId} hidden={!editAdvanced}>
                  {editAdvanced && (
                    <fieldset className="grid gap-4 rounded-xl border border-border p-4 sm:grid-cols-2">
                      <legend className="px-2 text-xs font-medium">Parameter lanjutan</legend>
                      <label className="grid gap-2">
                        <span className="field-label">MTU IPv4</span>
                        <input
                          type="number"
                          className="field"
                          min={68}
                          max={65535}
                          step={1}
                          required
                          value={advanced.ipv4_mtu}
                          onChange={(event) => changeAdvanced('ipv4_mtu', event.target.value)}
                        />
                      </label>
                      <label className="grid gap-2">
                        <span className="field-label">MTU IPv6</span>
                        <input
                          type="number"
                          className="field"
                          min={1280}
                          max={65535}
                          step={1}
                          required
                          value={advanced.ipv6_mtu}
                          onChange={(event) => changeAdvanced('ipv6_mtu', event.target.value)}
                        />
                      </label>
                      <label className="grid gap-2 sm:col-span-2">
                        <span className="field-label">ID lisensi</span>
                        <input
                          type="text"
                          className="field"
                          required
                          value={advanced.license_id}
                          onChange={(event) => changeAdvanced('license_id', event.target.value)}
                        />
                      </label>
                      <CheckField
                        label="Aktifkan slice"
                        checked={advanced.slice_enabled}
                        onChange={(value) => changeAdvanced('slice_enabled', value)}
                      />
                      <CheckField
                        label="Aktifkan lisensi"
                        checked={advanced.license_enabled}
                        onChange={(value) => changeAdvanced('license_enabled', value)}
                      />
                    </fieldset>
                  )}
                </div>
                <div className="grid gap-2">
                  <label htmlFor={extensionId} className="field-label">
                    Format keluaran
                  </label>
                  <select
                    id={extensionId}
                    className="field"
                    value={extension}
                    onChange={(event) => {
                      setExtension(event.target.value as HuaweiInitialExtension)
                      invalidate()
                    }}
                  >
                    {(initialInspection?.extensions ?? ['txt', 'ini', 'conf', 'cfg']).map((item) => (
                      <option key={item} value={item}>
                        .{item}
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}
            <Button type="submit">
              {working === 'generate' ? 'Menyiapkan berkas…' : tdf ? 'Buat dan unduh TDF' : 'Buat preview'}
              <ArrowRight size={17} aria-hidden />
            </Button>
          </fieldset>
        </form>
      </div>

      <p role="status" className={status ? 'break-words text-xs text-primary' : 'sr-only'}>
        {working === 'inspect' ? 'Membaca LLD…' : working === 'generate' ? 'Menyiapkan berkas…' : status}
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
      {preview && (
        <section
          aria-label="Preview initial config"
          className="min-w-0 space-y-5 rounded-[28px] border border-border bg-surface p-6 sm:p-7"
        >
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <h2 className="break-all text-sm font-medium">{preview.name}</h2>
              <p className="mt-2 text-xs text-muted-foreground">
                {preview.summary.vrfs} VRF · {preview.summary.logical_ipv4} interface IPv4 ·{' '}
                {preview.summary.logical_ipv6} interface IPv6
              </p>
            </div>
            <Button
              type="button"
              variant="secondary"
              onClick={() =>
                downloadHuaweiBlob(
                  new Blob([preview.content], { type: 'text/plain;charset=utf-8' }),
                  preview.name,
                )
              }
            >
              <DownloadSimple size={17} aria-hidden />
              Unduh initial config
            </Button>
          </div>
          <textarea
            aria-label="Isi initial config"
            readOnly
            rows={16}
            value={preview.content}
            className="field w-full resize-y overflow-x-auto whitespace-pre font-mono text-xs"
          />
        </section>
      )}
    </div>
  )
}
