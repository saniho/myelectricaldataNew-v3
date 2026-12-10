import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileText,
  RefreshCw,
  Server,
  XCircle,
  CircleSlash,
} from 'lucide-react'
import { apiStatusApi, type ApiStatusCall, type ApiStatusResponse } from '@/api/apiStatus'
import { syncApi } from '@/api/sync'

/**
 * Page « Logs » : état des connexions aux APIs (mode client).
 *
 * Une ligne par type d'appel : dernier code de réponse HTTP (200, 400…),
 * durée, groupe et éventuelle erreur. Ajoute la date du prochain appel et la
 * période de données disponibles (historique), issues du statut de synchronisation.
 * Les exports configurés (Home Assistant, MQTT, VictoriaMetrics) apparaissent
 * comme des lignes supplémentaires.
 *
 * Route: /logs
 */

type StatusKind = 'ok' | 'error' | 'warning' | 'idle'

function statusKind(call: ApiStatusCall): StatusKind {
  if (call.ok === true) return 'ok'
  if (call.ok === false) {
    // 4xx « attendu » (quota, droits) : avertissement ; 5xx / réseau : erreur
    if (call.status_code && call.status_code < 500) return 'warning'
    return 'error'
  }
  return 'idle'
}

function StatusIcon({ kind }: { kind: StatusKind }) {
  if (kind === 'ok') return <CheckCircle2 className="w-5 h-5 text-emerald-500" />
  if (kind === 'warning') return <AlertTriangle className="w-5 h-5 text-amber-500" />
  if (kind === 'error') return <XCircle className="w-5 h-5 text-red-500" />
  return <CircleSlash className="w-5 h-5 text-gray-400" />
}

function codeBadgeClass(code: number | null): string {
  if (code === null) return 'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300'
  if (code >= 200 && code < 300) return 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-400'
  if (code >= 300 && code < 400) return 'bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400'
  if (code >= 400 && code < 500) return 'bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400'
  return 'bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400'
}

function formatRelative(iso: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  const diff = Date.now() - date.getTime()
  if (Number.isNaN(diff)) return '—'
  const min = Math.floor(diff / 60000)
  if (min < 1) return "à l'instant"
  if (min < 60) return `il y a ${min} min`
  const hours = Math.floor(min / 60)
  if (hours < 24) return `il y a ${hours} h`
  const days = Math.floor(hours / 24)
  if (days < 7) return `il y a ${days} j`
  return date.toLocaleDateString('fr-FR')
}

function formatAbsolute(iso: string | null): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('fr-FR')
}

/**
 * Statut de synchronisation par type de sync (agrégé sur tous les PDL).
 */
interface SyncInfo {
  /** Prochain appel planifié (le plus proche parmi tous les PDL) */
  nextSyncAt: string | null
  /** Première donnée disponible (historique) */
  oldestData: string | null
  /** Dernière donnée disponible */
  newestData: string | null
  /** Message d'erreur de synchro, le cas échéant */
  error: string | null
}

/**
 * Libellé d'appel (colonne « Type d'appel ») → clé de sync_type dans /sync/status.
 */
const LABEL_TO_SYNC_TYPE: Record<string, string> = {
  'Consommation journalière': 'consumption_daily',
  'Consommation détaillée': 'consumption_detailed',
  'Production journalière': 'production_daily',
  'Production détaillée': 'production_detailed',
  'Puissance maximale': 'max_power_daily',
}

function buildSyncInfo(
  pdls: Array<{
    sync_types: Record<string, { next_sync_at: string | null; oldest_data_date: string | null; newest_data_date: string | null; error_message: string | null }>
  }>,
): Record<string, SyncInfo> {
  const info: Record<string, SyncInfo> = {}
  for (const pdl of pdls) {
    for (const [syncType, status] of Object.entries(pdl.sync_types ?? {})) {
      const cur = info[syncType] ?? { nextSyncAt: null, oldestData: null, newestData: null, error: null }
      // Prochain appel : on garde la date la plus proche (min)
      if (status.next_sync_at) {
        if (!cur.nextSyncAt || new Date(status.next_sync_at) < new Date(cur.nextSyncAt)) {
          cur.nextSyncAt = status.next_sync_at
        }
      }
      // Historique : borne minimale et maximale sur tous les PDL
      if (status.oldest_data_date) {
        if (!cur.oldestData || new Date(status.oldest_data_date) < new Date(cur.oldestData)) {
          cur.oldestData = status.oldest_data_date
        }
      }
      if (status.newest_data_date) {
        if (!cur.newestData || new Date(status.newest_data_date) > new Date(cur.newestData)) {
          cur.newestData = status.newest_data_date
        }
      }
      if (status.error_message) cur.error = status.error_message
      info[syncType] = cur
    }
  }
  return info
}

export default function Logs() {
  const [data, setData] = useState<ApiStatusResponse | null>(null)
  const [syncInfo, setSyncInfo] = useState<Record<string, SyncInfo>>({})
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [groupFilter, setGroupFilter] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<'all' | StatusKind>('all')

  const load = useCallback(async (initial = false) => {
    if (initial) setLoading(true)
    else setRefreshing(true)
    try {
      const [statusResponse, syncRaw] = await Promise.all([
        apiStatusApi.get(),
        syncApi.getStatus().catch(() => null),
      ])

      if (statusResponse.success && statusResponse.data) {
        setData(statusResponse.data)
        setError(null)
      } else {
        setError(statusResponse.error?.message || 'Impossible de lire le statut des APIs')
      }

      const pdls = syncRaw?.pdls ?? []
      setSyncInfo(buildSyncInfo(pdls))
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Erreur réseau'
      setError(message)
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    load(true)
  }, [load])

  useEffect(() => {
    if (!autoRefresh) return
    const id = window.setInterval(() => load(false), 15000)
    return () => window.clearInterval(id)
  }, [autoRefresh, load])

  const calls = data?.calls ?? []

  const groups = useMemo(() => {
    const set = new Set<string>()
    calls.forEach((c) => set.add(c.group || 'Autre'))
    return Array.from(set).sort()
  }, [calls])

  const filtered = useMemo(() => {
    return calls.filter((c) => {
      if (groupFilter !== 'all' && (c.group || 'Autre') !== groupFilter) return false
      if (statusFilter !== 'all' && statusKind(c) !== statusFilter) return false
      return true
    })
  }, [calls, groupFilter, statusFilter])

  const summary = useMemo(() => {
    let ok = 0
    let warning = 0
    let failed = 0
    for (const c of calls) {
      const k = statusKind(c)
      if (k === 'ok') ok += 1
      else if (k === 'warning') warning += 1
      else if (k === 'error') failed += 1
    }
    return { ok, warning, failed, total: calls.length }
  }, [calls])

  return (
    <div className="space-y-6">
      {/* En-tête */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="text-3xl font-bold mb-2 flex items-center gap-3">
            <FileText className="text-primary-600 dark:text-primary-400" size={32} />
            Logs des APIs
          </h1>
          <p className="text-gray-600 dark:text-gray-400">
            État des connexions et dernier code de réponse pour chaque type d'appel (200, 400, 429, 502…),
            avec la date du prochain appel et la période de données disponibles.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-400 select-none">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              className="rounded border-gray-300 text-primary-600 focus:ring-primary-500"
            />
            Auto (15 s)
          </label>
          <button
            onClick={() => load(false)}
            disabled={refreshing}
            className="flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} />
            Actualiser
          </button>
        </div>
      </div>

      {/* Résumé */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4">
          <div className="flex items-center gap-2 text-gray-500 dark:text-gray-400 text-sm">
            <Server className="w-4 h-4" /> Types d'appel
          </div>
          <div className="mt-1 text-2xl font-bold text-gray-900 dark:text-white">{summary.total}</div>
        </div>
        <div className="rounded-lg border border-emerald-200 dark:border-emerald-900/40 bg-emerald-50 dark:bg-emerald-900/10 p-4">
          <div className="flex items-center gap-2 text-emerald-600 dark:text-emerald-400 text-sm">
            <CheckCircle2 className="w-4 h-4" /> OK
          </div>
          <div className="mt-1 text-2xl font-bold text-emerald-700 dark:text-emerald-400">{summary.ok}</div>
        </div>
        <div className="rounded-lg border border-amber-200 dark:border-amber-900/40 bg-amber-50 dark:bg-amber-900/10 p-4">
          <div className="flex items-center gap-2 text-amber-600 dark:text-amber-400 text-sm">
            <AlertTriangle className="w-4 h-4" /> Avertissements
          </div>
          <div className="mt-1 text-2xl font-bold text-amber-700 dark:text-amber-400">{summary.warning}</div>
        </div>
        <div className="rounded-lg border border-red-200 dark:border-red-900/40 bg-red-50 dark:bg-red-900/10 p-4">
          <div className="flex items-center gap-2 text-red-600 dark:text-red-400 text-sm">
            <XCircle className="w-4 h-4" /> Erreurs
          </div>
          <div className="mt-1 text-2xl font-bold text-red-700 dark:text-red-400">{summary.failed}</div>
        </div>
      </div>

      {/* Filtres */}
      <div className="flex flex-wrap items-center gap-3">
        <select
          value={groupFilter}
          onChange={(e) => setGroupFilter(e.target.value)}
          className="px-3 py-2 rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 text-sm"
        >
          <option value="all">Tous les groupes</option>
          {groups.map((g) => (
            <option key={g} value={g}>{g}</option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
          className="px-3 py-2 rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-800 text-sm"
        >
          <option value="all">Tous les statuts</option>
          <option value="ok">OK</option>
          <option value="warning">Avertissements</option>
          <option value="error">Erreurs</option>
          <option value="idle">Inactifs</option>
        </select>
        {data?.tracked_at && (
          <span className="text-xs text-gray-500 dark:text-gray-400">
            Relevé : {new Date(data.tracked_at).toLocaleTimeString('fr-FR')}
          </span>
        )}
      </div>

      {/* Erreur */}
      {error && (
        <div className="rounded-lg border border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-900/20 p-4 text-red-800 dark:text-red-200">
          {error}
        </div>
      )}

      {/* Tableau */}
      <div className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-gray-50 dark:bg-gray-700/50 text-left text-xs uppercase tracking-wider text-gray-500 dark:text-gray-400">
                <th className="px-4 py-3 font-medium">Type d'appel</th>
                <th className="px-4 py-3 font-medium">Statut</th>
                <th className="px-4 py-3 font-medium">Code</th>
                <th className="px-4 py-3 font-medium">Dernier appel</th>
                <th className="px-4 py-3 font-medium">Prochain appel</th>
                <th className="px-4 py-3 font-medium">Période de données</th>
                <th className="px-4 py-3 font-medium">Durée</th>
                <th className="px-4 py-3 font-medium">Endpoint</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
              {loading && calls.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-gray-500 dark:text-gray-400">
                    <RefreshCw className="w-5 h-5 animate-spin inline mr-2" />
                    Chargement…
                  </td>
                </tr>
              )}
              {!loading && filtered.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-gray-500 dark:text-gray-400">
                    Aucun appel enregistré pour ces filtres. Les lignes apparaissent au fil des appels à la passerelle.
                  </td>
                </tr>
              )}
              {filtered.map((call) => {
                const kind = statusKind(call)
                const syncType = LABEL_TO_SYNC_TYPE[call.label]
                const info = syncType ? syncInfo[syncType] : null
                return (
                  <tr key={call.key} className="hover:bg-gray-50 dark:hover:bg-gray-700/30">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        <Activity className="w-4 h-4 text-gray-400 shrink-0" />
                        <div className="min-w-0">
                          <div className="font-medium text-gray-900 dark:text-white truncate">{call.label}</div>
                          <div className="text-xs text-gray-500 dark:text-gray-400">
                            <span className="inline-block px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-700 mr-1">
                              {call.group || 'Autre'}
                            </span>
                            {call.method}
                            {call.enabled === false && (
                              <span className="ml-2 text-gray-400">(désactivé)</span>
                            )}
                          </div>
                          {(call.error || (info?.error && syncType)) && (
                            <div className="text-xs text-red-500 dark:text-red-400 mt-0.5 truncate max-w-[28rem]" title={(call.error || info?.error) ?? undefined}>
                              {call.error || info?.error}
                            </div>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <StatusIcon kind={kind} />
                        <span className="capitalize text-gray-700 dark:text-gray-300">
                          {kind === 'ok' ? 'OK' : kind === 'warning' ? 'Avertissement' : kind === 'error' ? 'Erreur' : 'Inactif'}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      {call.status_code !== null ? (
                        <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold ${codeBadgeClass(call.status_code)}`}>
                          {call.status_code}
                        </span>
                      ) : call.status ? (
                        <span className="text-xs font-medium text-gray-600 dark:text-gray-300">{call.status}</span>
                      ) : (
                        <span className="text-gray-400">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap text-gray-600 dark:text-gray-400" title={formatAbsolute(call.last_at)}>
                      <span className="inline-flex items-center gap-1">
                        <Clock className="w-3.5 h-3.5" />
                        {formatRelative(call.last_at)}
                      </span>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      {info?.nextSyncAt ? (
                        <span className="inline-flex items-center gap-1 text-gray-600 dark:text-gray-400" title={formatAbsolute(info.nextSyncAt)}>
                          <Clock className="w-3.5 h-3.5" />
                          {formatRelative(info.nextSyncAt)}
                        </span>
                      ) : syncType ? (
                        <span className="text-gray-400 text-xs">—</span>
                      ) : (
                        <span className="text-gray-400 text-xs">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap text-gray-600 dark:text-gray-400" title={info?.oldestData && info?.newestData ? `${formatAbsolute(info.oldestData!)} → ${formatAbsolute(info.newestData!)}` : undefined}>
                      {info?.oldestData && info?.newestData ? (
                        <span className="text-xs truncate max-w-[16rem]">
                          {new Date(info.oldestData).toLocaleDateString('fr-FR')} →{' '}
                          {new Date(info.newestData).toLocaleDateString('fr-FR')}
                        </span>
                      ) : (
                        <span className="text-gray-400 text-xs">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap text-gray-600 dark:text-gray-400">
                      {call.duration_ms !== null ? `${call.duration_ms} ms` : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <code className="text-xs font-mono text-gray-500 dark:text-gray-400 bg-gray-100 dark:bg-gray-700 px-2 py-0.5 rounded">
                        {call.endpoint || '—'}
                      </code>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Légende */}
      <div className="text-sm text-gray-600 dark:text-gray-400">
        <p className="mb-2 font-medium">Lecture des codes de réponse :</p>
        <ul className="grid gap-1 sm:grid-cols-3">
          <li className="flex items-center gap-2"><span className="inline-block w-3 h-3 rounded-full bg-emerald-500" /> 2xx : succès</li>
          <li className="flex items-center gap-2"><span className="inline-block w-3 h-3 rounded-full bg-amber-500" /> 4xx : refus / quota (400, 401, 403, 404, 429)</li>
          <li className="flex items-center gap-2"><span className="inline-block w-3 h-3 rounded-full bg-red-500" /> 5xx : passerelle ou réseau indisponible</li>
        </ul>
        <p className="mt-3 font-medium">Prochain appel :</p>
        <p className="text-xs">
          Date de la prochaine synchronisation planifiée pour ce type de données (consommation / production
          journalière et détaillée, puissance maximale). « — » si aucune synchro n'est configurée.
        </p>
      </div>
    </div>
  )
}
