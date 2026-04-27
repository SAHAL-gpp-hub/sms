// App.jsx — Updated with all improved components
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { Toaster } from 'react-hot-toast'
import { getToken } from './services/auth'
import Layout from './components/Layout'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import StudentList from './pages/students/StudentList'
import StudentForm from './pages/students/StudentForm'
import FeeStructure from './pages/fees/FeeStructure'
import StudentFees from './pages/fees/StudentFees'
import Defaulters from './pages/fees/Defaulters'
import MarksEntry from './pages/marks/MarksEntry'
import Attendance from './pages/attendance/Attendance'
import Reports from './pages/reports/Reports'
import YearEnd from './pages/yearend/YearEnd'

function ProtectedRoute({ children }) {
  if (!getToken()) return <Navigate to="/login" replace />
  return children
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/" element={<ProtectedRoute><Layout /></ProtectedRoute>}>
          <Route index element={<Dashboard />} />
          <Route path="students" element={<StudentList />} />
          <Route path="students/new" element={<StudentForm />} />
          <Route path="students/:id/edit" element={<StudentForm />} />
          <Route path="fees" element={<FeeStructure />} />
          <Route path="fees/defaulters" element={<Defaulters />} />
          <Route path="fees/student/:id" element={<StudentFees />} />
          <Route path="marks" element={<MarksEntry />} />
          <Route path="attendance" element={<Attendance />} />
          <Route path="reports" element={<Reports />} />
          <Route path="yearend" element={<YearEnd />} />
        </Route>
      </Routes>

      <Toaster
        position="top-right"
        gutter={8}
        toastOptions={{
          duration: 4000,
          style: {
            fontFamily: 'var(--font-sans)',
            fontSize: '13.5px',
            fontWeight: 600,
            borderRadius: '10px',
            border: '1px solid',
            boxShadow: '0 4px 12px rgba(0,0,0,0.1)',
            padding: '12px 16px',
            maxWidth: '420px',
          },
          success: {
            style: {
              background: '#f0fdf4',
              color: '#15803d',
              borderColor: '#bbf7d0',
            },
            iconTheme: { primary: '#16a34a', secondary: 'white' },
          },
          error: {
            style: {
              background: '#fff1f2',
              color: '#be123c',
              borderColor: '#fecdd3',
            },
            iconTheme: { primary: '#e11d48', secondary: 'white' },
            duration: 6000,
          },
          loading: {
            style: {
              background: 'var(--brand-50)',
              color: 'var(--brand-700)',
              borderColor: 'var(--brand-200)',
            },
          },
        }}
      />
    </BrowserRouter>
  )
}
