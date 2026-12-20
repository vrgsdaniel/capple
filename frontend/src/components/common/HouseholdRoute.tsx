import { Navigate } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { useHousehold } from '@/hooks/useHousehold'

export function HouseholdRoute({ children, requireHousehold = true }: { children: React.ReactNode; requireHousehold?: boolean }) {
  const { household, loading, error, refetch } = useHousehold()

  if (loading || error) {
    return (
      <AppShell profile={null}>
        <main className="mx-auto max-w-2xl px-6 py-10">
          {loading ? (
            <p role="status">Loading your household…</p>
          ) : (
            <div role="alert" className="flex flex-col items-start gap-4">
              <p>Could not load your household. Please try again.</p>
              <Button onClick={() => void refetch()}>Retry</Button>
            </div>
          )}
        </main>
      </AppShell>
    )
  }

  if (requireHousehold && !household) return <Navigate to="/onboarding" replace />
  return <>{children}</>
}
