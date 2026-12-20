import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import api from '@/lib/api'
import { HouseholdProvider } from '@/providers/HouseholdProvider'
import { HouseholdRoute } from './HouseholdRoute'

jest.mock('@/lib/api', () => ({ __esModule: true, default: { get: jest.fn() } }))
jest.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ signOut: jest.fn() }) }))

const get = api.get as jest.Mock

function renderRoute() {
  return render(
    <HouseholdProvider>
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<HouseholdRoute><p>Household content</p></HouseholdRoute>} />
          <Route path="/onboarding" element={<p>Onboarding</p>} />
        </Routes>
      </MemoryRouter>
    </HouseholdProvider>,
  )
}

describe('household startup', () => {
  it('shows the app shell while loading and then displays household content', async () => {
    get.mockResolvedValueOnce({ data: { id: '1', name: 'Home', invite_code: 'code', role: 'owner' } })
    renderRoute()

    expect(screen.getByRole('status')).toHaveTextContent('Loading your household')
    expect(screen.getByRole('button', { name: /\?/ })).toBeInTheDocument()
    expect(screen.queryByText('Household content')).not.toBeInTheDocument()

    expect(await screen.findByText('Household content')).toBeInTheDocument()
  })

  it('shows an error instead of onboarding and retries the request', async () => {
    get.mockRejectedValueOnce(new Error('Network error'))
      .mockResolvedValueOnce({ data: { id: '1', name: 'Home', invite_code: 'code', role: 'owner' } })
    renderRoute()

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load your household')
    expect(screen.queryByText('Onboarding')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Household content')).toBeInTheDocument()
    expect(get).toHaveBeenCalledTimes(2)
  })

  it('redirects to onboarding when the household is not found', async () => {
    get.mockRejectedValueOnce({ isAxiosError: true, response: { status: 404 } })
    renderRoute()

    expect(await screen.findByText('Onboarding')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
