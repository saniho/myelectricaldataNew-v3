import { useEffect, useId, useState } from 'react'
import { KeyRound, Loader2, ShieldCheck, ShieldAlert } from 'lucide-react'
import { clientConfigApi, type ClientApiConfig } from '@/api/clientConfig'

/**
 * Connexion à la passerelle MyElectricalData (mode client).
 *
 * Remplace les options med_api_url / med_client_id / med_client_secret de
 * l'add-on : les valeurs saisies ici sont enregistrées en base et appliquées
 * immédiatement, sans redémarrer le conteneur.
 */
export default function ClientApiSettings() {
  const [config, setConfig] = useState<ClientApiConfig | null>(null)
  const [apiUrl, setApiUrl] = useState('')
  const [clientId, setClientId] = useState('')
  const [clientSecret, setClientSecret] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null)
  const urlId = useId()
  const clientIdId = useId()
  const secretId = useId()

  useEffect(() => {
    let active = true
    clientConfigApi
      .get()
      .then((response) => {
        if (!active || !response.success || !response.data) return
        setConfig(response.data)
        setApiUrl(response.data.api_url)
        setClientId(response.data.client_id)
      })
      .catch(() => {
        if (active) setMessage({ type: 'error', text: 'Impossible de lire les réglages de connexion.' })
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setSaving(true)
    setMessage(null)
    try {
      const response = await clientConfigApi.update({
        api_url: apiUrl.trim(),
        client_id: clientId.trim(),
        // Champ vide : conserver le secret existant (jamais renvoyé par l'API).
        ...(clientSecret ? { client_secret: clientSecret } : {}),
      })
      if (response.success && response.data) {
        setConfig(response.data)
        setApiUrl(response.data.api_url)
        setClientId(response.data.client_id)
      }
      setClientSecret('')
      setMessage({ type: 'success', text: 'Réglages enregistrés, connexion appliquée immédiatement.' })
    } catch (error) {
      const detail = (error as {
        response?: { data?: { detail?: string; error?: { message?: string } } }
      })?.response?.data
      setMessage({
        type: 'error',
        text: detail?.detail || detail?.error?.message || "Échec de l'enregistrement des réglages.",
      })
    } finally {
      setSaving(false)
    }
  }

  const secretConfigured = config?.client_secret_set ?? false

  return (
    <div className="card border-amber-200 dark:border-amber-800">
      <div className="flex items-center gap-2 mb-4">
        <KeyRound className="text-amber-600 dark:text-amber-400" size={24} />
        <h2 className="text-xl font-semibold">Connexion MyElectricalData</h2>
      </div>

      <div className="space-y-4">
        <p className="text-sm text-gray-600 dark:text-gray-400">
          Identifiants de votre compte <strong>myelectricaldata.fr</strong> (section API). Ils remplacent
          les options de l'add-on et sont utilisés sans redémarrage.
        </p>

        <div
          className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm ${
            secretConfigured
              ? 'bg-green-50 text-green-700 dark:bg-green-900/30 dark:text-green-300'
              : 'bg-amber-50 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300'
          }`}
        >
          {secretConfigured ? <ShieldCheck size={16} /> : <ShieldAlert size={16} />}
          {secretConfigured ? 'Token configuré' : 'Token manquant'}
        </div>

        {loading ? (
          <p className="text-sm text-gray-500 dark:text-gray-400">Chargement…</p>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor={urlId} className="block text-sm font-medium mb-1">
                URL de l'API
              </label>
              <input
                id={urlId}
                type="url"
                required
                className="input w-full"
                value={apiUrl}
                onChange={(event) => setApiUrl(event.target.value)}
                placeholder="https://www.v2.myelectricaldata.fr/api"
              />
            </div>

            <div>
              <label htmlFor={clientIdId} className="block text-sm font-medium mb-1">
                Client ID
              </label>
              <input
                id={clientIdId}
                type="text"
                required
                autoComplete="off"
                className="input w-full"
                value={clientId}
                onChange={(event) => setClientId(event.target.value)}
                placeholder="cli_…"
              />
            </div>

            <div>
              <label htmlFor={secretId} className="block text-sm font-medium mb-1">
                Client secret
              </label>
              <input
                id={secretId}
                type="password"
                autoComplete="new-password"
                className="input w-full"
                value={clientSecret}
                onChange={(event) => setClientSecret(event.target.value)}
                placeholder={secretConfigured ? 'Laisser vide pour conserver le secret' : 'secret_…'}
              />
              <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                Le secret n'est jamais réaffiché en clair.
              </p>
            </div>

            {message && (
              <p
                role="status"
                className={`text-sm ${
                  message.type === 'success'
                    ? 'text-green-700 dark:text-green-400'
                    : 'text-red-700 dark:text-red-400'
                }`}
              >
                {message.text}
              </p>
            )}

            <button type="submit" className="btn btn-primary inline-flex items-center gap-2" disabled={saving}>
              {saving && <Loader2 size={16} className="animate-spin" />}
              {saving ? 'Enregistrement…' : 'Enregistrer'}
            </button>
          </form>
        )}
      </div>
    </div>
  )
}
