import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ROLE_LABELS } from "../api/types";
import { useAuth } from "../store/auth";
import { UserAvatar } from "./UserAvatar";

export function ProfileMenu({ variant }: { variant: "sidebar" | "mobile" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const user = useAuth((s) => s.user);
  const logout = useAuth((s) => s.logout);
  const avatarVersion = useAuth((s) => s.avatarVersion);
  const nav = useNavigate();

  useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    function onEsc(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onEsc);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onEsc);
    };
  }, [open]);

  function go(path: string) {
    setOpen(false);
    nav(path);
  }

  function doLogout() {
    setOpen(false);
    logout();
    nav("/login");
  }

  return (
    <div className={`profile-menu profile-menu-${variant}`} ref={ref}>
      <button
        className="profile-menu-trigger"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <UserAvatar userId={user?.id} name={user?.name} size={36} version={avatarVersion} />
        {variant === "sidebar" && (
          <span className="profile-menu-trigger-text">
            <span className="sidebar-profile-name">{user?.name}</span>
            <span className="sidebar-profile-role">{user && ROLE_LABELS[user.role]}</span>
          </span>
        )}
      </button>

      {open && (
        <div className="profile-menu-popover" role="menu">
          <div className="profile-menu-header">
            <UserAvatar userId={user?.id} name={user?.name} size={40} version={avatarVersion} />
            <div style={{ minWidth: 0 }}>
              <div className="profile-menu-name">{user?.name}</div>
              <div className="profile-menu-sub">{user && ROLE_LABELS[user.role]} · {user?.phone}</div>
            </div>
          </div>
          <div className="profile-menu-divider" />
          <button className="profile-menu-item" role="menuitem" onClick={() => go("/profile")}>
            <span className="profile-menu-item-icon">👤</span> View &amp; edit profile
          </button>
          <button className="profile-menu-item" role="menuitem" onClick={() => go("/profile?tab=security")}>
            <span className="profile-menu-item-icon">🔒</span> Change PIN
          </button>
          <div className="profile-menu-divider" />
          <button className="profile-menu-item danger" role="menuitem" onClick={doLogout}>
            <span className="profile-menu-item-icon">🚪</span> Log out
          </button>
        </div>
      )}
    </div>
  );
}
