import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import SectionPage from './SectionPage'

jest.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ signOut: jest.fn() }) }))
jest.mock('@/hooks/useHousehold', () => ({ useHousehold: () => ({ household: { id: '1', name: 'Home' } }) }))
jest.mock('@/hooks/useProfile', () => ({ useProfile: () => null }))
jest.mock('@/config/sections', () => ({
  SECTIONS: [{ id: 'tasks', title: 'Chores', icon: '🧽', color: '#000', render: () => <p>Chores content</p> }],
}))

test('renders the section without the chat interface', () => {
  render(
    <MemoryRouter initialEntries={['/tasks']}>
      <Routes><Route path="/:sectionId" element={<SectionPage />} /></Routes>
    </MemoryRouter>,
  )

  expect(screen.getByText('Chores content')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Open chat' })).not.toBeInTheDocument()
})
