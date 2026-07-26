import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { AppNotification } from "../api/types";

function timeAgo(iso: string): string {
  const s = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export function NotificationBell({ variant = "sidebar" }: { variant?: "sidebar" | "mobile" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();
  const nav = useNavigate();

  const { data: unread } = useQuery({
    queryKey: ["notif-unread"],
    queryFn: async () => (await api.get<{ count: number }>("/v1/notifications/unread-count")).data,
    refetchInterval: 20000,
  });

  const { data: notifications = [] } = useQuery({
    queryKey: ["notifications"],
    queryFn: async () => (await api.get<AppNotification[]>("/v1/notifications")).data,
    enabled: open,
  });

  const markRead = useMutation({
    mutationFn: async (id: string) => api.post(`/v1/notifications/${id}/read`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-unread"] });
      qc.invalidateQueries({ queryKey: ["notifications"] });
    },
  });
  const markAllRead = useMutation({
    mutationFn: async () => api.post("/v1/notifications/read-all"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-unread"] });
      qc.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  function onClickNotification(n: AppNotification) {
    if (!n.read_at) markRead.mutate(n.id);
    setOpen(false);
    if (n.entity_type === "case" && n.entity_id) nav(`/cases/${n.entity_id}`);
    else if (n.entity_type === "patient" && n.entity_id) nav(`/patients/${n.entity_id}`);
  }

  const count = unread?.count ?? 0;

  return (
    <div className={`notif-bell notif-bell-${variant}`} ref={ref}>
      <button className="notif-bell-trigger" onClick={() => setOpen((o) => !o)} aria-label="Notifications">
        🔔
        {count > 0 && <span className="notif-badge">{count > 9 ? "9+" : count}</span>}
      </button>
      {open && (
        <div className="notif-popover">
          <div className="notif-popover-header">
            <b>Notifications</b>
            {count > 0 && <button className="notif-markall" onClick={() => markAllRead.mutate()}>Mark all read</button>}
          </div>
          {notifications.length === 0 ? (
            <div className="empty" style={{ padding: 24 }}>No notifications yet.</div>
          ) : (
            <div className="notif-list">
              {notifications.map((n) => (
                <button key={n.id} className={`notif-item ${!n.read_at ? "unread" : ""}`} onClick={() => onClickNotification(n)}>
                  <div>{n.message}</div>
                  <div className="notif-time">{timeAgo(n.created_at)}</div>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
