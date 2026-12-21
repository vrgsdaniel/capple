import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import MealsTab from './MealsTab'
import { useRecipes } from '@/hooks/useRecipes'
import { useGroceryList } from '@/hooks/useGroceryList'
import type { Recipe } from '@/types/meals'

jest.mock('@/hooks/useRecipes', () => ({
  useRecipes: jest.fn(),
}))

jest.mock('@/hooks/useGroceryList', () => ({
  useGroceryList: jest.fn(),
}))

jest.mock('./RecipeCard', () => ({
  __esModule: true,
  default: ({ recipe }: { recipe: Recipe }) => <div>{recipe.title}</div>,
}))

jest.mock('./RecipeSheet', () => ({
  __esModule: true,
  default: () => null,
}))

jest.mock('./meals.css', () => ({}))

const mockedUseRecipes = useRecipes as jest.MockedFunction<typeof useRecipes>
const mockedUseGroceryList = useGroceryList as jest.MockedFunction<typeof useGroceryList>

const recipe: Recipe = {
  id: 'recipe-1',
  title: 'Chicken soup',
  emoji: '🍽️',
  image: '',
  mealType: 'dinner',
  time: 30,
  rating: 4.5,
  myRating: 0,
  saved: false,
  cooked: false,
  cookedCount: 0,
  lastCooked: null,
  servings: 2,
  description: '',
  ingredients: [],
  steps: [],
  source: { name: null, url: null, domain: null },
  tags: ['quick'],
}

function LocationProbe() {
  const location = useLocation()
  return <div data-testid="location">{location.search}</div>
}

function renderMeals(initialEntry = '/meals') {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <MealsTab />
      <LocationProbe />
    </MemoryRouter>,
  )
}

function recipesHookResult(
  overrides: Partial<ReturnType<typeof useRecipes>> = {},
): ReturnType<typeof useRecipes> {
  return {
    recipes: [recipe],
    total: 50,
    loading: false,
    error: null,
    updateRecipe: jest.fn(),
    ensureDetails: jest.fn(),
    toggleLike: jest.fn(),
    toggleCooked: jest.fn(),
    rateRecipe: jest.fn(),
    ...overrides,
  }
}

describe('MealsTab search state', () => {
  beforeEach(() => {
    mockedUseRecipes.mockReturnValue(recipesHookResult())
    mockedUseGroceryList.mockReturnValue({
      list: { active: [], history: [] },
      loading: false,
      error: null,
      refetch: jest.fn(),
      addItem: jest.fn(),
      markBought: jest.fn(),
      restoreItem: jest.fn(),
      removeItem: jest.fn(),
      clearHistory: jest.fn(),
      addFromRecipe: jest.fn(),
    })
  })

  it('builds the server search specification from the URL', () => {
    renderMeals(
      '/meals?q=chicken&meal=dinner&meal=lunch&maxTime=30&liked=true&cooked=true&sort=fastest&page=2',
    )

    expect(mockedUseRecipes).toHaveBeenCalledWith({
      text: 'chicken',
      mealTypes: ['dinner', 'lunch'],
      labels: [],
      ingredients: [],
      maxTotalMinutes: 30,
      liked: true,
      cooked: true,
      sort: 'fastest',
      page: 2,
      limit: 24,
    })
  })

  it('writes search and personal filters to the URL and resets pagination', async () => {
    renderMeals('/meals?page=3')

    fireEvent.change(screen.getByPlaceholderText('Search recipes — title, tag, anything…'), {
      target: { value: 'pasta' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Liked' }))
    fireEvent.click(screen.getByRole('button', { name: 'Already cooked' }))

    await waitFor(() => {
      const location = screen.getByTestId('location').textContent ?? ''
      expect(location).toContain('q=pasta')
      expect(location).toContain('liked=true')
      expect(location).toContain('cooked=true')
      expect(location).not.toContain('page=')
    })
  })

  it('keeps the search focused and accepts typing while results are loading', () => {
    mockedUseRecipes.mockReturnValue(recipesHookResult({ recipes: [], total: 0, loading: true }))
    renderMeals()

    const input = screen.getByPlaceholderText('Search recipes — title, tag, anything…')
    input.focus()
    for (const value of ['p', 'pa', 'pas', 'past', 'pasta']) {
      fireEvent.change(input, { target: { value } })
    }

    expect(input).toHaveValue('pasta')
    expect(input).toHaveFocus()
    expect(screen.getByRole('status')).toHaveTextContent('Loading recipes')
    expect(screen.queryByText('No recipes match')).not.toBeInTheDocument()
  })

  it('marks previous results as updating instead of showing their count as current', () => {
    mockedUseRecipes.mockReturnValue(recipesHookResult({ loading: true }))
    renderMeals('/meals?q=pasta')

    expect(screen.getByRole('status')).toHaveTextContent('Showing previous results')
    expect(screen.getByText(recipe.title)).toBeInTheDocument()
    expect(screen.queryByText('50 recipes')).not.toBeInTheDocument()
  })

  it('clears the query and all filters from the empty state', async () => {
    mockedUseRecipes.mockReturnValue(recipesHookResult({ recipes: [], total: 0 }))
    renderMeals('/meals?q=pasta&meal=dinner&maxTime=15&liked=true&label=quick&page=2')

    fireEvent.click(screen.getByRole('button', { name: 'Clear search and filters' }))

    expect(screen.getByPlaceholderText('Search recipes — title, tag, anything…')).toHaveValue('')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^$/))
    expect(mockedUseRecipes).toHaveBeenLastCalledWith(expect.objectContaining({
      text: '', mealTypes: [], labels: [], maxTotalMinutes: null, liked: null, page: 1,
    }))
  })

  it('removes difficulty and exposes only real personal filters', () => {
    renderMeals()

    expect(screen.queryByText('Difficulty')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Liked' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('button', { name: 'Already cooked' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('shows a failed-search error while retaining previous results', () => {
    mockedUseRecipes.mockReturnValue(recipesHookResult({ error: 'Failed to load recipes' }))

    renderMeals('/meals?q=soup')

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Failed to load recipes. Showing previous results.',
    )
    expect(screen.getByText(recipe.title)).toBeInTheDocument()
  })
})
