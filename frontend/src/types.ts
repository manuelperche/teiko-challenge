export type CleanSample = {
  sample_id: string
  subject_id: string
  collection_date: string
  collection_time: string
  dose_mg: number
  cohort: string
  age: number
  sex: string
  response: string
  site: string
  site_notes: string
}

export type RejectedRow = {
  source_file: string
  row_number: number
  sample_id: string
  reason: string
}

export type TabKey = 'clean' | 'rejected'
