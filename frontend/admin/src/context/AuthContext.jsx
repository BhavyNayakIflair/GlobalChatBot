import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { authApi, tokenStore } from '../services/api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(() => !!tokenStore.get())

  const loadUser = useCallback(async () => {
    try {
      setUser(await authApi.me())
    } catch {
      tokenStore.clear()
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (tokenStore.get()) loadUser()
  }, [loadUser])

  const value = useMemo(
    () => ({
      user,
      loading,
      async login(credentials) {
        tokenStore.set((await authApi.login(credentials)).access_token)
        await loadUser()
      },
      async register(body) {
        tokenStore.set((await authApi.register(body)).access_token)
        await loadUser()
      },
      logout() {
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
