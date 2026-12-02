import { createContext, useContext } from 'react'

export const PortalContext = createContext({
  role: 'parent',
  profile: null,
  children: [],
  selectedChildId: null,
  setSelectedChildId: () => {},
})

export const usePortalContext = () => useContext(PortalContext)
