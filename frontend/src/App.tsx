import { useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { Splash } from "./components/Splash";
import AcceptInvite from "./pages/AcceptInvite";
import CallDetail from "./pages/CallDetail";
import CallListBuilder from "./pages/CallListBuilder";
import CaseDetail from "./pages/CaseDetail";
import CaseQueue from "./pages/CaseQueue";
import Dashboard from "./pages/Dashboard";
import LeadDetail from "./pages/LeadDetail";
import Login from "./pages/Login";
import MyCalls from "./pages/MyCalls";
import MyGrowth from "./pages/MyGrowth";
import NewCase from "./pages/NewCase";
import PatientDetail from "./pages/PatientDetail";
import Patients from "./pages/Patients";
import Profile from "./pages/Profile";
import Register from "./pages/Register";
import Reports from "./pages/Reports";
import Settings from "./pages/Settings";
import Staff from "./pages/Staff";
import TelecallerOverview from "./pages/TelecallerOverview";
import { useAuth } from "./store/auth";

function Protected({ children }: { children: React.ReactNode }) {
  const user = useAuth((s) => s.user);
  if (!user) return <Navigate to="/login" replace />;
  return <AppShell>{children}</AppShell>;
}

export default function App() {
  const [booted, setBooted] = useState(false);

  if (!booted) return <Splash onDone={() => setBooted(true)} />;

  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/accept-invite" element={<AcceptInvite />} />
      <Route path="/" element={<Protected><Dashboard /></Protected>} />
      <Route path="/patients" element={<Protected><Patients /></Protected>} />
      <Route path="/patients/:id" element={<Protected><PatientDetail /></Protected>} />
      <Route path="/patients/:id/cases/new" element={<Protected><NewCase /></Protected>} />
      <Route path="/cases/:id" element={<Protected><CaseDetail /></Protected>} />
      <Route path="/staff" element={<Protected><Staff /></Protected>} />
      <Route path="/profile" element={<Protected><Profile /></Protected>} />
      <Route path="/case-queue" element={<Protected><CaseQueue /></Protected>} />
      <Route path="/my-calls" element={<Protected><MyCalls /></Protected>} />
      <Route path="/call-list" element={<Protected><CallListBuilder /></Protected>} />
      <Route path="/leads/:patientId" element={<Protected><LeadDetail /></Protected>} />
      <Route path="/calls/:id" element={<Protected><CallDetail /></Protected>} />
      <Route path="/reports" element={<Protected><Reports /></Protected>} />
      <Route path="/my-growth" element={<Protected><MyGrowth /></Protected>} />
      <Route path="/telecallers" element={<Protected><TelecallerOverview /></Protected>} />
      <Route path="/settings" element={<Protected><Settings /></Protected>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
