import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'

const samples = [
  {
    sample_id: 'S0002',
    subject_id: 'SUBJ-001',
    collection_date: '2026-03-21',
    collection_time: '10:15',
    dose_mg: 100,
    cohort: 'B',
    age: 45,
    sex: 'M',
    response: 'yes',
    site: 'B',
    site_notes: 'Follow-up visit',
  },
  {
    sample_id: 'S0001',
    subject_id: 'SUBJ-002',
    collection_date: '2026-03-14',
    collection_time: '09:30',
    dose_mg: 50,
    cohort: 'A',
    age: 52,
    sex: 'F',
    response: 'no',
    site: 'A',
    site_notes: '',
  },
]

const rejections = [
  {
    source_file: 'batch_1_site_A.csv',
    row_number: 5,
    sample_id: 'S0003',
    reason: 'missing required field: subject_id',
  },
  {
    source_file: 'batch_2_site_B.csv',
    row_number: 12,
    sample_id: 'S0099',
    reason: 'invalid age: expected value in range 18-90',
  },
]

function jsonResponse(body: unknown, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response)
}

function mockApis(options?: { samples?: unknown; rejections?: unknown; sampleStatus?: number; rejectionStatus?: number }) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = String(input)
    if (url.includes('/api/samples')) {
      return jsonResponse(options?.samples ?? samples, options?.sampleStatus ?? 200)
    }
    if (url.includes('/api/rejections')) {
      return jsonResponse(options?.rejections ?? rejections, options?.rejectionStatus ?? 200)
    }
    return jsonResponse({ detail: 'Not found' }, 404)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('App', () => {
  const originalCreateObjectURL = URL.createObjectURL
  const originalRevokeObjectURL = URL.revokeObjectURL

  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => 'blob:export')
    URL.revokeObjectURL = vi.fn()
  })

  afterEach(() => {
    vi.restoreAllMocks()
    URL.createObjectURL = originalCreateObjectURL
    URL.revokeObjectURL = originalRevokeObjectURL
  })

  it('loads data and shows clean samples by default with counts and tabs', async () => {
    mockApis()
    render(<App />)

    expect(screen.getByText(/loading/i)).toBeInTheDocument()

    expect(await screen.findByText('Sample reconciliation')).toBeInTheDocument()
    expect(screen.getByText('Teiko')).toBeInTheDocument()
    expect(screen.getByText('Loblaw Bio')).toBeInTheDocument()

    expect(screen.getByRole('tab', { name: /clean samples/i })).toHaveTextContent('2')
    expect(screen.getByRole('tab', { name: /rejected rows/i })).toHaveTextContent('2')

    expect(screen.getByRole('columnheader', { name: /sample id/i })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /subject/i })).toBeInTheDocument()
    expect(screen.getByText('S0002')).toBeInTheDocument()
    expect(screen.getByText('S0001')).toBeInTheDocument()
  })

  it('filters clean samples by ID, site, and cohort', async () => {
    const user = userEvent.setup()
    mockApis()
    render(<App />)
    await screen.findByText('S0002')

    await user.type(screen.getByLabelText(/search by sample id/i), 'S0001')
    expect(screen.queryByText('S0002')).not.toBeInTheDocument()
    expect(screen.getByText('S0001')).toBeInTheDocument()

    await user.clear(screen.getByLabelText(/search by sample id/i))
    await user.selectOptions(screen.getByLabelText(/^site$/i), 'B')
    expect(screen.getByText('S0002')).toBeInTheDocument()
    expect(screen.queryByText('S0001')).not.toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText(/^site$/i), 'all')
    await user.selectOptions(screen.getByLabelText(/cohort/i), 'A')
    expect(screen.getByText('S0001')).toBeInTheDocument()
    expect(screen.queryByText('S0002')).not.toBeInTheDocument()
  })

  it('shows rejected rows with original fields and source file filter', async () => {
    const user = userEvent.setup()
    mockApis()
    render(<App />)
    await screen.findByText('S0002')

    await user.click(screen.getByRole('tab', { name: /rejected rows/i }))

    expect(screen.getByRole('columnheader', { name: /source file/i })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /row number/i })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /reason/i })).toBeInTheDocument()
    expect(screen.getAllByText('batch_1_site_A.csv').length).toBeGreaterThan(0)
    expect(screen.getByText('missing required field: subject_id')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText(/source file/i), 'batch_2_site_B.csv')
    expect(screen.queryByRole('cell', { name: 'batch_1_site_A.csv' })).not.toBeInTheDocument()
    expect(screen.getByRole('cell', { name: 'batch_2_site_B.csv' })).toBeInTheDocument()
  })

  it('opens an accessible details panel and supports keyboard selection and close', async () => {
    const user = userEvent.setup()
    mockApis()
    render(<App />)
    await screen.findByText('S0002')

    const row = screen.getByRole('row', { name: /S0002/ })
    await user.click(row)

    const dialog = await screen.findByRole('dialog', { name: /sample details/i })
    expect(within(dialog).getAllByText('S0002').length).toBeGreaterThan(0)
    expect(within(dialog).getByText('SUBJ-001')).toBeInTheDocument()
    expect(within(dialog).getByText('2026-03-21')).toBeInTheDocument()
    expect(within(dialog).getByText('10:15')).toBeInTheDocument()
    expect(within(dialog).getByText('100')).toBeInTheDocument()
    expect(within(dialog).getByText('Follow-up visit')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /close details/i }))
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: /sample details/i })).not.toBeInTheDocument()
    })

    const otherRow = screen.getByRole('row', { name: /S0001/ })
    otherRow.focus()
    await user.keyboard('{Enter}')
    const reopened = await screen.findByRole('dialog', { name: /sample details/i })
    expect(within(reopened).getAllByText('S0001').length).toBeGreaterThan(0)
  })

  it('exports the current view as CSV', async () => {
    const user = userEvent.setup()
    mockApis()
    render(<App />)
    await screen.findByText('S0002')

    await user.selectOptions(screen.getByLabelText(/^site$/i), 'A')

    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    await user.click(screen.getByRole('button', { name: /export current view/i }))

    expect(URL.createObjectURL).toHaveBeenCalledTimes(1)
    const blob = (URL.createObjectURL as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as Blob
    const text = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = () => reject(reader.error)
      reader.readAsText(blob)
    })
    expect(text).toContain('Sample ID')
    expect(text).toContain('S0001')
    expect(text).not.toContain('S0002')
    expect(clickSpy).toHaveBeenCalled()
  })

  it('shows missing database guidance when the API reports no DB', async () => {
    mockApis({
      samples: { detail: 'Database not found. Run `make pipeline` to generate samples.db.' },
      sampleStatus: 503,
      rejections: { detail: 'Database not found. Run `make pipeline` to generate samples.db.' },
      rejectionStatus: 503,
    })
    render(<App />)

    expect((await screen.findAllByText(/database not found/i)).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/make pipeline/i).length).toBeGreaterThan(0)
  })

  it('shows an error state and retries', async () => {
    const user = userEvent.setup()
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: false, status: 500, json: async () => ({ detail: 'Server error' }) } as Response)
      .mockResolvedValueOnce({ ok: false, status: 500, json: async () => ({ detail: 'Server error' }) } as Response)
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => samples } as Response)
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => rejections } as Response)
    vi.stubGlobal('fetch', fetchMock)

    render(<App />)
    expect(await screen.findByText(/could not load reconciliation data/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /retry/i }))
    expect(await screen.findByText('S0002')).toBeInTheDocument()
  })
})
