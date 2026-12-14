import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  CircleSlash,
  Clock,
  Database,
  RefreshCw,
  Server,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { apiClient } from '@/api/client'
import { energyApi, type LocalOffersStatus } from '@/api/energy'
import { pdlApi } from '@/api/pdl'
import { syncApi, type SyncScheduledRun, type SyncStatus } from '@/api/sync'

/**
 * Page « Santé » : état global du système (mode client).
 *
 * Affiche d'un coup d'œil ce qui est OK ou NOK :
 * - verdict global (tout s'est bien passé ?) agrégé des cartes ci-dessous
 * - réponse du backend (/ping)
 * - planificateur de synchro (prochain passage + bilan du dernier, via /sync/status)
 * - rafraîchissement local des offres (MED-165, via /energy/offers/local-status)
 * - PDL configurés (via /pdl) et prochain appel par PDL / type de donnée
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

function StatusIcon({ status }: { status: HealthStatus }) {
  if (status === 'ok') return <CheckCircle2 className="w-5 h-5 text-emerald-500" />
  if (status === 'degraded') return <AlertTriangle className="w-5 h-5 text-amber-500" />
  if (status === 'error') return <XCircle className="w-5 h-5 text-red-500" />
  return <CircleSlash className="w-5 h-5 text-gray-400" />
}

function formatRelative(iso: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  const diff = Date.now() - date.getTime()
  if (Number.isNaN(diff)) return '—'
  const min = Math.floor(diff / 60000)
  if (min < 0) return `dans ${Math.abs(min)} min`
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

interface ConfiguredPdl {
  usage_point_id: string
  name?: string | null
}

export default function Sante() {
  const [backend, setBackend] = useState<HealthStatus>('unknown')
  const [backendMsg, setBackendMsg] = useState<string>('')
  const [scheduler, setScheduler] = useState<HealthStatus>('unknown')
  const [schedulerMsg, setSchedulerMsg] = useState<string>('')
  const [nextScheduledAt, setNextScheduledAt] = useState<string | null>(null)
  const [lastRun, setLastRun] = useState<SyncScheduledRun | null>(null)
  const [pdls, setPdls] = useState<ConfiguredPdl[]>([])
  const [syncInfo, setSyncInfo] = useState<SyncStatus[]>([])
  const [offresLocales, setOffresLocales] = useState<LocalOffersStatus | null>(null)
  const [offresLocalesErreur, setOffresLocalesErreur] = useState(false)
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

      // 2. PDL configurés (source indépendante des statuts de synchro)
      try {
        const pdlResponse = await pdlApi.list()
        const list = (pdlResponse.data ?? []) as Array<{ usage_point_id: string; name?: string | null }>
        setPdls(list)
      } catch {
        setPdls([])
      }

      // 3. État du scheduler et statuts de synchro (réponse brute, sans { success, data })
      try {
        const sync = await syncApi.getStatus()
        const statuses = sync.pdls ?? []
        setSyncInfo(statuses)
        setNextScheduledAt(sync.next_scheduled_sync_at ?? null)
        setLastRun(sync.last_scheduled_sync ?? null)

        if (sync.last_scheduled_sync && !sync.last_scheduled_sync.success) {
          setScheduler('degraded')
          setSchedulerMsg(
            `Dernier passage en échec : ${sync.last_scheduled_sync.error || 'sans détail'}`
          )
        } else if (sync.next_scheduled_sync_at) {
          setScheduler('ok')
          setSchedulerMsg('Prochain passage planifié')
        } else {
          setScheduler('degraded')
          setSchedulerMsg('Aucun prochain passage planifié')
        }
      } catch {
        setScheduler('error')
        setSchedulerMsg('Impossible de lire le statut de synchro')
        setSyncInfo([])
        setNextScheduledAt(null)
        setLastRun(null)
      }

      // 4. Rafraîchissement local des offres (MED-165) : a-t-il bien tourné ?
      try {
        const response = await energyApi.getLocalOffersStatus()
        if (response.success && response.data) {
          setOffresLocales(response.data)
          setOffresLocalesErreur(false)
        } else {
          setOffresLocales(null)
          setOffresLocalesErreur(true)
        }
      } catch {
        setOffresLocales(null)
        setOffresLocalesErreur(true)
      }
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  // Lignes du tableau : statuts de synchro + PDL configurés sans statut encore créé.
  const syncPdlIds = new Set(syncInfo.map((s) => s.usage_point_id))
  const missingPdls = pdls.filter((p) => !syncPdlIds.has(p.usage_point_id))
  const rowCount =
    syncInfo.reduce((acc, s) => acc + Object.keys(s.sync_types ?? {}).length, 0) + missingPdls.length

  // --- Carte « Offres locales » (MED-165) : le dernier passage de scraping a-t-il réussi ? ---
  const offresEchecs = offresLocales?.providers.filter((p) => !p.success).length ?? 0
  const offresTotal = offresLocales?.providers.length ?? 0
  const offresFermees = Object.values(offresLocales?.closed ?? {}).reduce((acc, n) => acc + n, 0)
  const offresEtat: HealthStatus = offresLocalesErreur
    ? 'error'
    : !offresLocales
      ? 'unknown'
      : !offresLocales.enabled
        ? 'unknown' // grises : les prix viennent de la passerelle, rien à surveiller
        : offresLocales.refreshing
          ? 'degraded'
          : offresLocales.error
            ? 'error'
            : offresEchecs > 0
              ? 'degraded'
              : offresLocales.finished_at
                ? 'ok'
                : 'unknown' // état en mémoire, effacé au démarrage : le passage démarre sous 5 min
  let offresMsg = 'Vérification…'
  if (offresLocalesErreur) offresMsg = 'Statut indisponible'
  else if (offresLocales && !offresLocales.enabled) offresMsg = 'Désactivé — les prix viennent de la passerelle'
  else if (offresLocales?.refreshing) offresMsg = 'Rafraîchissement en cours…'
  else if (offresLocales?.error) offresMsg = `Échec du dernier passage : ${offresLocales.error}`
  else if (offresEchecs > 0) offresMsg = `${offresEchecs} fournisseur(s) en échec sur ${offresTotal}`
  else if (offresLocales?.finished_at) offresMsg = `Dernier passage ${formatRelative(offresLocales.finished_at)}`
  else if (offresLocales?.enabled) offresMsg = 'Pas encore de passage depuis le démarrage'

  // --- Verdict global : tout s'est bien passé ? ---
  const problemes: string[] = []
  if (backend === 'error') problemes.push('Backend API')
  if (scheduler === 'error' || scheduler === 'degraded') problemes.push('Planificateur de synchro')
  if (offresLocalesErreur || (offresLocales?.enabled && (offresEtat === 'error' || offresEtat === 'degraded'))) {
    problemes.push('Offres locales')
  }
  if (!loading && pdls.length === 0) problemes.push('Aucun PDL configuré')
  const verdict: HealthStatus = loading
    ? 'unknown'
    : problemes.length === 0
      ? 'ok'
      : backend === 'error' || scheduler === 'error' || offresEtat === 'error'
        ? 'error'
        : 'degraded'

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

      {/* Verdict global : tout s'est bien passé ? */}
      <div
        data-tour="sante-verdict"
        role="status"
        className={`rounded-lg border p-4 flex items-start gap-3 ${statusColor(verdict)}`}
      >
        {loading ? (
          <RefreshCw size={20} className="animate-spin text-gray-400 flex-shrink-0 mt-0.5" />
        ) : (
          <StatusIcon status={verdict} />
        )}
        <div>
          <p className="text-sm font-semibold">
            {loading
              ? 'Vérification de l’état du système…'
              : verdict === 'ok'
                ? 'Tout est OK'
                : `${problemes.length} anomalie${problemes.length > 1 ? 's' : ''} détectée${problemes.length > 1 ? 's' : ''}`}
          </p>
          {!loading && (
            <p className="text-xs mt-0.5">
              {verdict === 'ok'
                ? 'Backend, planificateur de synchro, offres locales et PDL sont en forme.'
                : `À vérifier : ${problemes.join(' · ')}`}
            </p>
          )}
        </div>
      </div>

      {/* Cartes de statut */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className={`rounded-lg border p-4 ${statusColor(backend)}`}>
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-gray-900 dark:text-white">Backend API</p>
              <p className="text-xs text-gray-500 dark:text-gray-400">{backendMsg}</p>
            </div>
            <ShieldCheck size={24} className="text-gray-500 dark:text-gray-400" />
          </div>
        </div>

        <div className={`rounded-lg border p-4 ${statusColor(scheduler)}`}>
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="text-sm font-medium text-gray-900 dark:text-white">Scheduler de synchro</p>
              <p className="text-xs text-gray-500 dark:text-gray-400 truncate" title={schedulerMsg}>
                {schedulerMsg}
              </p>
              {nextScheduledAt && (
                <p className="text-xs text-gray-600 dark:text-gray-300 mt-1" title={formatAbsolute(nextScheduledAt)}>
                  Prochain : {formatRelative(nextScheduledAt)}
                </p>
              )}
            </div>
            <StatusIcon status={scheduler} />
          </div>
        </div>

        <div className="rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-gray-900 dark:text-white">PDL configurés</p>
              <p className="text-xs text-gray-500 dark:text-gray-400">{pdls.length}</p>
            </div>
            <Database size={24} className="text-gray-500 dark:text-gray-400" />
          </div>
        </div>

        <div className={`rounded-lg border p-4 ${statusColor(offresEtat)}`}>
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="text-sm font-medium text-gray-900 dark:text-white">Offres locales</p>
              <p className="text-xs text-gray-500 dark:text-gray-400 truncate" title={offresMsg}>
                {offresMsg}
              </p>
              {offresLocales?.enabled &&
                offresLocales.finished_at &&
                !offresLocales.refreshing &&
                !offresLocales.error && (
                  <p
                    className="text-xs text-gray-600 dark:text-gray-300 mt-1"
                    title={formatAbsolute(offresLocales.finished_at)}
                  >
                    {offresTotal - offresEchecs} fournisseur(s) rafraîchi(s) · {offresFermees} grille(s) fermée(s)
                  </p>
                )}
            </div>
            <StatusIcon status={offresEtat} />
          </div>
        </div>
      </div>

      {/* Dernier passage du scheduler */}
      {lastRun && (
        <div className="rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4">
          <p className="text-sm font-medium text-gray-900 dark:text-white flex items-center gap-2">
            <Server size={16} /> Dernier passage du scheduler
          </p>
          <div className="mt-2 text-xs text-gray-600 dark:text-gray-300 flex flex-wrap gap-x-6 gap-y-1">
            <span title={formatAbsolute(lastRun.started_at)}>Démarré : {formatRelative(lastRun.started_at)}</span>
            {lastRun.finished_at && (
              <span title={formatAbsolute(lastRun.finished_at)}>Terminé : {formatRelative(lastRun.finished_at)}</span>
            )}
            <span className={lastRun.success ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400'}>
              {lastRun.success ? 'Succès' : 'Échec'}
            </span>
            {lastRun.error && <span className="text-red-500 dark:text-red-400">{lastRun.error}</span>}
          </div>
        </div>
      )}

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
              {loading && rowCount === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-gray-500 dark:text-gray-400">
                    <RefreshCw className="w-5 h-5 animate-spin inline mr-2" />
                    Chargement…
                  </td>
                </tr>
              )}
              {!loading && rowCount === 0 && (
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
                          info.status === 'success'
                            ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-400'
                            : info.status === 'failed'
                              ? 'bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400'
                              : 'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300'
                        }`}
                      >
                        {info.status || '—'}
                      </span>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap text-gray-600 dark:text-gray-400" title={formatAbsolute(info.next_sync_at)}>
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
              {missingPdls.map((pdl) => (
                <tr key={pdl.usage_point_id}>
                  <td className="px-4 py-3 whitespace-nowrap text-gray-900 dark:text-white">
                    {pdl.usage_point_id}
                    {pdl.name && <span className="ml-2 text-xs text-gray-400">{pdl.name}</span>}
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap text-gray-500 dark:text-gray-400">—</td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300">
                      jamais synchronisé
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap text-gray-400">—</td>
                  <td className="px-4 py-3 whitespace-nowrap text-gray-400">—</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="text-xs text-gray-500 dark:text-gray-400 mt-2">
        Le scheduler tourne en arrière-plan toutes les 30 min (6h-9h30), puis à 12h et 18h, avec un délai
        aléatoire pour éviter les rafales (MED-164). Le prochain appel de chaque PDL est calculé après
        chaque passage du scheduler.
        {offresLocales?.enabled &&
          ' Les offres locales sont rafraîchies au démarrage puis chaque nuit vers 5h15 (MED-165).'}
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
