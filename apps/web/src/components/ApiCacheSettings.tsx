import { Link } from 'react-router-dom'
import { Database, FlaskConical } from 'lucide-react'
import { useApiDebugStore } from '@/stores/apiDebugStore'

/**
 * Réglage du cache distant par défaut + accès au mode test/debug des appels API.
 * Affiché dans les Préférences (mode client).
 */
export default function ApiCacheSettings() {
  const { useCacheDefault, setUseCacheDefault } = useApiDebugStore()

  return (
    <div className="card border-sky-200 dark:border-sky-800">
      <div className="flex items-center gap-2 mb-4">
        <Database className="text-sky-600 dark:text-sky-400" size={24} />
        <h2 className="text-xl font-semibold">Cache des appels API</h2>
      </div>

      <div className="space-y-4">
        <p className="text-sm text-gray-600 dark:text-gray-400">
          Valeur par défaut du paramètre <code>use_cache</code> utilisée par l'écran de test des appels.
          Le cache passerelle évite de rappeler Enedis ; le désactiver force des données fraîches et
          consomme le quota « sans cache » (50 appels/jour).
        </p>

        <label className="flex items-start gap-3 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={useCacheDefault}
            onChange={(event) => setUseCacheDefault(event.target.checked)}
            className="mt-0.5 rounded border-gray-300 text-sky-600 focus:ring-sky-500"
          />
          <span>
            <span className="block text-sm font-medium text-gray-900 dark:text-white">
              Utiliser le cache distant par défaut (<code>use_cache=true</code>)
            </span>
            <span className="block text-xs text-gray-500 dark:text-gray-400">
              Décoché : les tests partent avec <code>use_cache=false</code> (données fraîches Enedis).
            </span>
          </span>
        </label>

        <Link
          to="/api-test"
          className="inline-flex items-center gap-2 px-4 py-2 bg-sky-600 text-white rounded-lg hover:bg-sky-700 transition-colors"
        >
          <FlaskConical size={16} />
          Ouvrir le mode test / debug
        </Link>
      </div>
    </div>
  )
}
