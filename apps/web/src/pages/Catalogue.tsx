import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BookOpen,
  CheckCircle2,
  Filter,
  Loader2,
  RefreshCw,
  Search,
} from 'lucide-react'
import { energyApi, type EnergyOffer } from '@/api/energy'
import {
  localOffersStatusQueryOptions,
  offerStatsQueryOptions,
  offersWithHistoryQueryOptions,
  providersQueryOptions,
} from '@/api/energyQueries'
import { isOfferExpired, offerTypeLabel } from '@/utils/offers'
import { toast } from '@/stores/notificationStore'

/**
 * Page « Catalogue » : toutes les grilles tarifaires, filtres et compteurs.
 *
 * Tableau filtrable (fournisseur, nom, type, puissance, début, fin, prix, mise à jour
 * du prix) de toutes les offres de la base, offres ouvertes comme fermées. Les
 * compteurs rappellent combien de grilles ont été fermées automatiquement (règles
 * MED-159 + repli « avant classement »).
 *
 * En mode local (`LOCAL_OFFERS_ENABLED`), un panneau affiche l'état du rafraîchissement
 * des scrapers locaux et permet de déclencher un passage manuel.
 *
 * Route: /catalogue
 */

type TriKey = 'fournisseur' | 'nom' | 'debut' | 'fin' | 'prix' | 'maj'

const PAGE_SIZE = 50
const PAGE_STEP = 100

/** Motifs de clôture automatique, en français (aucune chaîne technique dans le DOM). */
const MOTIFS_FERMETURE: Record<string, string> = {
  superseded: 'remplacées',
  withdrawn: 'retirées du site',
  period: 'période finie',
  auto: 'avant classement',
}

function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleDateString('fr-FR')
}

/**
 * Prix affiché : €/kWh, repli sur les grilles horaires puis les structures
 * spécifiques (saisons, couleurs Tempo, EJP) pour les offres sans prix de base.
 */
function prixPrincipal(offre: EnergyOffer): number | undefined {
  return (
    toNumber(offre.base_price) ??
    toNumber(offre.hp_price) ??
    toNumber(offre.hc_price) ??
    toNumber(offre.hp_price_winter) ??
    toNumber(offre.hc_price_winter) ??
    toNumber(offre.hp_price_summer) ??
    toNumber(offre.hc_price_summer) ??
    toNumber(offre.tempo_blue_hp) ??
    toNumber(offre.tempo_blue_hc) ??
    toNumber(offre.ejp_normal) ??
    toNumber(offre.ejp_peak)
  )
}

/**
 * L'API sérialise les `Decimal` en chaîne (`"0.22850"`) : on repasse en nombre pour
 * l'affichage français (virgule) et le tri — sans cela la colonne Prix afficherait
 * le texte brut et se trierait par ordre alphabétique.
 */
function toNumber(valeur: number | string | undefined | null): number | undefined {
  if (valeur === undefined || valeur === null || valeur === '') return undefined
  const nombre = typeof valeur === 'number' ? valeur : Number.parseFloat(valeur)
  return Number.isNaN(nombre) ? undefined : nombre
}

type LignePrix = { label: string; prix: number }

/**
 * Prix détaillés sous le prix principal : HC/HP simples, tarifs saisonniers
 * (hiver/été), couleurs Tempo et EJP — aujourd'hui ces grilles s'affichaient « — ».
 */
function lignesPrix(offre: EnergyOffer): LignePrix[] {
  const lignes: LignePrix[] = []
  const ajouter = (label: string, valeur: number | string | undefined | null) => {
    const prix = toNumber(valeur)
    if (prix !== undefined) lignes.push({ label, prix })
  }
  ajouter('HC', offre.hc_price)
  ajouter('HP', offre.hp_price)
  ajouter('HC hiver', offre.hc_price_winter)
  ajouter('HP hiver', offre.hp_price_winter)
  ajouter('HC été', offre.hc_price_summer)
  ajouter('HP été', offre.hp_price_summer)
  ajouter('Jour pointe', offre.peak_day_price)
  ajouter('Bleu HC', offre.tempo_blue_hc)
  ajouter('Bleu HP', offre.tempo_blue_hp)
  ajouter('Blanc HC', offre.tempo_white_hc)
  ajouter('Blanc HP', offre.tempo_white_hp)
  ajouter('Rouge HC', offre.tempo_red_hc)
  ajouter('Rouge HP', offre.tempo_red_hp)
  ajouter('EJP normal', offre.ejp_normal)
  ajouter('EJP pointe', offre.ejp_peak)
  return lignes
}

function formatPrix(prix: number | undefined): string {
  if (prix === undefined || prix === null) return '—'
  return `${prix.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 4 })} €/kWh`
}

function formatPuissance(kva: number | null | undefined): string {
  if (!kva) return '—'
  return `${kva.toLocaleString('fr-FR')} kVA`
}

function SortIcon({ column, sortColumn, sortDirection }: { column: TriKey; sortColumn: TriKey; sortDirection: 'asc' | 'desc' }) {
  if (column !== sortColumn) return <ArrowUpDown size={14} className="opacity-40" />
  return sortDirection === 'asc' ? <ArrowUp size={14} /> : <ArrowDown size={14} />
}

/** Cellule prix : prix de base, puis le détail horaire/saisonnier/Tempo/EJP. */
function CellulePrix({ offre }: { offre: EnergyOffer }) {
  const detail = lignesPrix(offre)
  const aBase = toNumber(offre.base_price) !== undefined
  return (
    <td className="py-2 px-2 text-right whitespace-nowrap">
      {(aBase || detail.length === 0) && <div>{formatPrix(prixPrincipal(offre))}</div>}
      {detail.length > 0 && (
        <div>
          {detail.map(({ label, prix }) => (
            <div key={label}>
              {label} {formatPrix(prix)}
            </div>
          ))}
        </div>
      )}
    </td>
  )
}

export default function Catalogue() {
  const queryClient = useQueryClient()

  const offersQuery = useQuery(offersWithHistoryQueryOptions())
  const providersQuery = useQuery(providersQueryOptions())
  const statsQuery = useQuery(offerStatsQueryOptions())
  const localStatusQuery = useQuery(localOffersStatusQueryOptions())

  const [recherche, setRecherche] = useState('')
  const [fournisseur, setFournisseur] = useState('all')
  const [type, setType] = useState('all')
  const [puissance, setPuissance] = useState('all')
  const [etat, setEtat] = useState<'all' | 'open' | 'closed'>('all')
  const [triColonne, setTriColonne] = useState<TriKey>('fournisseur')
  const [triSens, setTriSens] = useState<'asc' | 'desc'>('asc')
  const [visibles, setVisibles] = useState(PAGE_SIZE)

  const refreshMutation = useMutation({
    mutationFn: () => energyApi.refreshLocalOffers(),
    onSuccess: async (response) => {
      await queryClient.invalidateQueries({ queryKey: ['local-offers-status'] })
      await queryClient.invalidateQueries({ queryKey: ['energy-offers'] })
      if (response.success) {
        toast.success('Rafraîchissement des prix terminé')
      } else {
        toast.error(response.error?.message ?? 'Rafraîchissement des prix impossible')
      }
    },
    onError: () => toast.error('Rafraîchissement des prix impossible'),
  })

  const offres = offersQuery.data ?? []
  const providers = providersQuery.data ?? []
  const stats = statsQuery.data
  const localStatus = localStatusQuery.data

  const nomFournisseur = useMemo(() => {
    const index = new Map<string, string>()
    for (const provider of providers) index.set(provider.id, provider.name)
    return index
  }, [providers])

  const types = useMemo(() => {
    const distincts = new Set<string>()
    for (const offre of offres) distincts.add(offre.offer_type)
    return [...distincts].sort((a, b) => offerTypeLabel(a).localeCompare(offerTypeLabel(b), 'fr'))
  }, [offres])

  // Puissances réellement présentes au catalogue (tri croissant), + « Non renseignée »
  // si certaines grilles n'ont pas de puissance (contributions, offres nationales).
  const { puissances, sansPuissance } = useMemo(() => {
    const distinctes = new Set<number>()
    let manquantes = 0
    for (const offre of offres) {
      if (offre.power_kva) distinctes.add(offre.power_kva)
      else manquantes++
    }
    return { puissances: [...distinctes].sort((a, b) => a - b), sansPuissance: manquantes > 0 }
  }, [offres])

  const filtresActifs =
    recherche !== '' ||
    fournisseur !== 'all' ||
    type !== 'all' ||
    puissance !== 'all' ||
    etat !== 'all'

  const offreFiltrees = useMemo(() => {
    const mot = recherche.trim().toLowerCase()
    const selection = offres.filter((offre) => {
      if (fournisseur !== 'all' && offre.provider_id !== fournisseur) return false
      if (type !== 'all' && offre.offer_type !== type) return false
      if (puissance === 'none' && offre.power_kva) return false
      if (puissance !== 'all' && puissance !== 'none' && String(offre.power_kva ?? '') !== puissance) {
        return false
      }
      const ferme = isOfferExpired(offre)
      if (etat === 'open' && ferme) return false
      if (etat === 'closed' && !ferme) return false
      if (mot) {
        const dansNom = offre.name.toLowerCase().includes(mot)
        const dansFournisseur = (nomFournisseur.get(offre.provider_id) ?? '').toLowerCase().includes(mot)
        if (!dansNom && !dansFournisseur) return false
      }
      return true
    })

    const compareTexte = (a: string, b: string) => a.localeCompare(b, 'fr')
    const cle = (offre: EnergyOffer): string | number => {
      switch (triColonne) {
        case 'fournisseur':
          return nomFournisseur.get(offre.provider_id) ?? ''
        case 'nom':
          return offre.name
        case 'debut':
          return offre.valid_from ?? ''
        case 'fin':
          return offre.valid_to ?? '9999'
        case 'prix':
          // Sans prix, la grille se place en fin de classement (comme « Fin » sans date)
          return prixPrincipal(offre) ?? Number.POSITIVE_INFINITY
        case 'maj':
          return offre.price_updated_at ?? ''
      }
    }
    const sens = triSens === 'asc' ? 1 : -1
    return selection.sort((a, b) => {
      const va = cle(a)
      const vb = cle(b)
      if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * sens
      return compareTexte(String(va), String(vb)) * sens
    })
  }, [offres, recherche, fournisseur, type, puissance, etat, triColonne, triSens, nomFournisseur])

  // Le tableau affiche une page de lignes : la base compte des milliers de grilles.
  const offresVisibles = offreFiltrees.slice(0, visibles)

  const basculerTri = (colonne: TriKey) => {
    if (triColonne === colonne) {
      setTriSens(triSens === 'asc' ? 'desc' : 'asc')
    } else {
      setTriColonne(colonne)
      setTriSens('asc')
    }
    setVisibles(PAGE_SIZE)
  }

  const reinitialiserFiltres = () => {
    setRecherche('')
    setFournisseur('all')
    setType('all')
    setPuissance('all')
    setEtat('all')
    setVisibles(PAGE_SIZE)
  }

  const enTete = (colonne: TriKey, libelle: string, alignement: 'left' | 'center' | 'right' = 'left') => (
    <th
      className={`py-2 px-2 text-xs font-medium text-gray-600 dark:text-gray-400 cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors select-none ${
        alignement === 'center' ? 'text-center' : alignement === 'right' ? 'text-right' : 'text-left'
      }`}
      onClick={() => basculerTri(colonne)}
      scope="col"
    >
      <div
        className={`flex items-center gap-1 ${
          alignement === 'center' ? 'justify-center' : alignement === 'right' ? 'justify-end' : ''
        }`}
      >
        {libelle}
        <SortIcon column={colonne} sortColumn={triColonne} sortDirection={triSens} />
      </div>
    </th>
  )

  const raisonFermee = stats?.closed_by_reason
    ? Object.entries(stats.closed_by_reason)
        .filter(([, nombre]) => nombre > 0)
        .map(([motif, nombre]) => `${nombre.toLocaleString('fr-FR')} ${MOTIFS_FERMETURE[motif] ?? motif}`)
        .join(' · ')
    : ''

  return (
    <div className="w-full space-y-6">
      {/* En-tête */}
      <div>
        <h1 className="text-3xl font-bold mb-2 flex items-center gap-3" data-tour="catalogue-title">
          <BookOpen className="text-primary-600 dark:text-primary-400" size={32} />
          Catalogue des offres
        </h1>
        <p className="text-gray-600 dark:text-gray-400">
          Toutes les grilles tarifaires connues de l'installation, offres ouvertes comme fermées,
          avec leur période de validité et la date de mise à jour de leurs prix.
        </p>
      </div>

      {/* Compteurs */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3" data-tour="catalogue-stats" data-testid="catalogue-stats">
        <div className="rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4">
          <div className="flex items-center gap-2 text-gray-500 dark:text-gray-400 text-sm">
            <BookOpen className="w-4 h-4" /> Offres au catalogue
          </div>
          <div className="mt-1 text-2xl font-bold text-gray-900 dark:text-white">
            {stats ? stats.total.toLocaleString('fr-FR') : '—'}
          </div>
        </div>
        <div className="rounded-lg border border-emerald-200 dark:border-emerald-900/40 bg-emerald-50 dark:bg-emerald-900/10 p-4">
          <div className="flex items-center gap-2 text-emerald-600 dark:text-emerald-400 text-sm">
            <CheckCircle2 className="w-4 h-4" /> Actives
          </div>
          <div className="mt-1 text-2xl font-bold text-emerald-700 dark:text-emerald-400">
            {stats ? stats.active.toLocaleString('fr-FR') : '—'}
          </div>
        </div>
        <div className="rounded-lg border border-amber-200 dark:border-amber-900/40 bg-amber-50 dark:bg-amber-900/10 p-4">
          <div className="flex items-center gap-2 text-amber-600 dark:text-amber-400 text-sm">
            <Filter className="w-4 h-4" /> Fermées automatiquement
          </div>
          <div className="mt-1 text-2xl font-bold text-amber-700 dark:text-amber-400">
            {stats ? stats.closed_auto.toLocaleString('fr-FR') : '—'}
          </div>
          {raisonFermee && (
            <div className="mt-1 text-xs text-amber-600 dark:text-amber-400">{raisonFermee}</div>
          )}
        </div>
      </div>

      {/* Rafraîchissement local (LOCAL_OFFERS_ENABLED uniquement) */}
      {localStatus?.enabled && (
        <div
          className="rounded-xl shadow-md border border-gray-300 dark:border-gray-700 bg-white dark:bg-gray-800 p-6"
          data-tour="catalogue-local"
          data-testid="catalogue-local"
        >
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <h2 className="text-lg font-semibold text-gray-900 dark:text-white flex items-center gap-2">
                <RefreshCw
                  className={`text-primary-600 dark:text-primary-400 ${localStatus.refreshing ? 'animate-spin' : ''}`}
                  size={20}
                />
                Prix issus des sites des fournisseurs
              </h2>
              <p className="text-sm text-gray-600 dark:text-gray-400 mt-1">
                Les grilles sont rafraîchies automatiquement chaque nuit. Un passage manuel
                met les prix à jour et clôture les grilles remplacées.
              </p>
              {localStatus.finished_at && (
                <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
                  Dernier passage : {new Date(localStatus.finished_at).toLocaleString('fr-FR')}
                </p>
              )}
              {localStatus.error && (
                <p className="text-xs text-red-600 dark:text-red-400 mt-1" role="alert">
                  {localStatus.error}
                </p>
              )}
            </div>
            <button
              onClick={() => refreshMutation.mutate()}
              disabled={refreshMutation.isPending || localStatus.refreshing}
              className="btn btn-primary flex items-center gap-2"
              data-tour="catalogue-refresh"
            >
              {refreshMutation.isPending || localStatus.refreshing ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <RefreshCw size={16} />
              )}
              Rafraîchir les prix
            </button>
          </div>

          {localStatus.providers.length > 0 && (
            <ul className="mt-4 space-y-1 text-sm">
              {localStatus.providers.map((resultat) => (
                <li key={resultat.name} className="flex items-center gap-2">
                  {resultat.success ? (
                    <CheckCircle2 size={14} className="text-emerald-500 flex-shrink-0" />
                  ) : (
                    <span className="w-3.5 h-3.5 rounded-full bg-red-500 flex-shrink-0" aria-hidden="true" />
                  )}
                  <span className="text-gray-700 dark:text-gray-300">{resultat.name}</span>
                  <span className="text-gray-500 dark:text-gray-400">
                    {resultat.success
                      ? `${resultat.offers_created + resultat.offers_updated + resultat.offers_closed} offre(s) traitée(s)`
                      : resultat.error ?? 'échec'}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Recherche + filtres */}
      <div className="space-y-3" data-tour="catalogue-filters">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" size={16} />
          <input
            type="text"
            placeholder="Rechercher une offre ou un fournisseur..."
            value={recherche}
            onChange={(e) => {
              setRecherche(e.target.value)
              setVisibles(PAGE_SIZE)
            }}
            className="input w-full pl-10"
            aria-label="Rechercher une offre ou un fournisseur"
          />
        </div>

        <div className="flex flex-wrap gap-3 p-3 bg-gray-50 dark:bg-gray-900/30 rounded-lg border border-gray-200 dark:border-gray-700">
          <div className="flex items-center gap-2">
            <Filter size={16} className="text-gray-500" />
            <span className="text-sm font-medium text-gray-700 dark:text-gray-300">Filtres:</span>
          </div>

          <div className="flex items-center gap-2">
            <label className="text-xs text-gray-600 dark:text-gray-400" htmlFor="catalogue-fournisseur">
              Fournisseur:
            </label>
            <select
              id="catalogue-fournisseur"
              value={fournisseur}
              onChange={(e) => {
                setFournisseur(e.target.value)
                setVisibles(PAGE_SIZE)
              }}
              className="input text-xs py-1 px-2 w-auto"
            >
              <option value="all">Tous</option>
              {providers.map((provider) => (
                <option key={provider.id} value={provider.id}>
                  {provider.name}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label className="text-xs text-gray-600 dark:text-gray-400" htmlFor="catalogue-type">
              Type:
            </label>
            <select
              id="catalogue-type"
              value={type}
              onChange={(e) => {
                setType(e.target.value)
                setVisibles(PAGE_SIZE)
              }}
              className="input text-xs py-1 px-2 w-auto"
            >
              <option value="all">Tous</option>
              {types.map((offreType) => (
                <option key={offreType} value={offreType}>
                  {offerTypeLabel(offreType)}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label className="text-xs text-gray-600 dark:text-gray-400" htmlFor="catalogue-puissance">
              Puissance:
            </label>
            <select
              id="catalogue-puissance"
              value={puissance}
              onChange={(e) => {
                setPuissance(e.target.value)
                setVisibles(PAGE_SIZE)
              }}
              className="input text-xs py-1 px-2 w-auto"
            >
              <option value="all">Toutes</option>
              {puissances.map((kva) => (
                <option key={kva} value={String(kva)}>
                  {formatPuissance(kva)}
                </option>
              ))}
              {sansPuissance && <option value="none">Non renseignée</option>}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <label className="text-xs text-gray-600 dark:text-gray-400" htmlFor="catalogue-etat">
              État:
            </label>
            <select
              id="catalogue-etat"
              value={etat}
              onChange={(e) => {
                setEtat(e.target.value as 'all' | 'open' | 'closed')
                setVisibles(PAGE_SIZE)
              }}
              className="input text-xs py-1 px-2 w-auto"
            >
              <option value="all">Toutes</option>
              <option value="open">Ouvertes</option>
              <option value="closed">Fermées</option>
            </select>
          </div>

          {filtresActifs && (
            <button
              onClick={reinitialiserFiltres}
              className="text-xs text-primary-600 dark:text-primary-400 hover:underline ml-auto"
            >
              Réinitialiser
            </button>
          )}
        </div>
      </div>

      {/* Tableau */}
      <div className="bg-white dark:bg-gray-800 rounded-xl shadow-md border border-gray-300 dark:border-gray-700 overflow-hidden">
        <div className="px-6 pt-6 pb-2 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Toutes les offres</h2>
          <span className="text-sm text-gray-500 dark:text-gray-400">
            {offreFiltrees.length.toLocaleString('fr-FR')} offre(s)
            {offreFiltrees.length > offresVisibles.length &&
              ` · ${offresVisibles.length.toLocaleString('fr-FR')} affichée(s)`}
          </span>
        </div>

        {offersQuery.isLoading || providersQuery.isLoading ? (
          <div className="flex items-center gap-2 px-6 pb-6 text-sm text-gray-500 dark:text-gray-400" aria-busy="true">
            <Loader2 size={16} className="animate-spin text-primary-600 dark:text-primary-400" />
            Chargement des offres...
          </div>
        ) : offreFiltrees.length === 0 ? (
          <div className="flex flex-col items-center gap-2 px-6 pb-6 py-10 text-center">
            <BookOpen size={48} className="text-gray-300 dark:text-gray-600" />
            <p className="text-sm text-gray-500 dark:text-gray-400">
              {filtresActifs
                ? 'Aucune offre ne correspond aux filtres'
                : 'Aucune offre au catalogue pour le moment'}
            </p>
            {filtresActifs && (
              <button
                onClick={reinitialiserFiltres}
                className="text-sm text-primary-600 dark:text-primary-400 hover:underline"
              >
                Réinitialiser les filtres
              </button>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto" data-tour="catalogue-table">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-200 dark:border-gray-700">
                  {enTete('fournisseur', 'Fournisseur')}
                  {enTete('nom', 'Offre')}
                  <th className="py-2 px-2 text-xs font-medium text-gray-600 dark:text-gray-400 text-left" scope="col">
                    Type
                  </th>
                  <th className="py-2 px-2 text-xs font-medium text-gray-600 dark:text-gray-400 text-center" scope="col">
                    Puissance
                  </th>
                  {enTete('debut', 'Début', 'center')}
                  {enTete('fin', 'Fin', 'center')}
                  {enTete('prix', 'Prix', 'right')}
                  {enTete('maj', 'Maj prix', 'center')}
                </tr>
              </thead>
              <tbody>
                {offresVisibles.map((offre) => {
                  const ferme = isOfferExpired(offre)
                  return (
                    <tr
                      key={offre.id}
                      className={`border-b border-gray-100 dark:border-gray-700/50 transition-colors duration-200 hover:bg-gray-50 dark:hover:bg-gray-700/40 ${
                        ferme ? 'text-gray-400 dark:text-gray-500' : 'text-gray-900 dark:text-gray-100'
                      }`}
                    >
                      <td className="py-2 px-2">{nomFournisseur.get(offre.provider_id) ?? '—'}</td>
                      <td className="py-2 px-2 font-medium">{offre.name}</td>
                      <td className="py-2 px-2">{offerTypeLabel(offre.offer_type)}</td>
                      <td className="py-2 px-2 text-center">{formatPuissance(offre.power_kva)}</td>
                      <td className="py-2 px-2 text-center">{formatDate(offre.valid_from)}</td>
                      <td className="py-2 px-2 text-center">
                        {ferme ? formatDate(offre.valid_to) : 'En cours'}
                      </td>
                      <CellulePrix offre={offre} />
                      <td className="py-2 px-2 text-center">{formatDate(offre.price_updated_at)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>

            {offreFiltrees.length > offresVisibles.length && (
              <div className="px-6 py-4 border-t border-gray-100 dark:border-gray-700/50">
                <button
                  onClick={() => setVisibles(visibles + PAGE_STEP)}
                  className="btn btn-secondary w-full"
                  data-tour="catalogue-more"
                >
                  Afficher {Math.min(PAGE_STEP, offreFiltrees.length - offresVisibles.length).toLocaleString('fr-FR')} offre(s) de plus
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
