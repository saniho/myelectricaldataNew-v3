import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { HelmetProvider } from 'react-helmet-async'
import Layout from '../Layout'
import { useAppMode } from '@/hooks/useAppMode'

// Constante injectée par le `define` de vite.config.ts, absente de vitest.config.ts
vi.stubGlobal('__APP_VERSION__', 'test')
// jsdom n'implémente pas scrollTo (appelé au changement de page)
window.scrollTo = vi.fn() as unknown as typeof window.scrollTo

vi.mock('@/hooks/useAppMode', () => ({ useAppMode: vi.fn() }))
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: '1', email: 'test@example.com' }, logout: vi.fn() }),
}))
vi.mock('@/hooks/usePermissions', () => ({
  usePermissions: () => ({
    hasPermission: () => false,
    hasAction: () => false,
    canAccessAdmin: () => permissions.canAccessAdmin,
    isAdmin: () => permissions.canAccessAdmin,
    isModerator: () => false,
    isVisitor: () => false,
  }),
}))
vi.mock('@/api/energy', () => ({
  energyApi: {
    getUnreadContributionsCount: vi.fn().mockResolvedValue({ success: true, data: { unread_count: 0 } }),
    getContributionStats: vi.fn().mockResolvedValue({ success: true, data: {} }),
  },
}))
vi.mock('@/api/admin', () => ({
  adminApi: {
    clearAllConsumptionCache: vi.fn(),
    getAllSharedPdls: vi.fn().mockResolvedValue({ success: true, data: [] }),
  },
}))
vi.mock('@/api/pdl', () => ({ pdlApi: { list: vi.fn().mockResolvedValue({ success: true, data: [] }) } }))
vi.mock('@/api/info', () => ({ infoApi: { getInfo: vi.fn().mockResolvedValue({}) } }))

const permissions = vi.hoisted(() => ({ canAccessAdmin: false }))

const renderLayout = (mode: 'client' | 'server', path = '/dashboard', collapsed = false, admin = false) => {
  localStorage.setItem('sidebarCollapsed', JSON.stringify(collapsed))
  permissions.canAccessAdmin = admin
  vi.mocked(useAppMode).mockReturnValue({
    mode,
    isClientMode: mode === 'client',
    isServerMode: mode === 'server',
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <HelmetProvider>
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[path]}>
          <Layout>
            <div>contenu</div>
          </Layout>
        </MemoryRouter>
      </QueryClientProvider>
    </HelmetProvider>
  )
}

const desktopNav = () => document.querySelector('aside[class*="md:flex"] nav') as HTMLElement
const mobileNav = () => document.querySelector('aside[class*="md:hidden"] nav') as HTMLElement

/** Titres de section (paragraphes) dans l'ordre d'affichage. */
const sectionTitles = (nav: HTMLElement) =>
  Array.from(nav.querySelectorAll('p')).map((p) => p.textContent?.trim() ?? '')

/** Index d'un libellé de lien dans la nav (ordre réel des entrées). */
const linkIndex = (nav: HTMLElement, label: string) =>
  Array.from(nav.querySelectorAll('a')).findIndex((a) => a.textContent?.trim() === label)

/**
 * Menu latéral regroupé en sections (lisibilité) : chaque groupe porte un titre,
 * les réglages du mode client quittent les actions du bas pour la section « Système »,
 * et la barre réduite remplace les titres par des séparateurs (pas de libellé tronqué).
 */
describe('Layout : sections du menu latéral', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    permissions.canAccessAdmin = false
  })

  it('mode client : titres Données, Offres, Exports et Système dans les deux menus', () => {
    renderLayout('client')

    for (const nav of [desktopNav(), mobileNav()]) {
      expect(sectionTitles(nav)).toEqual(['Données', 'Offres', 'Exports', 'Système'])
    }
  })

  it('mode client : les entrées suivent l’ordre des sections (données → offres → exports → système)', () => {
    renderLayout('client')

    const nav = desktopNav()
    const ordre = ['Tableau de bord', 'Production', 'Bilan', 'Catalogue', 'Tempo', 'Zen Flex', 'EcoWatt', 'France',
      'Home Assistant', 'MQTT', 'VictoriaMetrics', 'Préférences', 'Santé', 'Test API', 'Diagnostic', 'Logs']
    const indexes = ordre.map((label) => linkIndex(nav, label))

    expect(indexes).not.toContain(-1)
    expect([...indexes].sort((a, b) => a - b)).toEqual(indexes)
  })

  it('mode client : les réglages ne sont plus dans les actions du bas, Aide y reste', () => {
    renderLayout('client')

    for (const aside of [
      document.querySelector('aside[class*="md:flex"]') as HTMLElement,
      document.querySelector('aside[class*="md:hidden"]') as HTMLElement,
    ]) {
      const nav = aside.querySelector('nav') as HTMLElement
      const bottom = nav.nextElementSibling as HTMLElement

      // Dans la nav (section Système)
      expect(within(nav).getByRole('link', { name: /Préférences/ })).toHaveAttribute('href', '/preferences')
      expect(within(nav).getByRole('link', { name: /Logs/ })).toHaveAttribute('href', '/logs')
      // Plus dans les actions du bas
      expect(within(bottom).queryByRole('link', { name: /Préférences/ })).toBeNull()
      expect(within(bottom).queryByRole('link', { name: /Diagnostic/ })).toBeNull()
      // Aide et Passerelle restent en bas
      expect(within(bottom).getByRole('link', { name: /^Aide$/ })).toHaveAttribute('href', '/faq')
      expect(within(bottom).getByRole('link', { name: /Passerelle/ })).toBeInTheDocument()
    }
  })

  it('mode serveur : sections Données, Outils, Offres et Administration, sans Exports ni Système', () => {
    renderLayout('server', '/dashboard', false, true)

    for (const nav of [desktopNav(), mobileNav()]) {
      expect(sectionTitles(nav)).toEqual(['Données', 'Outils', 'Offres', 'Administration'])
      expect(within(nav).queryByRole('link', { name: /Home Assistant/ })).toBeNull()
      expect(within(nav).queryByRole('link', { name: /Préférences/ })).toBeNull()
      // Simulateur et Contribuer vivent dans la section Outils
      expect(within(nav).getByRole('link', { name: /Simulateur/ })).toHaveAttribute('href', '/simulator')
      expect(within(nav).getByRole('link', { name: /Contribuer/ })).toHaveAttribute('href', '/contribute')
    }
  })

  it('barre réduite : aucun titre de section, des séparateurs à la place (pas de libellé tronqué)', () => {
    renderLayout('client', '/dashboard', true)

    const nav = desktopNav()
    expect(sectionTitles(nav)).toEqual([])
    // Un séparateur par section suivante (la première n'en a pas)
    expect(nav.querySelectorAll('p')).toHaveLength(0)
    expect(nav.querySelectorAll('div[aria-hidden="true"].border-t')).toHaveLength(3)
    // Les entrées restent accessibles par title (MED-157 : pas de flyout)
    expect(nav.querySelector('a[title="Préférences"]')).not.toBeNull()
    expect(nav.querySelector('a[title="Home Assistant"]')).not.toBeNull()
  })

  it('page courante repérée dans sa section (Préférences active)', () => {
    renderLayout('client', '/preferences')

    expect(within(desktopNav()).getByRole('link', { name: /Préférences/ })).toHaveClass('bg-primary-100')
  })
})
