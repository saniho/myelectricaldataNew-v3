/**
 * API « Logs » : état des connexions aux APIs (mode client).
 *
 * Une ligne par type d'appel : dernier code de réponse HTTP, durée, erreur,
 * plus les statuts des exports configurés (Home Assistant, MQTT, VictoriaMetrics).
 */

import { apiClient } from './client'

export interface ApiStatusCall {
  key: string
  label: string
  group: string
  method: string
  endpoint: string
  status_code: number | null
  ok: boolean | null
  last_at: string | null
  duration_ms: number | null
  error: string | null
  count: number
  /** Exports uniquement : configuration activée */
  enabled?: boolean
  /** Exports uniquement : statut texte (success, failed…) */
  status?: string | null
}

export interface ApiStatusResponse {
  calls: ApiStatusCall[]
  tracked_at: string
  started_at: string
}

export const apiStatusApi = {
  get: () => apiClient.get<ApiStatusResponse>('api-status'),
}

export default apiStatusApi
