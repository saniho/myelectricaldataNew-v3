/**
 * MQTT Export Page (Client Mode Only)
 *
 * Dedicated page for configuring MQTT export with custom topics.
 * Sends electricity data to any MQTT broker with configurable topic structure.
 */

import { useState, useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from '@/stores/notificationStore'
import {
  exportApi,
  ExportConfig,
  ExportConfigCreate,
  MQTTConfig,
  ExportMetricsData,
  ReinjectRequest,
} from '@/api/export'
import { exportConfigsQueryKey, exportConfigsQueryOptions } from '@/api/exportQueries'
import { pdlApi } from '@/api/pdl'
import {
  Radio,
  Save,
  TestTube,
  RefreshCw,
  ToggleLeft,
  ToggleRight,
  AlertCircle,
  CheckCircle,
  Clock,
  Play,
  Settings,
  Wifi,
  Lock,
  MessageSquare,
  Send,
} from 'lucide-react'
import MetricsSection from '@/components/MetricsSection'
import { getRuntimeDefaults } from '@/utils/runtimeDefaults'

// Topics publies par l'export MQTT (run_full_export de l'API), meme liste que
// docs/local-client/integrations/mqtt.md. Le quotidien et la courbe de charge
// ne sont pas publies automatiquement : ils ne partent vers le broker que par
// la reinjection ponctuelle de l'ecran (carte « Reinjection de valeurs »).
const MQTT_TOPICS: { path: string; note?: string }[] = [
  { path: '<pdl>/consumption/stats', note: 'totaux, + HP/HC si contrat heures creuses' },
  { path: '<pdl>/production/stats' },
  { path: '<pdl>/power/stats' },
  { path: 'tempo/today' },
  { path: 'tempo/tomorrow' },
  { path: 'tempo/remaining' },
  { path: 'zen_flex/today' },
  { path: 'zen_flex/tomorrow' },
  { path: 'ecowatt/today' },
  { path: 'status' },
]

/** Date ISO (YYYY-MM-DD) décalée de `days` jours par rapport à aujourd'hui */
function isoDaysAgo(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() - days)
  return d.toISOString().slice(0, 10)
}

export default function MQTT() {
  const runtimeDefaults = getRuntimeDefaults()
  const queryClient = useQueryClient()

  // State
  const [isEditing, setIsEditing] = useState(false)
  const [testingConfig, setTestingConfig] = useState(false)
  const [metricsData, setMetricsData] = useState<ExportMetricsData | null>(null)
  const [metricsLoading, setMetricsLoading] = useState(false)

  // Form state
  const [formEnabled, setFormEnabled] = useState(true)
  const [formIntervalMinutes, setFormIntervalMinutes] = useState<number | null>(30)

  // MQTT config
  const [mqttBroker, setMqttBroker] = useState(runtimeDefaults.mqttBroker)
  const [mqttPort, setMqttPort] = useState(runtimeDefaults.mqttPort)
  const [mqttUsername, setMqttUsername] = useState('')
  const [mqttPassword, setMqttPassword] = useState('')
  const [mqttTls, setMqttTls] = useState(false)
  const [topicPrefix, setTopicPrefix] = useState(runtimeDefaults.topicPrefix)
  const [qos, setQos] = useState(0)
  const [retain, setRetain] = useState(true)

  // Réinjection ponctuelle : valeurs déjà en base → broker (bouton manuel)
  const [reinjectPdl, setReinjectPdl] = useState('')
  const [reinjectType, setReinjectType] = useState<'consumption' | 'production'>('consumption')
  const [reinjectGranularity, setReinjectGranularity] = useState<'daily' | 'detailed'>('daily')
  const [reinjectStart, setReinjectStart] = useState(() => isoDaysAgo(6))
  const [reinjectEnd, setReinjectEnd] = useState(() => isoDaysAgo(0))

  // Query existing config
  const { data: configsResponse, isLoading } = useQuery(exportConfigsQueryOptions())

  // Query PDLs (liste déroulante de la réinjection)
  const { data: pdlsResponse } = useQuery({
    queryKey: ['pdls'],
    queryFn: () => pdlApi.list(),
  })

  // En mode client la réponse est un tableau, en mode serveur { success, data }
  const pdls = Array.isArray(pdlsResponse) ? pdlsResponse : pdlsResponse?.data || []
  const reinjectPdls = pdls.filter((pdl) => pdl.is_active !== false)
  const selectedReinjectPdl = reinjectPdl || reinjectPdls[0]?.usage_point_id || ''

  // Find existing MQTT config
  const existingConfig = configsResponse?.data?.configs?.find(
    (c) => c.export_type === 'mqtt'
  )

  // Load existing config into form
  useEffect(() => {
    if (existingConfig) {
      loadConfigIntoForm(existingConfig)
    }
  }, [existingConfig?.id])

  const loadConfigIntoForm = async (config: ExportConfig) => {
    try {
      const response = await exportApi.getConfig(config.id)
      const fullConfig = response.data
      if (!fullConfig) return

      setFormEnabled(fullConfig.is_enabled)
      setFormIntervalMinutes(fullConfig.export_interval_minutes ?? null)

      const cfg = fullConfig.config as MQTTConfig
      if (cfg) {
        setMqttBroker(cfg.broker || '')
        setMqttPort(cfg.port || 1883)
        setMqttUsername(cfg.username || '')
        setMqttPassword(cfg.password || '')
        setMqttTls(cfg.use_tls || false)
        setTopicPrefix(cfg.topic_prefix || 'myelectricaldata')
        setQos(cfg.qos ?? 0)
        setRetain(cfg.retain ?? true)
      }
    } catch {
      toast.error('Erreur lors du chargement de la configuration')
    }
  }

  // Mutations
  const saveMutation = useMutation({
    mutationFn: async () => {
      const config: MQTTConfig = {
        broker: mqttBroker,
        port: mqttPort,
        username: mqttUsername || undefined,
        password: mqttPassword || undefined,
        use_tls: mqttTls,
        topic_prefix: topicPrefix,
        qos,
        retain,
      }

      if (existingConfig) {
        return exportApi.updateConfig(existingConfig.id, {
          config,
          is_enabled: formEnabled,
          export_interval_minutes: formIntervalMinutes,
        })
      } else {
        const createData: ExportConfigCreate = {
          name: 'MQTT',
          export_type: 'mqtt',
          config,
          is_enabled: formEnabled,
          export_interval_minutes: formIntervalMinutes,
        }
        return exportApi.createConfig(createData)
      }
    },
    onSuccess: () => {
      toast.success('Configuration sauvegardee')
      queryClient.invalidateQueries({ queryKey: exportConfigsQueryKey })
      setIsEditing(false)
    },
    onError: (error: Error) => {
      toast.error(`Erreur: ${error.message}`)
    },
  })

  const testMutation = useMutation({
    mutationFn: (id: string) => exportApi.testConfig(id),
    onSuccess: (response) => {
      setTestingConfig(false)
      if (response.data?.success) {
        toast.success('Connexion reussie !')
      } else {
        toast.error(response.data?.message || 'Erreur de connexion')
      }
    },
    onError: (error: Error) => {
      setTestingConfig(false)
      toast.error(`Erreur de test: ${error.message}`)
    },
  })

  const toggleMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      exportApi.updateConfig(id, { is_enabled: enabled }),
    onSuccess: (_, { enabled }) => {
      toast.success(enabled ? 'Export active' : 'Export desactive')
      queryClient.invalidateQueries({ queryKey: exportConfigsQueryKey })
    },
    onError: (error: Error) => {
      toast.error(`Erreur: ${error.message}`)
    },
  })

  const runMutation = useMutation({
    mutationFn: (id: string) => exportApi.runExport(id),
    onSuccess: () => {
      toast.success('Export lance')
    },
    onError: (error: Error) => {
      toast.error(`Erreur: ${error.message}`)
    },
  })

  const reinjectMutation = useMutation({
    mutationFn: (request: ReinjectRequest) => {
      if (!existingConfig) {
        throw new Error('Aucune configuration MQTT')
      }
      return exportApi.reinject(existingConfig.id, request)
    },
    onSuccess: (response) => {
      const result = response.data
      if (!result?.success) {
        toast.error(result?.message || 'Échec de la réinjection')
      } else if (result.published > 0) {
        toast.success(result.message || `${result.published} valeur(s) réinjectée(s)`)
      } else {
        toast.error(result.message || 'Aucune valeur en base sur la période')
      }
    },
    onError: (error: Error) => {
      toast.error(`Erreur: ${error.message}`)
    },
  })

  const handleReinject = () => {
    if (!selectedReinjectPdl) {
      toast.error('Veuillez sélectionner un point de livraison')
      return
    }
    if (!reinjectStart || !reinjectEnd) {
      toast.error('Veuillez indiquer la période à réinjecter')
      return
    }
    if (reinjectEnd < reinjectStart) {
      toast.error('La date de fin doit être postérieure à la date de début')
      return
    }
    reinjectMutation.mutate({
      usage_point_id: selectedReinjectPdl,
      data_type: reinjectType,
      granularity: reinjectGranularity,
      start_date: reinjectStart,
      end_date: reinjectEnd,
    })
  }

  // Load metrics
  const loadMetrics = async () => {
    if (!existingConfig) return

    setMetricsLoading(true)
    setMetricsData(null)

    try {
      const response = await exportApi.readMetrics(existingConfig.id)
      setMetricsData(response.data ?? null)
    } catch (err) {
      toast.error('Erreur lors de la lecture des metriques')
      setMetricsData({
        success: false,
        message: 'Erreur de connexion',
        metrics: [],
        errors: [String(err)],
      })
    } finally {
      setMetricsLoading(false)
    }
  }

  const handleSubmit = () => {
    if (!mqttBroker.trim()) {
      toast.error('Veuillez saisir l\'adresse du broker MQTT')
      return
    }
    saveMutation.mutate()
  }

  if (isLoading) {
    return (
      <div className="pt-6 w-full">
        <div className="flex items-center justify-center py-12">
          <RefreshCw size={24} className="animate-spin text-primary-600 dark:text-primary-400" />
        </div>
      </div>
    )
  }

  return (
    <div className="pt-6 w-full">
      {/* Info Box */}
      <div className="mb-6 p-4 bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg">
        <p className="text-sm text-blue-800 dark:text-blue-200">
          <strong>Export MQTT generique</strong> : Publie vos donnees de consommation et production sur des topics
          personnalisables. Compatible avec tous les brokers MQTT (Mosquitto, EMQX, HiveMQ, etc.).
        </p>
      </div>

      {/* Topic Structure Preview */}
      <div className="mb-6 p-4 bg-gray-50 dark:bg-gray-900/30 border border-gray-200 dark:border-gray-700 rounded-lg">
        <h3 className="text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">Structure des topics</h3>
        <div className="font-mono text-xs text-gray-600 dark:text-gray-400 space-y-1">
          {MQTT_TOPICS.map(({ path, note }) => (
            <p key={path}>
              <span className="text-primary-600 dark:text-primary-400">{topicPrefix || 'myelectricaldata'}</span>/{path}
              {note && <span className="text-gray-500"> ({note})</span>}
            </p>
          ))}
        </div>
      </div>

      {/* Main Card */}
      <div className="bg-white dark:bg-gray-800 rounded-xl shadow-md border border-gray-300 dark:border-gray-700 p-6">
        {/* Status Header */}
        {existingConfig && !isEditing && (
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-6 pb-4 border-b border-gray-200 dark:border-gray-700">
            <div className="flex flex-wrap items-center gap-2 sm:gap-4">
              <button
                onClick={() => toggleMutation.mutate({ id: existingConfig.id, enabled: !existingConfig.is_enabled })}
                className={`flex items-center gap-2 px-3 sm:px-4 py-2 rounded-lg text-sm sm:text-base transition-colors ${
                  existingConfig.is_enabled
                    ? 'bg-green-100 dark:bg-green-900/30 text-green-700 dark:text-green-300'
                    : 'bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300'
                }`}
              >
                {existingConfig.is_enabled ? (
                  <>
                    <ToggleRight size={20} /> Active
                  </>
                ) : (
                  <>
                    <ToggleLeft size={20} /> Desactive
                  </>
                )}
              </button>

              {existingConfig.last_export_at && (
                <span className="flex items-center gap-1 text-xs sm:text-sm text-gray-500 dark:text-gray-400">
                  <Clock size={14} />
                  Dernier export: {new Date(existingConfig.last_export_at).toLocaleString('fr-FR')}
                  {existingConfig.last_export_status === 'success' && (
                    <CheckCircle size={14} className="text-green-500" />
                  )}
                  {existingConfig.last_export_status === 'failed' && (
                    <AlertCircle size={14} className="text-red-500" />
                  )}
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                onClick={() => {
                  setTestingConfig(true)
                  testMutation.mutate(existingConfig.id)
                }}
                disabled={testingConfig}
                className="flex-1 sm:flex-initial flex items-center justify-center gap-1 px-3 py-2 rounded-lg text-xs sm:text-sm bg-blue-100 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 hover:bg-blue-200 dark:hover:bg-blue-900/50 transition-colors disabled:opacity-50"
              >
                {testingConfig ? (
                  <RefreshCw size={16} className="animate-spin" />
                ) : (
                  <TestTube size={16} />
                )}
                Tester
              </button>
              <button
                onClick={() => runMutation.mutate(existingConfig.id)}
                disabled={!existingConfig.is_enabled}
                className="flex-1 sm:flex-initial flex items-center justify-center gap-1 px-3 py-2 rounded-lg text-xs sm:text-sm bg-primary-100 dark:bg-primary-900/30 text-primary-700 dark:text-primary-300 hover:bg-primary-200 dark:hover:bg-primary-900/50 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <Play size={16} /> Executer
              </button>
              <button
                onClick={() => setIsEditing(true)}
                className="flex-1 sm:flex-initial flex items-center justify-center gap-1 px-3 py-2 rounded-lg text-xs sm:text-sm bg-gray-100 dark:bg-gray-700 text-gray-700 dark:text-gray-300 hover:bg-gray-200 dark:hover:bg-gray-600 transition-colors"
              >
                <Settings size={16} /> Configurer
              </button>
            </div>
          </div>
        )}

        {/* Configuration Form */}
        {(isEditing || !existingConfig) && (
          <div className="space-y-6">
            {/* Connection Settings */}
            <div>
              <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-4 flex items-center gap-2">
                <Wifi size={20} className="text-primary-600 dark:text-primary-400" />
                Connexion MQTT
              </h3>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                    Broker MQTT *
                  </label>
                  <input
                    type="text"
                    value={mqttBroker}
                    onChange={(e) => setMqttBroker(e.target.value)}
                    placeholder="mqtt.example.com"
                    className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
                  />
                  <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                    Hostname ou IP du broker MQTT
                  </p>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                    Port
                  </label>
                  <input
                    type="number"
                    value={mqttPort}
                    onChange={(e) => setMqttPort(parseInt(e.target.value) || 1883)}
                    className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
                  />
                </div>
              </div>

              <div className="flex items-center gap-2 mt-4">
                <input
                  type="checkbox"
                  id="mqtt-tls"
                  checked={mqttTls}
                  onChange={(e) => setMqttTls(e.target.checked)}
                  className="rounded border-gray-300 dark:border-gray-600 text-primary-600 focus:ring-primary-500"
                />
                <label htmlFor="mqtt-tls" className="text-sm text-gray-700 dark:text-gray-300">
                  Utiliser TLS (port 8883 generalement)
                </label>
              </div>
            </div>

            {/* Authentication */}
            <div className="border-t border-gray-200 dark:border-gray-700 pt-6">
              <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-4 flex items-center gap-2">
                <Lock size={20} className="text-primary-600 dark:text-primary-400" />
                Authentification (optionnel)
              </h3>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                    Utilisateur
                  </label>
                  <input
                    type="text"
                    value={mqttUsername}
                    onChange={(e) => setMqttUsername(e.target.value)}
                    className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                    Mot de passe
                  </label>
                  <input
                    type="password"
                    value={mqttPassword}
                    onChange={(e) => setMqttPassword(e.target.value)}
                    className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
                  />
                </div>
              </div>
            </div>

            {/* Topic Configuration */}
            <div className="border-t border-gray-200 dark:border-gray-700 pt-6">
              <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-4 flex items-center gap-2">
                <MessageSquare size={20} className="text-primary-600 dark:text-primary-400" />
                Configuration des topics
              </h3>

              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                    Prefixe des topics
                  </label>
                  <input
                    type="text"
                    value={topicPrefix}
                    onChange={(e) => setTopicPrefix(e.target.value)}
                    placeholder="myelectricaldata"
                    className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
                  />
                  <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                    Exemple: <strong>{topicPrefix || 'myelectricaldata'}</strong>/12345678901234/consumption/stats
                  </p>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
                      QoS (Quality of Service)
                    </label>
                    <select
                      value={qos}
                      onChange={(e) => setQos(parseInt(e.target.value))}
                      className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
                    >
                      <option value={0}>0 - Au plus une fois (fire and forget)</option>
                      <option value={1}>1 - Au moins une fois (avec accusé)</option>
                      <option value={2}>2 - Exactement une fois (garanti)</option>
                    </select>
                  </div>
                  <div className="flex items-center">
                    <input
                      type="checkbox"
                      id="mqtt-retain"
                      checked={retain}
                      onChange={(e) => setRetain(e.target.checked)}
                      className="rounded border-gray-300 dark:border-gray-600 text-primary-600 focus:ring-primary-500"
                    />
                    <label htmlFor="mqtt-retain" className="ml-2 text-sm text-gray-700 dark:text-gray-300">
                      Activer le flag Retain (conserver le dernier message)
                    </label>
                  </div>
                </div>
              </div>
            </div>

            {/* Scheduling */}
            <div className="border-t border-gray-200 dark:border-gray-700 pt-6">
              <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-4">
                Planification automatique
              </h3>
              <div className="flex items-center gap-3">
                <input
                  type="number"
                  value={formIntervalMinutes ?? ''}
                  onChange={(e) => {
                    const val = e.target.value
                    if (val === '') {
                      setFormIntervalMinutes(null)
                    } else {
                      const num = parseInt(val)
                      setFormIntervalMinutes(num && num >= 15 ? num : 15)
                    }
                  }}
                  min={15}
                  placeholder="Manuel"
                  className="w-32 px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
                />
                <span className="text-sm text-gray-600 dark:text-gray-400">
                  minutes (min. 15, vide = manuel)
                </span>
              </div>
            </div>

            {/* Enable Toggle */}
            <div className="flex items-center justify-between border-t border-gray-200 dark:border-gray-700 pt-6">
              <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
                Activer l'export
              </span>
              <button
                type="button"
                onClick={() => setFormEnabled(!formEnabled)}
                className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
                  formEnabled ? 'bg-primary-600' : 'bg-gray-200 dark:bg-gray-700'
                }`}
              >
                <span
                  className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                    formEnabled ? 'translate-x-6' : 'translate-x-1'
                  }`}
                />
              </button>
            </div>

            {/* Actions */}
            <div className="flex justify-end gap-3 pt-4">
              {existingConfig && (
                <button
                  onClick={() => setIsEditing(false)}
                  className="px-4 py-2 rounded-lg border border-gray-300 dark:border-gray-600 text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
                >
                  Annuler
                </button>
              )}
              <button
                onClick={handleSubmit}
                disabled={saveMutation.isPending}
                className="flex items-center gap-2 px-4 py-2 bg-primary-600 hover:bg-primary-700 dark:bg-primary-500 dark:hover:bg-primary-600 text-white rounded-lg transition-colors disabled:opacity-50"
              >
                {saveMutation.isPending && <RefreshCw size={16} className="animate-spin" />}
                <Save size={16} />
                Enregistrer
              </button>
            </div>
          </div>
        )}

        {/* View Mode - Show current config */}
        {existingConfig && !isEditing && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="p-4 bg-gray-50 dark:bg-gray-900/30 rounded-lg">
                <p className="text-sm text-gray-500 dark:text-gray-400">Broker</p>
                <p className="font-medium text-gray-900 dark:text-white">
                  {mqttBroker}:{mqttPort}
                </p>
              </div>
              <div className="p-4 bg-gray-50 dark:bg-gray-900/30 rounded-lg">
                <p className="text-sm text-gray-500 dark:text-gray-400">Prefixe topic</p>
                <p className="font-medium text-gray-900 dark:text-white">{topicPrefix}</p>
              </div>
              <div className="p-4 bg-gray-50 dark:bg-gray-900/30 rounded-lg">
                <p className="text-sm text-gray-500 dark:text-gray-400">QoS</p>
                <p className="font-medium text-gray-900 dark:text-white">{qos}</p>
              </div>
              <div className="p-4 bg-gray-50 dark:bg-gray-900/30 rounded-lg">
                <p className="text-sm text-gray-500 dark:text-gray-400">Intervalle</p>
                <p className="font-medium text-gray-900 dark:text-white">
                  {formIntervalMinutes ? `${formIntervalMinutes} min` : 'Manuel'}
                </p>
              </div>
            </div>

            {/* Tags */}
            <div className="flex flex-wrap gap-2">
              {mqttTls && (
                <span className="text-xs px-2 py-1 bg-yellow-100 dark:bg-yellow-900/30 text-yellow-700 dark:text-yellow-300 rounded">
                  TLS
                </span>
              )}
              {retain && (
                <span className="text-xs px-2 py-1 bg-orange-100 dark:bg-orange-900/30 text-orange-700 dark:text-orange-300 rounded">
                  Retain
                </span>
              )}
              <span className="text-xs px-2 py-1 bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300 rounded">
                {existingConfig.export_count} exports
              </span>
            </div>
          </div>
        )}

        {/* Empty State */}
        {!existingConfig && !isEditing && (
          <div className="text-center py-12">
            <Radio size={48} className="mx-auto text-gray-400 dark:text-gray-500 mb-4" />
            <p className="text-gray-600 dark:text-gray-400 mb-4">
              Aucune configuration MQTT
            </p>
            <button
              onClick={() => setIsEditing(true)}
              className="px-4 py-2 bg-primary-600 hover:bg-primary-700 dark:bg-primary-500 dark:hover:bg-primary-600 text-white rounded-lg transition-colors"
            >
              Configurer MQTT
            </button>
          </div>
        )}
      </div>

      {/* Reinjection ponctuelle : bouton manuel vers le broker */}
      {existingConfig && !isEditing && (
        <div className="mt-6 bg-white dark:bg-gray-800 rounded-xl shadow-md border border-gray-300 dark:border-gray-700 p-6">
          <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-1 flex items-center gap-2">
            <Send size={20} className="text-primary-600 dark:text-primary-400" />
            Réinjection de valeurs
          </h3>
          <p className="text-sm text-gray-500 dark:text-gray-400 mb-4">
            Republie ponctuellement sur le broker des valeurs déjà synchronisées (point de livraison,
            période et granularité au choix). Aucun export planifié n'est déclenché.
          </p>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            <div>
              <label
                htmlFor="reinject-pdl"
                className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
              >
                Point de livraison
              </label>
              <select
                id="reinject-pdl"
                value={selectedReinjectPdl}
                onChange={(e) => setReinjectPdl(e.target.value)}
                className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
              >
                {reinjectPdls.length === 0 && <option value="">Aucun point de livraison</option>}
                {reinjectPdls.map((pdl) => (
                  <option key={pdl.usage_point_id} value={pdl.usage_point_id}>
                    {pdl.name || pdl.usage_point_id}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="reinject-type"
                className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
              >
                Type de valeurs
              </label>
              <select
                id="reinject-type"
                value={reinjectType}
                onChange={(e) => setReinjectType(e.target.value as 'consumption' | 'production')}
                className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
              >
                <option value="consumption">Consommation</option>
                <option value="production">Production</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="reinject-granularity"
                className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
              >
                Granularité
              </label>
              <select
                id="reinject-granularity"
                value={reinjectGranularity}
                onChange={(e) => setReinjectGranularity(e.target.value as 'daily' | 'detailed')}
                className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
              >
                <option value="daily">Quotidien (1 point par jour)</option>
                <option value="detailed">Détaillé (points de 30 minutes)</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="reinject-start"
                className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
              >
                Du
              </label>
              <input
                type="date"
                id="reinject-start"
                value={reinjectStart}
                onChange={(e) => setReinjectStart(e.target.value)}
                className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
              />
            </div>

            <div>
              <label
                htmlFor="reinject-end"
                className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
              >
                Au
              </label>
              <input
                type="date"
                id="reinject-end"
                value={reinjectEnd}
                onChange={(e) => setReinjectEnd(e.target.value)}
                className="w-full px-4 py-2 rounded-xl bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 text-gray-900 dark:text-gray-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
              />
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button
              onClick={handleReinject}
              disabled={reinjectMutation.isPending || !selectedReinjectPdl}
              className="flex items-center gap-2 px-4 py-2 bg-primary-600 hover:bg-primary-700 dark:bg-primary-500 dark:hover:bg-primary-600 text-white rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {reinjectMutation.isPending ? (
                <RefreshCw size={16} className="animate-spin" />
              ) : (
                <Send size={16} />
              )}
              Réinjecter
            </button>
            <span className="text-xs text-gray-500 dark:text-gray-400">
              Période limitée à 400 jours · un seul message conservé (retain) par topic
            </span>
          </div>
        </div>
      )}

      {/* Metrics Section - Inline */}
      {existingConfig && existingConfig.is_enabled && (
        <MetricsSection
          metricsData={metricsData}
          isLoading={metricsLoading}
          onRefresh={loadMetrics}
          title="Messages MQTT"
          subtitle="Derniers messages publiés sur le broker"
          metricIdField="topic"
          emptyIcon={<Radio size={40} className="mx-auto text-gray-400 dark:text-gray-500 mb-3" />}
        />
      )}
    </div>
  )
}
