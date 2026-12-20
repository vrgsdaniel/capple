import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import api from '@/lib/api'
import { HouseholdProvider } from '@/providers/HouseholdProvider'
import Onboarding from './Onboarding'

jest.mock('@/lib/api', () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }))

const get = api.get as jest.Mock
const post = api.post as jest.Mock
const household = { id: '1', name: 'Home', invite_code: 'INV123', role: 'owner' }
const notFound = { isAxiosError: true, response: { status: 404 } }

function startCreating() {
  fireEvent.click(screen.getByRole('button', { name: 'Create a household' }))
  fireEvent.change(screen.getByPlaceholderText('e.g. Casa Vargas'), { target: { value: 'Home' } })
  fireEvent.click(screen.getByRole('button', { name: /^Create$/ }))
}

test('retries a failed refresh after creating a household without creating it twice', async () => {
  get.mockRejectedValueOnce(notFound)
    .mockRejectedValueOnce(new Error('Network error'))
    .mockResolvedValueOnce({ data: household })
  post.mockResolvedValueOnce({ data: household })
  render(<MemoryRouter><HouseholdProvider><Onboarding /></HouseholdProvider></MemoryRouter>)
  await waitFor(() => expect(get).toHaveBeenCalledTimes(1))
  startCreating()

  expect(await screen.findByRole('alert')).toHaveTextContent('Could not load your household')
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByText('INV123')).toBeInTheDocument()
  expect(post).toHaveBeenCalledTimes(1)
})

test.each(['not found', 'network error', 'old household'])('ignores a stale initial %s response after creation', async outcome => {
  const { promise, resolve, reject } = (Promise as PromiseConstructor & {
    withResolvers<T>(): { promise: Promise<T>; resolve: (value: T) => void; reject: (reason: unknown) => void }
  }).withResolvers<unknown>()
  get.mockReturnValueOnce(promise).mockResolvedValueOnce({ data: household })
  post.mockResolvedValueOnce({ data: household })
  render(<MemoryRouter><HouseholdProvider><Onboarding /></HouseholdProvider></MemoryRouter>)
  startCreating()

  expect(await screen.findByText('INV123')).toBeInTheDocument()
  await act(async () => {
    if (outcome === 'old household') resolve({ data: { ...household, invite_code: 'OLD' } })
    else reject(outcome === 'not found' ? notFound : new Error('Network error'))
    await promise.catch(() => undefined)
  })
  expect(screen.getByText('INV123')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})
