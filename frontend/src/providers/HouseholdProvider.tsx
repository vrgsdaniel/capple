import { useState, useEffect, useRef } from 'react'
import axios from 'axios'
import api from '@/lib/api'
import { HouseholdContext, HouseholdConflictError, type Household } from '@/hooks/useHousehold'

export function HouseholdProvider({ children }: { children: React.ReactNode }) {
  const [household, setHousehold] = useState<Household | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const requestId = useRef(0)

  useEffect(() => {
    const id = ++requestId.current
    let cancelled = false
    api.get('/api/households/me')
      .then(res => { if (!cancelled && id === requestId.current) setHousehold(res.data) })
      .catch((err: unknown) => {
        if (!cancelled && id === requestId.current) {
          if (axios.isAxiosError(err) && err.response?.status === 404) setHousehold(null)
          else setError(true)
        }
      })
      .finally(() => { if (!cancelled && id === requestId.current) setLoading(false) })
    return () => { cancelled = true }
  }, [])

  const fetchHousehold = async () => {
    const id = ++requestId.current
    setLoading(true)
    setError(false)
    try {
      const res = await api.get('/api/households/me')
      if (id === requestId.current) setHousehold(res.data)
    } catch (err: unknown) {
      if (id !== requestId.current) return
      if (axios.isAxiosError(err) && err.response?.status === 404) {
        setHousehold(null)
      } else {
        setError(true)
      }
    } finally {
      if (id === requestId.current) setLoading(false)
    }
  }

  const createHousehold = async (name: string) => {
    try {
      await api.post('/api/households', { name })
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 409) {
        throw new HouseholdConflictError(err.response.data?.detail ?? 'You already belong to a household.')
      }
      throw err
    }
    await fetchHousehold()
  }

  const joinHousehold = async (inviteCode: string) => {
    try {
      await api.post('/api/households/join', { invite_code: inviteCode })
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 409) {
        throw new HouseholdConflictError(err.response.data?.detail ?? 'You already belong to a household.')
      }
      throw err
    }
    await fetchHousehold()
  }

  const leaveHousehold = async () => {
    await api.delete('/api/households/me/leave')
    requestId.current++
    setLoading(false)
    setError(false)
    setHousehold(null)
  }

  const deleteHousehold = async () => {
    await api.delete('/api/households/me')
    requestId.current++
    setLoading(false)
    setError(false)
    setHousehold(null)
  }

  return (
    <HouseholdContext value={{ household, loading, error, refetch: fetchHousehold, createHousehold, joinHousehold, leaveHousehold, deleteHousehold }}>
      {children}
    </HouseholdContext>
  )
}
