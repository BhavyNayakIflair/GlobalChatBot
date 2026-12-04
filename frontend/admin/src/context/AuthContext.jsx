import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { authApi, tokenStore } from '../services/api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  const loadUser = useCallback(async () => {
    tokenStore.clear()
    try {
      setUser(await authApi.me())
    } catch {
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadUser()
  }, [loadUser])

  const value = useMemo(
    () => ({
      user,
      loading,
      async login(credentials) {
        await authApi.login(credentials)
        await loadUser()
      },
      async register(body) {
        const res = await authApi.register(body)
        if (!res.requires_verification) {
          await loadUser()
        }
        return res
      },
      async acceptInvite(body) {
        await authApi.acceptInvite(body)
        await loadUser()
      },
      async logout() {
        try {
          await authApi.logout()
        } catch {
          // ignore network errors on logout
        }
        tokenStore.clear()
        setUser(null)
      },
    }),
    [user, loading, loadUser],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export const useAuth = () => useContext(AuthContext)
