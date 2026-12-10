import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Database,
  FlaskConical,
  Loader2,
  Play,
  XCircle,
} from 'lucide-react'
import { enedisApi } from '@/api/enedis'
import { pdlApi } from '@/api/pdl'
import { useApiDebugStore } from '@/stores/apiDebugStore'
import type { EnedisMeasure } from '@/types/api'

/**
 * Mode test / debug des appels API Enedis (mode client).
 *
 * Choisit un PDL, un endpoint (consommation, production, puissance, contrat…),
 * une période et le paramètre use_cache, puis exécute l'appel réel et affiche
 * le résultat : durée, nombre de points, erreur et JSON brut.
 *
 * Route: /api-test
 */

interface PdlOption {
  usage_point_id: string
  name?: string | null
}

type EndpointKey =
  | 'consumptionDaily'
  | 'consumptionDetail'
  | 'maxPower'
  | 'productionDaily'
  | 'productionDetail'
  | 'contract'
  | 'address'

interface EndpointDef {
  key: EndpointKey
  label: string
  needsDates: boolean
}

const ENDPOINTS: EndpointDef[] = [
  { key: 'consumptionDaily', label: 'Consommation journalière', needsDates: true },
  { key: 'consumptionDetail', label: 'Consommation détaillée (courbe de charge)', needsDates: true },
  { key: 'maxPower', label: 'Puissance maximale', needsDates: true },
  { key: 'productionDaily', label: 'Production journalière', needsDates: true },
  { key: 'productionDetail', label: 'Production détaillée', needsDates: true },
  { key: 'contract', label: 'Contrat', needsDates: false },
  { key: 'address', label: 'Adresse', needsDates: false },
]

function isoDaysAgo(days: number): string {
  const date = new Date()
  date.setUTCDate(date.getUTCDate() - days)
  return date.toISOString().slice(0, 10)
}

function errorMessage(error: unknown): string {
  const detail = (error as {
    response?: { status?: number; data?: { detail?: string; error?: { message?: string } } }
  })?.response
  if (detail?.data?.detail) return `${detail.status ? `${detail.status} — ` : ''}${detail.data.detail}`
  if (detail?.data?.error?.message) {
    return `${detail.status ? `${detail.status} — ` : ''}${detail.data.error.message}`
  }
  if (detail?.status) return `Erreur HTTP ${detail.status}`
  return error instanceof Error ? error.message : 'Erreur inconnue'
}

interface TestResult {
  durationMs: number
  response: unknown
}

export default function ApiTest() {
  const { useCacheDefault } = useApiDebugStore()
  const [pdls, setPdls] = useState<PdlOption[]>([])
  const [pdl, setPdl] = useState('')
  const [endpoint, setEndpoint] = useState<EndpointKey>('consumptionDaily')
  const [start, setStart] = useState(() => isoDaysAgo(7))
  const [end, setEnd] = useState(() => isoDaysAgo(1))
  const [useCache, setUseCache] = useState(useCacheDefault)
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<TestResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    pdlApi
      .list()
      .then((response) => {
        const list = (response.data ?? []) as PdlOption[]
        if (!active) return
        setPdls(list)
        if (list.length > 0) setPdl((current) => current || list[0].usage_point_id)
      })
      .catch(() => {
        if (active) setError('Impossible de charger la liste des PDL.')
      })
    return () => {
      active = false
    }
  }, [])

  const endpointDef = useMemo(
    () => ENDPOINTS.find((item) => item.key === endpoint) ?? ENDPOINTS[0],
    [endpoint]
  )

  const run = useCallback(async () => {
    setLoading(true)
    setResult(null)
    setError(null)
    const startedAt = performance.now()
    try {
      let response
      if (endpoint === 'contract') {
        response = await enedisApi.getContract(pdl, useCache)
      } else if (endpoint === 'address') {
        response = await enedisApi.getAddress(pdl, useCache)
      } else {
        const params = { start, end, use_cache: useCache }
        switch (endpoint) {
          case 'consumptionDaily':
            response = await enedisApi.getConsumptionDaily(pdl, params)
            break
          case 'consumptionDetail':
            response = await enedisApi.getConsumptionDetail(pdl, params)
            break
          case 'maxPower':
            response = await enedisApi.getMaxPower(pdl, params)
            break
          case 'productionDaily':
            response = await enedisApi.getProductionDaily(pdl, params)
            break
          case 'productionDetail':
            response = await enedisApi.getProductionDetail(pdl, params)
            break
        }
      }
      setResult({ durationMs: Math.round(performance.now() - startedAt), response })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [endpoint, pdl, start, end, useCache])

  const measure = result?.response as
    | { data?: EnedisMeasure; success?: boolean; error?: { message?: string } }
    | undefined
  const pointsCount = measure?.data?.grandeur?.reduce(
    (sum, grandeur) => sum + (grandeur.points?.length ?? 0),
    0
  )
  const success = measure?.success !== false
  const rawJson = result ? JSON.stringify(result.response, null, 2) : ''

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold mb-2 flex items-center gap-3">
          <FlaskConical className="text-primary-600 dark:text-primary-400" size={32} />
          Test des appels API
        </h1>
        <p className="text-gray-600 dark:text-gray-400">
          Exécutez un appel réel vers Enedis (via la passerelle) et inspectez la réponse, avec ou sans cache.
        </p>
      </div>

      <div className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-4 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="api-test-pdl" className="block text-sm font-medium mb-1">
              PDL
            </label>
            <select
              id="api-test-pdl"
              value={pdl}
              onChange={(event) => setPdl(event.target.value)}
              className="px-3 py-2 rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 text-sm w-full"
            >
              {pdls.length === 0 && <option value="">Aucun PDL</option>}
              {pdls.map((item) => (
                <option key={item.usage_point_id} value={item.usage_point_id}>
                  {item.usage_point_id}
                  {item.name ? ` — ${item.name}` : ''}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="api-test-endpoint" className="block text-sm font-medium mb-1">
              Type d'appel
            </label>
            <select
              id="api-test-endpoint"
              value={endpoint}
              onChange={(event) => setEndpoint(event.target.value as EndpointKey)}
              className="px-3 py-2 rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 text-sm w-full"
            >
              {ENDPOINTS.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {endpointDef.needsDates && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="api-test-start" className="block text-sm font-medium mb-1">
                Début
              </label>
              <input
                id="api-test-start"
                type="date"
                value={start}
                onChange={(event) => setStart(event.target.value)}
                className="px-3 py-2 rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 text-sm w-full"
              />
            </div>
            <div>
              <label htmlFor="api-test-end" className="block text-sm font-medium mb-1">
                Fin (incluse)
              </label>
              <input
                id="api-test-end"
                type="date"
                value={end}
                onChange={(event) => setEnd(event.target.value)}
                className="px-3 py-2 rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 text-sm w-full"
              />
            </div>
          </div>
        )}

        <label className="flex items-start gap-3 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={useCache}
            onChange={(event) => setUseCache(event.target.checked)}
            className="mt-0.5 rounded border-gray-300 text-sky-600 focus:ring-sky-500"
          />
          <span>
            <span className="block text-sm font-medium text-gray-900 dark:text-white">
              <Database size={14} className="inline mr-1" />
              use_cache = {useCache ? 'true' : 'false'}
            </span>
            <span className="block text-xs text-gray-500 dark:text-gray-400">
              {useCache
                ? 'Données servies par le cache passerelle (quota avec cache).'
                : 'Données fraîches Enedis (quota sans cache, 50 appels/jour). Le contrat et l’adresse restent servis par le cache jusqu’à 24 h.'}
            </span>
          </span>
        </label>

        {!useCache && (
          <div className="flex items-start gap-2 rounded-lg border border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-900/20 p-3 text-sm text-amber-800 dark:text-amber-200">
            <AlertTriangle size={18} className="shrink-0 mt-0.5" />
            Cet appel consomme le quota « sans cache » et peut atteindre la limite Enedis.
          </div>
        )}

        <button
          type="button"
          onClick={run}
          disabled={loading || !pdl}
          className="inline-flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50"
        >
          {loading ? <Loader2 size={16} className="animate-spin" /> : <Play size={16} />}
          {loading ? 'Appel en cours…' : 'Tester l’appel'}
        </button>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-900/20 p-4 text-red-800 dark:text-red-200">
          <XCircle size={20} className="shrink-0 mt-0.5" />
          <div>
            <p className="font-medium">Échec de l’appel</p>
            <p className="text-sm break-words">{error}</p>
          </div>
        </div>
      )}

      {result && (
        <div className="space-y-4">
          <div
            className={`rounded-lg border p-4 ${
              success
                ? 'border-emerald-200 dark:border-emerald-900/40 bg-emerald-50 dark:bg-emerald-900/10'
                : 'border-red-200 dark:border-red-900/40 bg-red-50 dark:bg-red-900/10'
            }`}
          >
            <div className="flex items-center gap-2 font-medium text-gray-900 dark:text-white">
              {success ? (
                <CheckCircle2 size={18} className="text-emerald-500" />
              ) : (
                <XCircle size={18} className="text-red-500" />
              )}
              {success ? 'Appel réussi' : 'Réponse en erreur'}
            </div>
            <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-sm text-gray-600 dark:text-gray-300">
              <span className="inline-flex items-center gap-1">
                <Clock size={14} /> {result.durationMs} ms
              </span>
              <span className="inline-flex items-center gap-1">
                <Database size={14} /> {pointsCount ?? 0} point(s)
              </span>
              <span>
                use_cache = <strong>{String(useCache)}</strong>
              </span>
              {measure?.error?.message && (
                <span className="text-red-600 dark:text-red-400">{measure.error.message}</span>
              )}
            </div>
          </div>

          <details className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700">
            <summary className="px-4 py-3 cursor-pointer text-sm font-medium text-gray-900 dark:text-white">
              Réponse JSON brute
            </summary>
            <pre className="px-4 pb-4 text-xs overflow-auto max-h-[32rem] text-gray-700 dark:text-gray-300">
              {rawJson}
            </pre>
          </details>
        </div>
      )}
    </div>
  )
}
