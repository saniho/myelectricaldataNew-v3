import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  Clock,
  Database,
  RefreshCw,
  ShieldCheck,
  Server,
} from 'lucide-react'
import { apiClient } from '@/api/client'
import { syncApi } from '@/api/sync'

/**
 * Page « Santé » : état global du système (mode client).
 *
 * Affiche d'un coup d'œil ce qui est OK ou NOK :
 * - répond du backend (/ping)
 * - état du scheduler de synchro (via /sync/status)
 * - prochain appel par PDL / type de donnée
 *
 * Route: /sante
 */

type HealthStatus = 'ok' | 'degraded' | 'error' | 'unknown'

function statusColor(s: HealthStatus): string {
  switch (s) {
    case 'ok': return 'text-emerald-600 dark:text-emerald-400 border-emerald-200 dark:border-emerald-900/40 bg-emerald-50 dark:bg-emerald-900/10'
    case 'degraded': return 'text-amber-600 dark:text-amber-400 border-amber-200 dark:border-amber-900/40 bg-amber-50 dark:bg-amber-900/10'
    case 'error': return 'text-red-600 dark:text-red-400 border-red-200 dark:border-red-900/40 bg-red-50 dark:bg-red-900/10'
    default: return 'text-gray-600 dark:text-gray-400 border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800'
  }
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

export default function Sante() {
  const [backend, setBackend] = useState<HealthStatus>('unknown')
  const [backendMsg, setBackendMsg] = useState<string>('')
  const [scheduler, setScheduler] = useState<HealthStatus>('unknown')
  const [schedulerMsg, setSchedulerMsg] = useState<string>('')
  const [syncInfo, setSyncInfo] = useState<Array<{
    usage_point_id: string
    sync_types: Record<string, {
      status: string
      last_sync_at: string | null
      next_sync_at: string | null
      error_message: string | null
    }>
  }>>([])
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      // 1. Santé du backend. /ping renvoie directement { status, version, timestamp },
      // pas l'enveloppe standard { success, data }.
      try {
        const ping = (await apiClient.get<{ status: string }>('ping')) as unknown as {
          status?: string
          success?: boolean
        }
        if (ping.status === 'ok' || ping.success === true) {
          setBackend('ok')
          setBackendMsg('Backend répond')
        } else {
          setBackend('error')
          setBackendMsg('Réponse inattendue du backend')
        }
      } catch {
        setBackend('error')
        setBackendMsg('Backend non joignable')
      }

      // 2. État du scheduler via /sync/status
      try {
        const sync = await syncApi.getStatus()
        const pdls = sync.data?.pdls ?? []
        setSyncInfo(pdls)

        if (pdls.length === 0) {
          setScheduler('degraded')
          setSchedulerMsg('Aucun PDL configuré')
        } else {
          // Le scheduler est considéré OK s'il a déjà planifié au moins un prochain appel
          const hasNextSync = pdls.some(
            (p) => Object.values(p.sync_types ?? {}).some((s) => s.next_sync_at)
          )
          const hasError = pdls.some(
            (p) => Object.values(p.sync_types ?? {}).some((s) => s.error_message)
          )
          if (hasError) {
            setScheduler('degraded')
            setSchedulerMsg('Scheduler actif, au moins une erreur de synchro')
          } else if (hasNextSync) {
            setScheduler('ok')
            setSchedulerMsg('Scheduler actif, prochains appels planifiés')
          } else {
            setScheduler('degraded')
            setSchedulerMsg('Scheduler actif, aucun prochain appel encore planifié')
          }
        }
      } catch {
        setScheduler('error')
        setSchedulerMsg('Impossible de lire le statut de synchro')
        setSyncInfo([])
      }
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold mb-2 flex items-center gap-3">
          <Activity className="text-primary-600 dark:text-primary-400" size={32} />
          Santé du système
        </h1>
        <p className="text-gray-600 dark:text-gray-400">
          État des composants et des synchronisations planifiées.
        </p>
      </div>

      {/* Cartes de statut */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <div
          className={`rounded-lg border p-4 ${statusColor(backend)}`}
        >
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-gray-900 dark:text-white">Backend API</p>
              <p className="text-xs text-gray-500 dark:text-gray-400">{backendMsg}</p>
            </div>
            <ShieldCheck size={24} className="text-gray-500 dark:text-gray-400" />
          </div>
        </div>

        <div
          className={`rounded-lg border p-4 ${statusColor(scheduler)}`}
        >
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-gray-900 dark:text-white">Scheduler de synchro</p>
              <p className="text-xs text-gray-500 dark:text-gray-400">{schedulerMsg}</p>
            </div>
            <Server size={24} className="text-gray-500 dark:text-gray-400" />
          </div>
        </div>

        <div className="rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-gray-900 dark:text-white">PDL configurés</p>
              <p className="text-xs text-gray-500 dark:text-gray-400">{syncInfo.length}</p>
            </div>
            <Database size={24} className="text-gray-500 dark:text-gray-400" />
          </div>
        </div>
      </div>

      {/* Détail par PDL */}
      <div className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 overflow-hidden">
        <div className="bg-gray-50 dark:bg-gray-700/50 px-4 py-3">
          <h2 className="text-sm font-semibold text-gray-900 dark:text-white flex items-center gap-2">
            <Clock size={16} /> Prochains appels par PDL
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-gray-50 dark:bg-gray-700/50 text-left text-xs uppercase tracking-wider text-gray-500 dark:text-gray-400 border-b border-gray-100 dark:border-gray-700">
                <th className="px-4 py-3 font-medium">PDL</th>
                <th className="px-4 py-3 font-medium">Type de donnée</th>
                <th className="px-4 py-3 font-medium">Dernier statut</th>
                <th className="px-4 py-3 font-medium">Prochain appel</th>
                <th className="px-4 py-3 font-medium">Erreur</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
              {loading && syncInfo.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-gray-500 dark:text-gray-400">
                    <RefreshCw className="w-5 h-5 animate-spin inline mr-2" />
                    Chargement…
                  </td>
                </tr>
              )}
              {syncInfo.length === 0 && !loading && (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-gray-500 dark:text-gray-400">
                    Aucun PDL trouvé.
                  </td>
                </tr>
              )}
              {syncInfo.map((pdl) =>
                Object.entries(pdl.sync_types ?? {}).map(([type, info]) => (
                  <tr key={`${pdl.usage_point_id}-${type}`}>
                    <td className="px-4 py-3 whitespace-nowrap text-gray-900 dark:text-white">
                      {pdl.usage_point_id}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap text-gray-600 dark:text-gray-300">
                      {type}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold ${
                          info.status?.includes('ok') || info.status?.includes('success')
                            ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-400'
                            : info.status?.includes('error') || info.status?.includes('failed')
                              ? 'bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400'
                              : 'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300'
                        }`}
                      >
                        {info.status || '—'}
                      </span>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap text-gray-600 dark:text-gray-400">
                      {info.next_sync_at ? formatRelative(info.next_sync_at) : '—'}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      {info.error_message ? (
                        <span className="text-xs text-red-500 dark:text-red-400" title={info.error_message}>
                          ⚠
                        </span>
                      ) : (
                        <span className="text-gray-400">—</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="text-xs text-gray-500 dark:text-gray-400 mt-2">
        Le scheduler tourne en arrière-plan toutes les 30 min (6h-9h30), puis à 12h et 18h, avec un délai
        aléatoire pour éviter les rafales (MED-164). Le prochain appel de chaque PDL est calculé après
        chaque passage du scheduler.
      </div>

      <button
        onClick={load}
        disabled={loading}
        className="flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50"
      >
        <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
        Actualiser
      </button>
    </div>
  )
}
