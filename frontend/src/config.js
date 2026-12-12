// frontend/src/config.js
// Single source of truth for school identity values.
// All values come from .env (VITE_ prefix required for Vite to expose them).
// Import from here — never read import.meta.env directly in components.

export const SCHOOL_NAME       = import.meta.env.VITE_SCHOOL_NAME       || 'Iqra English Medium School'
export const SCHOOL_SHORT_NAME = import.meta.env.VITE_SCHOOL_SHORT_NAME || 'Iqra School'
export const CONTACT_EMAIL     = import.meta.env.VITE_CONTACT_EMAIL     || 'admin@school.edu'
export const DEMO_MODE         = import.meta.env.VITE_DEMO_MODE         !== 'false'
