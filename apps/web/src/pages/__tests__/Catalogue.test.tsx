import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { apiClient } from '@/api/client'
import { type EnergyOffer, type LocalOffersStatus } from '@/api/energy'
import Catalogue from '../Catalogue'

// MED-165 : catalogue filtrable des offres + rafraîchissement local des prix
vi.mock('@/api/client', () => ({ apiClient: { get: vi.fn(), post: vi.fn() } }))

const OFFRES = [
  {
    id: 'o1', provider_id: 'p1', name: 'Tarif Bleu Été 2026', offer_type: 'BASE', power_kva: 6,
    subscription_price: 12.3, base_price: 0.25,
    valid_from: '2026-06-01T00:00:00Z', valid_to: undefined,
    price_updated_at: '2026-12-01T08:00:00Z', is_active: true,
  },
  {
    id: 'o2', provider_id: 'p1', name: 'Tarif Bleu Printemps 2026', offer_type: 'BASE', power_kva: 6,
    subscription_price: 12.0, base_price: 0.23,
    valid_from: '2026-01-01T00:00:00Z', valid_to: '2026-05-31T12:00:00Z',
    price_updated_at: '2026-03-01T08:00:00Z', is_active: true, closure_reason: 'superseded',
  },
  {
    id: 'o3', provider_id: 'p2', name: 'Tempo 2026', offer_type: 'TEMPO', power_kva: undefined,
    subscription_price: 15.24, hc_price: 0.1208, hp_price: 0.2416,
    valid_from: '2026-01-01T00:00:00Z', valid_to: undefined,
    price_updated_at: '2026-11-15T08:00:00Z', is_active: true,
  },
]

const FOURNISSEURS = [
  { id: 'p1', name: 'EDF' },
  { id: 'p2', name: 'TotalEnergies' },
]

const STATS: {
  total: number
  active: number
  closed_auto: number
  closed_by_reason: Record<string, number>
} = { total: 3, active: 2, closed_auto: 1, closed_by_reason: { superseded: 1 } }

const STATUS_HORS_LOCAL = {
  enabled: false, refreshing: false, started_at: null, finished_at: null,
  providers: [], closed: null, error: null,
}

let stats = STATS

const renderPage = () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <Catalogue />
    </QueryClientProvider>,
  )
}

/** Lignes du tableau (hors en-tête). */
const lignes = () => within(screen.getByRole('table')).getAllByRole('row').slice(1)

const TS = '2026-12-14T09:00:00Z'

let statusLocal: LocalOffersStatus = STATUS_HORS_LOCAL
let offres: EnergyOffer[] = OFFRES

beforeEach(() => {
  statusLocal = STATUS_HORS_LOCAL
  offres = OFFRES
  stats = STATS
  vi.mocked(apiClient.get).mockReset().mockImplementation(async (path: string) => {
    if (path === 'energy/offers') return { success: true, timestamp: TS, data: offres }
    if (path === 'energy/providers') return { success: true, timestamp: TS, data: FOURNISSEURS }
    if (path === 'energy/offers/stats') return { success: true, timestamp: TS, data: stats }
    if (path === 'energy/offers/local-status') return { success: true, timestamp: TS, data: statusLocal }
    throw new Error(`Chemin inattendu : ${path}`)
  })
  vi.mocked(apiClient.post).mockReset().mockResolvedValue({
    success: true,
    timestamp: TS,
    data: { success: true, refreshed: 2, failed: 0, failures: {}, closed: { superseded: 1 }, finished_at: '2026-12-14T05:20:00Z', error: null },
  })
})

describe('Page Catalogue', () => {
  it('affiche les compteurs, les filtres et toutes les offres en français', async () => {
    renderPage()

    expect(await screen.findByRole('heading', { name: /Catalogue des offres/ })).toBeInTheDocument()

    // Compteurs : total, actives, fermées automatiquement avec le détail du motif
    const compteurs = within(screen.getByTestId('catalogue-stats'))
    expect(await compteurs.findByText('3')).toBeInTheDocument()
    expect(compteurs.getByText('2')).toBeInTheDocument()
    expect(compteurs.getByText('1')).toBeInTheDocument()
    expect(compteurs.getByText('1 remplacées')).toBeInTheDocument()

    // En-têtes du tableau
    for (const colonne of ['Fournisseur', 'Offre', 'Type', 'Puissance', 'Début', 'Fin', 'Prix', 'Maj prix']) {
      expect(screen.getByText(colonne)).toBeInTheDocument()
    }

    // Trois lignes, libellés français (jamais BASE / TEMPO / kVA brut)
    expect(lignes()).toHaveLength(3)
    const tableau = within(screen.getByRole('table'))
    expect(tableau.getAllByText('Base')).toHaveLength(2)
    expect(tableau.getByText('Tempo')).toBeInTheDocument()
    expect(tableau.getAllByText('6 kVA')).toHaveLength(2)
    expect(tableau.getAllByText('—')).toHaveLength(1) // offre sans puissance
    expect(tableau.getByText('0,25 €/kWh')).toBeInTheDocument()
    // Offres ouvertes : « En cours » ; offre fermée : sa date de fin
    expect(tableau.getAllByText('En cours')).toHaveLength(2)
    expect(tableau.getByText('31/05/2026')).toBeInTheDocument()
    expect(tableau.getByText('01/06/2026')).toBeInTheDocument()

    // Prix HC/HP visibles en clair pour les offres à tarifs horaires (Tempo)
    expect(tableau.getByText('HC 0,1208 €/kWh')).toBeInTheDocument()
    expect(tableau.getByText('HP 0,2416 €/kWh')).toBeInTheDocument()
    // Offre à prix de base seule : pas de doublon HC/HP
    expect(tableau.getByText('0,23 €/kWh')).toBeInTheDocument()
  })

  it('libelle le motif de clôture « retirées du site » sans chaîne technique', async () => {
    // Migration MED-165 (e5f6a7b8c9d0) : offres Priméo absentes du site du fournisseur.
    stats = { total: 58, active: 18, closed_auto: 40, closed_by_reason: { withdrawn: 40 } }
    renderPage()

    const compteurs = within(screen.getByTestId('catalogue-stats'))
    expect(await compteurs.findByText('40 retirées du site')).toBeInTheDocument()
    // Jamais le code brut dans le DOM
    expect(compteurs.queryByText('withdrawn')).toBeNull()
  })

  it('affiche les prix HC/HP des offres saisonnières, Tempo et EJP', async () => {
    // Ces grilles n'ont pas de prix de base : leurs tarifs horaires sont dans des
    // champs dédiés et la colonne affichait « — » avant MED-165.
    offres = [
      {
        ...OFFRES[0], id: 'x1', name: 'Flexi WATT 2 saisons', offer_type: 'SEASONAL',
        base_price: undefined, hc_price: undefined, hp_price: undefined,
        hc_price_winter: 0.162, hp_price_winter: 0.205, hc_price_summer: 0.148, hp_price_summer: 0.19,
      },
      {
        ...OFFRES[0], id: 'x2', name: 'Tempo Couleur', offer_type: 'TEMPO',
        base_price: undefined, hc_price: undefined, hp_price: undefined,
        tempo_blue_hc: 0.1356, tempo_blue_hp: 0.1654, tempo_red_hc: 0.1615, tempo_red_hp: 0.7295,
      },
      {
        ...OFFRES[0], id: 'x3', name: 'EJP Jours Normal', offer_type: 'EJP',
        base_price: undefined, hc_price: undefined, hp_price: undefined,
        ejp_normal: 0.144, ejp_peak: 0.4,
      },
    ]
    renderPage()
    const tableau = within(await screen.findByRole('table'))

    expect(await tableau.findByText('HC hiver 0,162 €/kWh')).toBeInTheDocument()
    expect(tableau.getByText('HP été 0,19 €/kWh')).toBeInTheDocument()
    expect(tableau.getByText('Rouge HP 0,7295 €/kWh')).toBeInTheDocument()
    expect(tableau.getByText('EJP pointe 0,40 €/kWh')).toBeInTheDocument()
    // Pas de ligne « — » : la colonne porte toujours un prix lisible
    expect(tableau.queryByText('—')).toBeNull()
  })

  it('affiche les prix en français même quand l’API les renvoie en chaîne', async () => {
    // Le backend sérialise les Decimal en texte ("0.18000") : la colonne doit
    // afficher « 0,18 €/kWh » et non le texte brut (tri et virgule française).
    offres = [
      { ...OFFRES[0], id: 's1', name: 'Offre à prix texte', base_price: '0.18000' as unknown as number },
      { ...OFFRES[0], id: 's2', name: 'Offre à prix nombre', base_price: 0.25 },
    ]
    renderPage()
    const tableau = within(await screen.findByRole('table'))

    expect(tableau.getByText('0,18 €/kWh')).toBeInTheDocument()
    expect(tableau.getByText('0,25 €/kWh')).toBeInTheDocument()
    expect(tableau.queryByText('0.18000 €/kWh')).toBeNull()
  })

  it('filtre par puissance et propose « Non renseignée »', async () => {
    renderPage()
    await screen.findByRole('table')
    const user = userEvent.setup()

    expect(screen.getByLabelText('Puissance:')).toBeInTheDocument()

    // Les deux grilles EDF sont en 6 kVA, la Tempo n'a pas de puissance
    await user.selectOptions(screen.getByLabelText('Puissance:'), '6')
    expect(lignes()).toHaveLength(2)

    await user.selectOptions(screen.getByLabelText('Puissance:'), 'none')
    expect(lignes()).toHaveLength(1)
    expect(within(screen.getByRole('table')).getByText('Tempo 2026')).toBeInTheDocument()

    // Le filtre actif affiche « Réinitialiser », qui remet tout à zéro
    await user.click(screen.getByRole('button', { name: 'Réinitialiser' }))
    expect(screen.getByLabelText('Puissance:')).toHaveValue('all')
    expect(lignes()).toHaveLength(3)
  })

  it('trie les offres par prix, du moins cher au plus cher', async () => {
    renderPage()
    await screen.findByRole('table')
    const user = userEvent.setup()

    // Tri par défaut : fournisseur (EDF avant TotalEnergies)
    expect(within(lignes()[0]).getByText('EDF')).toBeInTheDocument()

    // Prix croissant : 0,23 (grille fermée) puis 0,2416 (Tempo, repli HP) puis 0,25
    await user.click(screen.getByText('Prix'))
    expect(within(lignes()[0]).getByText('Tarif Bleu Printemps 2026')).toBeInTheDocument()
    expect(within(lignes()[1]).getByText('Tempo 2026')).toBeInTheDocument()
    expect(within(lignes()[2]).getByText('Tarif Bleu Été 2026')).toBeInTheDocument()

    // Prix décroissant
    await user.click(screen.getByText('Prix'))
    expect(within(lignes()[0]).getByText('Tarif Bleu Été 2026')).toBeInTheDocument()
    expect(within(lignes()[2]).getByText('Tarif Bleu Printemps 2026')).toBeInTheDocument()
  })

  it('filtre par recherche, fournisseur et état, puis réinitialise', async () => {
    renderPage()
    await screen.findByRole('table')
    const user = userEvent.setup()

    // Recherche : nom ou fournisseur
    await user.type(screen.getByLabelText('Rechercher une offre ou un fournisseur'), 'tempo')
    expect(lignes()).toHaveLength(1)
    expect(within(screen.getByRole('table')).getByText('Tempo 2026')).toBeInTheDocument()

    await user.clear(screen.getByLabelText('Rechercher une offre ou un fournisseur'))
    await user.type(screen.getByLabelText('Rechercher une offre ou un fournisseur'), 'edf')
    expect(lignes()).toHaveLength(2)

    // État : seules les grilles fermées
    await user.selectOptions(screen.getByLabelText('État:'), 'closed')
    expect(lignes()).toHaveLength(1)
    expect(within(screen.getByRole('table')).getByText('Tarif Bleu Printemps 2026')).toBeInTheDocument()

    // Fournisseur : croisé avec la recherche « edf », plus rien ne correspond
    await user.selectOptions(screen.getByLabelText('Fournisseur:'), 'p2')
    expect(screen.getByText('Aucune offre ne correspond aux filtres')).toBeInTheDocument()
    expect(screen.queryByRole('table')).toBeNull()

    // Réinitialisation : tout revient
    await user.click(screen.getByRole('button', { name: 'Réinitialiser' }))
    expect(screen.getByLabelText('Rechercher une offre ou un fournisseur')).toHaveValue('')
    expect(screen.getByLabelText('État:')).toHaveValue('all')
    expect(screen.getByLabelText('Fournisseur:')).toHaveValue('all')
    expect(lignes()).toHaveLength(3)
  })

  it('trie les offres par date de fin quand on clique sur l’en-tête Fin', async () => {
    renderPage()
    await screen.findByRole('table')
    const user = userEvent.setup()

    // Tri par défaut : fournisseur (EDF avant TotalEnergies)
    expect(within(lignes()[0]).getByText('EDF')).toBeInTheDocument()

    await user.click(screen.getByText('Fin'))
    // Ascendant : l'offre fermée (mai 2026) passe en tête, les offres ouvertes derrière
    expect(within(lignes()[0]).getByText('Tarif Bleu Printemps 2026')).toBeInTheDocument()

    await user.click(screen.getByText('Fin'))
    // Descendant : les offres ouvertes (sans fin) passent en tête
    expect(within(lignes()[0]).getByText('Tarif Bleu Été 2026')).toBeInTheDocument()
  })

  it('n’affiche qu’une page de lignes et propose d’en afficher davantage', async () => {
    offres = Array.from({ length: 60 }, (_, i) => ({
      ...OFFRES[0],
      id: `bulk-${i}`,
      name: `Offre ${String(i).padStart(2, '0')}`,
      provider_id: i % 2 === 0 ? 'p1' : 'p2',
    }))
    renderPage()
    await screen.findByRole('table')

    expect(lignes()).toHaveLength(50)
    const bouton = screen.getByRole('button', { name: /Afficher 10 offre\(s\) de plus/ })
    await userEvent.setup().click(bouton)
    expect(lignes()).toHaveLength(60)
    expect(screen.queryByRole('button', { name: /Afficher/ })).toBeNull()
  })

  it('propose un état vide sans offre au catalogue', async () => {
    offres = []
    renderPage()

    expect(await screen.findByText('Aucune offre au catalogue pour le moment')).toBeInTheDocument()
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('masque le panneau de rafraîchissement hors mode local', async () => {
    renderPage()
    await screen.findByRole('table')

    expect(screen.queryByTestId('catalogue-local')).toBeNull()
    expect(screen.queryByRole('button', { name: /Rafraîchir les prix/ })).toBeNull()
  })

  it('rafraîchit les prix depuis les sites des fournisseurs en mode local', async () => {
    statusLocal = {
      enabled: true, refreshing: false, started_at: null, finished_at: '2026-12-14T05:20:00Z',
      providers: [{ name: 'EDF', success: true, offers_created: 1, offers_updated: 0, offers_closed: 0, error: null }],
      closed: { superseded: 1 }, error: null,
    }
    renderPage()
    const user = userEvent.setup()

    const panneau = await screen.findByTestId('catalogue-local')
    expect(within(panneau).getByText(/Dernier passage :/)).toBeInTheDocument()
    expect(within(panneau).getByText(/EDF/)).toBeInTheDocument()
    expect(within(panneau).getByText(/1 offre\(s\) traitée\(s\)/)).toBeInTheDocument()

    await user.click(within(panneau).getByRole('button', { name: /Rafraîchir les prix/ }))
    await vi.waitFor(() =>
      expect(apiClient.post).toHaveBeenCalledWith('energy/offers/local-refresh', {}),
    )
  })
})
