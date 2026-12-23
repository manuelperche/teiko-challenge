import { useEffect, useMemo, useState } from 'react'
import { ApiError, fetchRejections, fetchSamples } from './api'
import type { CleanSample, RejectedRow, TabKey } from './types'

const PAGE_SIZE = 8
const BRAND_RED = '#ff3534'

type LoadState = 'loading' | 'ready' | 'missing-db' | 'error'

type SelectedRow =
  | { kind: 'clean'; row: CleanSample }
  | { kind: 'rejected'; row: RejectedRow }

function formatResponse(value: string) {
  return value === 'yes' ? 'Yes' : value === 'no' ? 'No' : value
}

function formatSex(value: string) {
  return value === 'M' ? 'Male' : value === 'F' ? 'Female' : value
}

function csvEscape(value: string | number) {
  const text = String(value)
  if (/[",\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`
  return text
}

function downloadCsv(filename: string, headers: string[], rows: Array<Array<string | number>>) {
  const lines = [headers, ...rows].map((row) => row.map(csvEscape).join(','))
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

function LogoMark() {
  return (
    <svg aria-hidden="true" width="28" height="24" viewBox="0 0 28 24" className="shrink-0">
      <circle cx="5" cy="5" r="2.2" fill={BRAND_RED} />
      <circle cx="13" cy="3.2" r="2.2" fill={BRAND_RED} />
      <circle cx="22" cy="6" r="2.2" fill={BRAND_RED} />
      <circle cx="8.5" cy="12.5" r="2.2" fill={BRAND_RED} />
      <circle cx="17.5" cy="12.5" r="2.2" fill={BRAND_RED} />
      <circle cx="13" cy="20" r="2.2" fill={BRAND_RED} />
    </svg>
  )
}

function DetailField({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="border-b border-slate-200 py-3 last:border-b-0">
      <dt className="text-[11px] font-medium uppercase tracking-[0.08em] text-slate-500">{label}</dt>
      <dd className="mt-1 text-sm text-slate-900 break-words">{value === '' ? '—' : value}</dd>
    </div>
  )
}

export function App() {
  const [samples, setSamples] = useState<CleanSample[]>([])
  const [rejections, setRejections] = useState<RejectedRow[]>([])
  const [status, setStatus] = useState<LoadState>('loading')
  const [errorMessage, setErrorMessage] = useState('')
  const [activeTab, setActiveTab] = useState<TabKey>('clean')
  const [query, setQuery] = useState('')
  const [siteFilter, setSiteFilter] = useState('all')
  const [cohortFilter, setCohortFilter] = useState('all')
  const [sourceFilter, setSourceFilter] = useState('all')
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<SelectedRow | null>(null)

  async function load() {
    setStatus('loading')
    setErrorMessage('')
    try {
      const [sampleRows, rejectionRows] = await Promise.all([fetchSamples(), fetchRejections()])
      setSamples(sampleRows)
      setRejections(rejectionRows)
      setStatus('ready')
    } catch (error) {
      if (error instanceof ApiError && error.message.toLowerCase().includes('database not found')) {
        setStatus('missing-db')
        setErrorMessage(error.message)
        return
      }
      setStatus('error')
      setErrorMessage(error instanceof Error ? error.message : 'Request failed.')
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const filteredSamples = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return samples.filter((row) => {
      if (needle && !row.sample_id.toLowerCase().includes(needle)) return false
      if (siteFilter !== 'all' && row.site !== siteFilter) return false
      if (cohortFilter !== 'all' && row.cohort !== cohortFilter) return false
      return true
    })
  }, [samples, query, siteFilter, cohortFilter])

  const filteredRejections = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return rejections.filter((row) => {
      if (needle && !row.sample_id.toLowerCase().includes(needle)) return false
      if (sourceFilter !== 'all' && row.source_file !== sourceFilter) return false
      return true
    })
  }, [rejections, query, sourceFilter])

  const activeRows = activeTab === 'clean' ? filteredSamples : filteredRejections
  const pageCount = Math.max(1, Math.ceil(activeRows.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount)
  const pageRows = activeRows.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  useEffect(() => {
    setPage(1)
  }, [activeTab, query, siteFilter, cohortFilter, sourceFilter])

  const sourceOptions = useMemo(
    () => Array.from(new Set(rejections.map((row) => row.source_file))).sort(),
    [rejections],
  )

  function exportCurrentView() {
    if (activeTab === 'clean') {
      downloadCsv(
        'clean-samples-view.csv',
        ['Sample ID', 'Subject', 'Collection date', 'Collection time', 'Dose (mg)', 'Cohort', 'Age', 'Sex', 'Response', 'Site', 'Site notes'],
        filteredSamples.map((row) => [
          row.sample_id,
          row.subject_id,
          row.collection_date,
          row.collection_time,
          row.dose_mg,
          row.cohort,
          row.age,
          formatSex(row.sex),
          formatResponse(row.response),
          row.site,
          row.site_notes,
        ]),
      )
      return
    }

    downloadCsv(
      'rejected-rows-view.csv',
      ['Source file', 'Row number', 'Sample ID', 'Reason'],
      filteredRejections.map((row) => [row.source_file, row.row_number, row.sample_id, row.reason]),
    )
  }

  function openClean(row: CleanSample) {
    setSelected({ kind: 'clean', row })
  }

  function openRejected(row: RejectedRow) {
    setSelected({ kind: 'rejected', row })
  }

  function onRowKeyDown(event: React.KeyboardEvent<HTMLElement>, action: () => void) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      action()
    }
  }

  const showNoResults = status === 'ready' && activeRows.length === 0

  return (
    <div className="min-h-screen bg-white text-[#1a1a1a]">
      <header className="border-b border-slate-200">
        <div className="mx-auto flex max-w-[1440px] items-center gap-4 px-6 py-4 sm:px-8">
          <div className="flex items-center gap-3">
            <LogoMark />
            <span className="text-[22px] font-semibold tracking-[-0.02em] text-black">Teiko</span>
          </div>
          <div className="h-6 w-px bg-slate-300" aria-hidden="true" />
          <span className="text-sm text-slate-600">Loblaw Bio</span>
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] px-6 py-8 sm:px-8">
        <div className="flex flex-col gap-4 border-b border-slate-200 pb-6 md:flex-row md:items-start md:justify-between">
          <div>
            <p className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Clinical study operations</p>
            <h1 className="mt-2 text-3xl font-semibold tracking-[-0.02em] text-[#111111]">Sample reconciliation</h1>
            <p className="mt-2 max-w-2xl text-sm text-slate-600">
              Review accepted samples and rejection provenance from the local reconciliation database.
            </p>
          </div>
          <button
            type="button"
            onClick={exportCurrentView}
            className="inline-flex items-center justify-center rounded-[6px] border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 transition-colors hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1a1a1a]"
          >
            Export current view
          </button>
        </div>

        <div className="mt-6 flex gap-6 border-b border-slate-200" role="tablist" aria-label="Reconciliation views">
          <button
            role="tab"
            aria-selected={activeTab === 'clean'}
            aria-controls="clean-panel"
            id="clean-tab"
            type="button"
            onClick={() => setActiveTab('clean')}
            className={`border-b-2 px-1 pb-3 text-sm font-medium transition-colors ${
              activeTab === 'clean'
                ? 'border-[#ff3534] text-[#111111]'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            Clean samples <span className="ml-2 text-slate-400">{samples.length}</span>
          </button>
          <button
            role="tab"
            aria-selected={activeTab === 'rejected'}
            aria-controls="rejected-panel"
            id="rejected-tab"
            type="button"
            onClick={() => setActiveTab('rejected')}
            className={`border-b-2 px-1 pb-3 text-sm font-medium transition-colors ${
              activeTab === 'rejected'
                ? 'border-[#ff3534] text-[#111111]'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            Rejected rows <span className="ml-2 text-slate-400">{rejections.length}</span>
          </button>
        </div>

        <div className="mt-5 grid gap-4 md:grid-cols-4">
          <label className="block text-sm md:col-span-2">
            <span className="mb-1.5 block font-medium text-slate-700">Search by sample ID</span>
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="e.g. S0001"
              className="w-full rounded-[6px] border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1a1a1a]"
            />
          </label>

          {activeTab === 'clean' ? (
            <>
              <label className="block text-sm">
                <span className="mb-1.5 block font-medium text-slate-700">Site</span>
                <select
                  value={siteFilter}
                  onChange={(event) => setSiteFilter(event.target.value)}
                  className="w-full rounded-[6px] border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1a1a1a]"
                >
                  <option value="all">All sites</option>
                  <option value="A">Site A</option>
                  <option value="B">Site B</option>
                  <option value="C">Site C</option>
                </select>
              </label>
              <label className="block text-sm">
                <span className="mb-1.5 block font-medium text-slate-700">Cohort</span>
                <select
                  value={cohortFilter}
                  onChange={(event) => setCohortFilter(event.target.value)}
                  className="w-full rounded-[6px] border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1a1a1a]"
                >
                  <option value="all">All cohorts</option>
                  <option value="A">Cohort A</option>
                  <option value="B">Cohort B</option>
                  <option value="C">Cohort C</option>
                </select>
              </label>
            </>
          ) : (
            <label className="block text-sm md:col-span-2">
              <span className="mb-1.5 block font-medium text-slate-700">Source file</span>
              <select
                value={sourceFilter}
                onChange={(event) => setSourceFilter(event.target.value)}
                className="w-full rounded-[6px] border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1a1a1a]"
              >
                <option value="all">All source files</option>
                {sourceOptions.map((source) => (
                  <option key={source} value={source}>
                    {source}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        <section
          id={activeTab === 'clean' ? 'clean-panel' : 'rejected-panel'}
          role="tabpanel"
          aria-labelledby={activeTab === 'clean' ? 'clean-tab' : 'rejected-tab'}
          className="mt-6"
        >
          {status === 'loading' && (
            <div className="rounded-[6px] border border-slate-200 px-6 py-16 text-center text-sm text-slate-600">
              Loading reconciliation data...
            </div>
          )}

          {status === 'missing-db' && (
            <div className="rounded-[6px] border border-amber-200 bg-amber-50 px-6 py-8 text-sm text-amber-950">
              <p className="font-medium">Database not found.</p>
              <p className="mt-2 text-amber-900">
                Run <code className="rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[13px]">make pipeline</code> to
                generate <code className="rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[13px]">samples.db</code>, then
                refresh this page.
              </p>
              {errorMessage ? <p className="mt-3 text-amber-800">{errorMessage}</p> : null}
            </div>
          )}

          {status === 'error' && (
            <div className="rounded-[6px] border border-rose-200 bg-rose-50 px-6 py-8 text-sm text-rose-950">
              <p className="font-medium">Could not load reconciliation data.</p>
              <p className="mt-2 text-rose-900">{errorMessage || 'Check that the local API is running and try again.'}</p>
              <button
                type="button"
                onClick={() => void load()}
                className="mt-4 inline-flex items-center justify-center rounded-[6px] border border-rose-300 bg-white px-4 py-2 text-sm font-medium text-rose-900 hover:bg-rose-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1a1a1a]"
              >
                Retry
              </button>
            </div>
          )}

          {showNoResults && (
            <div className="rounded-[6px] border border-slate-200 px-6 py-16 text-center">
              <p className="text-sm font-medium text-slate-800">No results match the current filters.</p>
              <p className="mt-2 text-sm text-slate-500">Adjust the search or filter values to see more rows.</p>
            </div>
          )}

          {status === 'ready' && activeRows.length > 0 && (
            <div className="overflow-hidden rounded-[6px] border border-slate-200">
              <div className="overflow-x-auto">
                <table className="min-w-full border-collapse text-left text-sm">
                  <thead className="bg-slate-50 text-slate-600">
                    {activeTab === 'clean' ? (
                      <tr>
                        <th scope="col" className="px-4 py-3 font-medium">Sample ID</th>
                        <th scope="col" className="px-4 py-3 font-medium">Subject</th>
                        <th scope="col" className="px-4 py-3 font-medium">Site</th>
                        <th scope="col" className="px-4 py-3 font-medium">Cohort</th>
                        <th scope="col" className="px-4 py-3 font-medium">Collection date</th>
                        <th scope="col" className="px-4 py-3 font-medium">Dose</th>
                        <th scope="col" className="px-4 py-3 font-medium">Response</th>
                      </tr>
                    ) : (
                      <tr>
                        <th scope="col" className="px-4 py-3 font-medium">Source file</th>
                        <th scope="col" className="px-4 py-3 font-medium">Row number</th>
                        <th scope="col" className="px-4 py-3 font-medium">Sample ID</th>
                        <th scope="col" className="px-4 py-3 font-medium">Reason</th>
                      </tr>
                    )}
                  </thead>
                  <tbody className="divide-y divide-slate-200 bg-white">
                    {activeTab === 'clean'
                      ? (pageRows as CleanSample[]).map((row) => {
                          const isSelected = selected?.kind === 'clean' && selected.row.sample_id === row.sample_id
                          return (
                            <tr
                              key={row.sample_id}
                              tabIndex={0}
                              aria-label={`Open details for ${row.sample_id}`}
                              onClick={() => openClean(row)}
                              onKeyDown={(event) => onRowKeyDown(event, () => openClean(row))}
                              className={`cursor-pointer transition-colors hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#1a1a1a] ${
                                isSelected ? 'bg-[#eaf7f8]' : ''
                              }`}
                            >
                              <td className="px-4 py-3 font-medium text-slate-900">{row.sample_id}</td>
                              <td className="px-4 py-3 text-slate-700">{row.subject_id}</td>
                              <td className="px-4 py-3 text-slate-700">{row.site}</td>
                              <td className="px-4 py-3 text-slate-700">{row.cohort}</td>
                              <td className="px-4 py-3 text-slate-700">{row.collection_date}</td>
                              <td className="px-4 py-3 text-slate-700">{row.dose_mg} mg</td>
                              <td className="px-4 py-3 text-slate-700">{formatResponse(row.response)}</td>
                            </tr>
                          )
                        })
                      : (pageRows as RejectedRow[]).map((row) => {
                          const key = `${row.source_file}-${row.row_number}-${row.sample_id}-${row.reason}`
                          const isSelected =
                            selected?.kind === 'rejected' &&
                            selected.row.source_file === row.source_file &&
                            selected.row.row_number === row.row_number &&
                            selected.row.sample_id === row.sample_id &&
                            selected.row.reason === row.reason
                          return (
                            <tr
                              key={key}
                              tabIndex={0}
                              aria-label={`Open details for rejected row ${row.sample_id || row.row_number}`}
                              onClick={() => openRejected(row)}
                              onKeyDown={(event) => onRowKeyDown(event, () => openRejected(row))}
                              className={`cursor-pointer transition-colors hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#1a1a1a] ${
                                isSelected ? 'bg-[#eaf7f8]' : ''
                              }`}
                            >
                              <td className="px-4 py-3 font-medium text-slate-900">{row.source_file}</td>
                              <td className="px-4 py-3 text-slate-700">{row.row_number}</td>
                              <td className="px-4 py-3 text-slate-700">{row.sample_id || '—'}</td>
                              <td className="px-4 py-3 text-slate-700">{row.reason}</td>
                            </tr>
                          )
                        })}
                  </tbody>
                </table>
              </div>

              <div className="flex flex-col gap-3 border-t border-slate-200 bg-white px-4 py-3 text-sm text-slate-600 sm:flex-row sm:items-center sm:justify-between">
                <p>
                  Showing {(safePage - 1) * PAGE_SIZE + 1}-{Math.min(safePage * PAGE_SIZE, activeRows.length)} of {activeRows.length}
                </p>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setPage((current) => Math.max(1, current - 1))}
                    disabled={safePage === 1}
                    className="rounded-[6px] border border-slate-300 px-3 py-1.5 text-sm text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    Previous
                  </button>
                  <span className="min-w-16 text-center text-slate-500">
                    Page {safePage} of {pageCount}
                  </span>
                  <button
                    type="button"
                    onClick={() => setPage((current) => Math.min(pageCount, current + 1))}
                    disabled={safePage === pageCount}
                    className="rounded-[6px] border border-slate-300 px-3 py-1.5 text-sm text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    Next
                  </button>
                </div>
              </div>
            </div>
          )}
        </section>
      </main>

      {selected && (
        <div className="fixed inset-0 z-20 flex justify-end bg-slate-900/20" role="presentation" onClick={() => setSelected(null)}>
          <aside
            role="dialog"
            aria-modal="true"
            aria-label={selected.kind === 'clean' ? 'Sample details' : 'Rejected row details'}
            className="h-full w-full max-w-xl overflow-y-auto border-l border-slate-200 bg-white p-6 shadow-xl"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 pb-4">
              <div>
                <p className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">
                  {selected.kind === 'clean' ? 'Clean sample' : 'Rejected row'}
                </p>
                <h2 className="mt-2 text-xl font-semibold text-[#111111]">
                  {selected.kind === 'clean' ? selected.row.sample_id : selected.row.sample_id || 'No sample ID'}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="rounded-[6px] border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#1a1a1a]"
              >
                Close details
              </button>
            </div>

            <dl className="mt-4">
              {selected.kind === 'clean' ? (
                <>
                  <DetailField label="Sample ID" value={selected.row.sample_id} />
                  <DetailField label="Subject ID" value={selected.row.subject_id} />
                  <DetailField label="Collection date" value={selected.row.collection_date} />
                  <DetailField label="Collection time" value={selected.row.collection_time} />
                  <DetailField label="Dose (mg)" value={selected.row.dose_mg} />
                  <DetailField label="Cohort" value={selected.row.cohort} />
                  <DetailField label="Age" value={selected.row.age} />
                  <DetailField label="Sex" value={formatSex(selected.row.sex)} />
                  <DetailField label="Response" value={formatResponse(selected.row.response)} />
                  <DetailField label="Site" value={selected.row.site} />
                  <DetailField label="Site notes" value={selected.row.site_notes} />
                </>
              ) : (
                <>
                  <DetailField label="Source file" value={selected.row.source_file} />
                  <DetailField label="Row number" value={selected.row.row_number} />
                  <DetailField label="Original sample ID" value={selected.row.sample_id} />
                  <DetailField label="Reason" value={selected.row.reason} />
                </>
              )}
            </dl>
          </aside>
        </div>
      )}
    </div>
  )
}
