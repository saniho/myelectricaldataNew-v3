/**
 * Réglages de connexion à la passerelle MyElectricalData (mode client).
 *
 * L'écran Préférences peut remplacer les options de l'add-on ; les valeurs sont
 * enregistrées en base et appliquées immédiatement, sans redémarrage.
 */

import { apiClient } from './client'

export interface ClientApiConfig {
  api_url: string
  client_id: string
  /** Le secret est stocké mais jamais renvoyé en clair. */
  client_secret_set: boolean
  /** true si des valeurs remplacent les options de l'add-on. */
  overridden: boolean
}

export interface ClientApiConfigUpdate {
  api_url: string
  client_id: string
  /** Omettre ou laisser vide pour conserver le secret déjà enregistré. */
  client_secret?: string
}

export const clientConfigApi = {
  get: () => apiClient.get<ClientApiConfig>('client-config'),
  update: (data: ClientApiConfigUpdate) => apiClient.put<ClientApiConfig>('client-config', data),
}
