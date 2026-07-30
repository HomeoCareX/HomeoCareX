import { NavLink } from "react-router-dom";
import { NotificationBell } from "./NotificationBell";
import { ProfileMenu } from "./ProfileMenu";
import { useAuth } from "../store/auth";

const NAV = [
  { to: "/", label: "Home", icon: "🏠", end: true },
  { to: "/patients", label: "Patients", icon: "🧑‍⚕️", roles: ["main_doctor", "senior_doctor", "assistant_doctor", "receptionist"] },
  { to: "/case-queue", label: "Review", icon: "📋", roles: ["main_doctor", "senior_doctor"] },
  { to: "/my-calls", label: "My Calls", icon: "📞", roles: ["telecaller"] },
  // Everyone holding call_list.create needs to reach the builder, not just the
  // receptionist — doctors schedule telecaller follow-ups too.
  { to: "/call-list", label: "Call List", icon: "📇", roles: ["receptionist", "main_doctor", "senior_doctor"] },
  { to: "/reports", label: "Reports", icon: "📄", roles: ["telecaller", "main_doctor", "senior_doctor"] },
  { to: "/my-growth", label: "My Growth", icon: "📈", roles: ["telecaller"] },
  { to: "/telecallers", label: "Telecallers", icon: "📊", roles: ["main_doctor", "senior_doctor"] },
  { to: "/staff", label: "Staff", icon: "👥", roles: ["main_doctor"] },
  { to: "/settings", label: "Settings", icon: "⚙️", roles: ["main_doctor"] },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const user = useAuth((s) => s.user);
  const nav = NAV.filter((n) => !n.roles || (user && n.roles.includes(user.role)));

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="sidebar-top">
          <div className="logo">Homeo<span style={{ color: "#5b8bff" }}>Clinic</span></div>
          <NotificationBell />
        </div>
        <nav className="sidebar-nav">
          {nav.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => (isActive ? "active" : "")}>
              <span>{n.icon}</span> {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <ProfileMenu variant="sidebar" />
        </div>
      </aside>

      <header className="mobile-topbar">
        <div className="mobile-topbar-logo">Homeo<span style={{ color: "#5b8bff" }}>Clinic</span></div>
        <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
          <NotificationBell variant="mobile" />
          <ProfileMenu variant="mobile" />
        </div>
      </header>

      <main className="main">{children}</main>

      <nav className="mobile-bottomnav">
        {nav.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => (isActive ? "active" : "")}>
            <span className="mbn-icon">{n.icon}</span>
            <span className="mbn-label">{n.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
